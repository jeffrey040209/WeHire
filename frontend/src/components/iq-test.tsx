"use client";

import Image from "next/image";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Brain, Check, Clock3, Send, Timer } from "lucide-react";
import { adminRequest } from "@/lib/admin-api";
import { useLeaveGuard } from "@/lib/use-leave-guard";
import { Alert, Spinner } from "@/components/ui/feedback";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { IqResult, clockText, type SavedIq } from "@/components/iq-result";

type Question = { question: number; points: number };
type Definition = { questionnaire_id: string; title: string; time_limit_seconds: number; image_base: string; options: string[]; instruction: string; attribution: string; questions: Question[] };
type Answer = { question: number; choice: number };
type Attempt = { started_at: string; remaining_seconds: number; answers: Answer[]; saved_at: string | null };
type View = { application_id: number; questionnaire: Definition; can_submit: boolean; submission: SavedIq | null; attempt: Attempt | null };

const pad = (n: number) => String(n).padStart(2, "0");
const serialize = (answers: Record<number, number>) => JSON.stringify(Object.entries(answers).map(([question, choice]) => ({ question: Number(question), choice })).sort((a, b) => a.question - b.question));
const restore = (answers: Answer[]) => Object.fromEntries(answers.map(item => [item.question, item.choice])) as Record<number, number>;

export function IqTest({ applicationId, onComplete, onPendingChange, inviteRequest }: { applicationId?: number; inviteRequest?: typeof adminRequest; onComplete: () => void; onPendingChange: (value: boolean) => void }) {
  const request = inviteRequest ?? adminRequest;
  const endpoint = inviteRequest ? "/assessment-invite/iq-test" : `/applications/${applicationId}/iq-test`;
  const [data, setData] = useState<View | null>(null), [answers, setAnswers] = useState<Record<number, number>>({});
  const [index, setIndex] = useState(0), [remaining, setRemaining] = useState<number | null>(null);
  const [error, setError] = useState(""), [busy, setBusy] = useState(false), [saveError, setSaveError] = useState(""), [leaving, setLeaving] = useState(false);
  const [savedBody, setSavedBody] = useState("[]");
  const [confirm, confirmation] = useConfirm();
  const mounted = useRef(false), deadline = useRef<number | null>(null), key = useRef<string | null>(null), fingerprint = useRef(""), submitting = useRef(false), fired = useRef(false);
  const savedRef = useRef("[]"), latest = useRef("[]"), saving = useRef(false);

  const adopt = useCallback((value: View) => {
    const attempt = value.submission ? null : value.attempt;
    deadline.current = attempt ? performance.now() + attempt.remaining_seconds * 1000 : null;
    fired.current = false;
    setRemaining(attempt ? attempt.remaining_seconds : null);
    const restored = restore(attempt?.answers ?? []), body = serialize(restored);
    savedRef.current = latest.current = body; setSavedBody(body); setAnswers(restored);
    setData(value);
  }, []);
  const load = useCallback(async () => {
    try {
      const value = await request<View>(endpoint);
      if (mounted.current) { adopt(value); setError(""); return value; }
    } catch (e) { if (mounted.current) setError((e as Error).message); }
    return null;
  }, [endpoint, request, adopt]);
  useEffect(() => { mounted.current = true; const timer = setTimeout(() => void load(), 0); return () => { mounted.current = false; clearTimeout(timer); }; }, [load]);

  const definition = data?.questionnaire, questions = useMemo(() => definition?.questions ?? [], [definition]);
  const running = !!data?.attempt && !data.submission && data.can_submit;
  const body = useMemo(() => serialize(answers), [answers]);
  const unsaved = running && body !== savedBody;
  const answered = Object.keys(answers).length;

  const persist = useCallback(async () => {
    if (saving.current || !definition) return latest.current === savedRef.current;
    saving.current = true;
    try {
      while (latest.current !== savedRef.current) {
        const next = latest.current;
        await request(`${endpoint}/attempt/answers`, "PUT", { questionnaire_id: definition.questionnaire_id, answers: JSON.parse(next) });
        if (!mounted.current) return false;
        savedRef.current = next; setSavedBody(next);
      }
      setSaveError(""); return true;
    } catch (e) {
      if (!mounted.current) return false;
      // Time ran out on the server: the answers saved in time were submitted, so show the result.
      if ((e as Error).message.startsWith("Time is up")) {
        const value = await load();
        if (value?.submission && !value.submission.reused) onComplete();
        return true;
      }
      setSaveError((e as Error).message); return false;
    } finally { saving.current = false; }
  }, [endpoint, request, definition, load, onComplete]);
  useEffect(() => { latest.current = body; if (!running || body === savedRef.current) return; const timer = setTimeout(() => void persist(), 400); return () => clearTimeout(timer); }, [body, running, persist]);
  useEffect(() => { onPendingChange(running); return () => onPendingChange(false); }, [running, onPendingChange]);
  useLeaveGuard(running, () => setLeaving(true));

  const submit = useCallback(async (auto = false) => {
    if (!definition || submitting.current) return;
    const payload = { questionnaire_id: definition.questionnaire_id, answers: JSON.parse(serialize(answers)) as Answer[] };
    const next = JSON.stringify(payload); if (fingerprint.current !== next) { fingerprint.current = next; key.current = crypto.randomUUID(); }
    submitting.current = true; setBusy(true); setError("");
    try {
      const value = await request<View>(`${endpoint}/submissions`, "POST", payload, { "Idempotency-Key": key.current! });
      if (mounted.current) { adopt(value); key.current = null; onComplete(); window.scrollTo({ top: 0, behavior: "smooth" }); }
    } catch (e) {
      if (!mounted.current) return;
      if (auto || (e as Error).message.includes("already submitted")) {
        const value = await load();
        if (value?.submission && !value.submission.reused) onComplete();
      } else setError((e as Error).message);
    } finally { submitting.current = false; if (mounted.current) setBusy(false); }
  }, [answers, endpoint, request, adopt, definition, load, onComplete]);

  // The server owns the clock; this countdown mirrors it and submits when it reaches zero.
  useEffect(() => {
    if (!running) return;
    const tick = () => {
      if (deadline.current === null) return;
      const left = Math.max(0, Math.ceil((deadline.current - performance.now()) / 1000));
      setRemaining(left);
      if (left === 0 && !fired.current) { fired.current = true; void submit(true); }
    };
    tick(); const timer = setInterval(tick, 250); return () => clearInterval(timer);
  }, [running, submit]);

  async function start() {
    if (!definition || busy) return;
    setBusy(true); setError("");
    try { const value = await request<View>(`${endpoint}/attempt`, "POST", { questionnaire_id: definition.questionnaire_id }); if (mounted.current) { adopt(value); setIndex(0); } }
    catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { if (mounted.current) setBusy(false); }
  }
  async function finish() {
    const missing = questions.length - answered;
    if (missing > 0 && !(await confirm({ title: `Submit with ${missing} unanswered ${missing === 1 ? "question" : "questions"}?`, message: "Unanswered questions score zero. Your answers are final once submitted.", confirmLabel: "Submit test", icon: <Send /> }))) return;
    if (missing === 0 && !(await confirm({ title: "Submit your test?", message: "Your answers are final once submitted. Your result appears straight away.", confirmLabel: "Submit test", icon: <Send /> }))) return;
    await submit();
  }
  const choose = useCallback((question: number, choice: number) => { if (running && !busy) setAnswers(current => ({ ...current, [question]: choice })); }, [running, busy]);
  const current = questions[index];

  // Keyboard: A–F or 1–6 picks an option, arrow keys move between questions.
  useEffect(() => {
    if (!running || !current) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.metaKey || event.ctrlKey || event.altKey || leaving) return;
      const target = event.target as HTMLElement | null;
      if (target && (target.closest("input,textarea,select,[role=dialog]") || target.isContentEditable)) return;
      const letter = "abcdef".indexOf(event.key.toLowerCase()), digit = "123456".indexOf(event.key);
      if (letter >= 0 || digit >= 0) { event.preventDefault(); choose(current.question, letter >= 0 ? letter : digit); }
      else if (event.key === "ArrowRight") { event.preventDefault(); setIndex(i => Math.min(questions.length - 1, i + 1)); }
      else if (event.key === "ArrowLeft") { event.preventDefault(); setIndex(i => Math.max(0, i - 1)); }
    };
    window.addEventListener("keydown", onKey); return () => window.removeEventListener("keydown", onKey);
  }, [running, current, questions.length, choose, leaving]);

  // Warm the next puzzle's images so moving forward never waits on the network.
  useEffect(() => {
    const next = questions[index + 1]; if (!running || !next || !definition) return;
    for (const src of [`${definition.image_base}/q${pad(next.question)}.svg`, ...definition.options.map(o => `${definition.image_base}/q${pad(next.question)}-${o.toLowerCase()}.svg`)]) { const image = new window.Image(); image.src = src; }
  }, [index, questions, running, definition]);

  return <section aria-label="Built-in IQ test" className={cn(cardClass, "mt-6 p-5 sm:p-8")}>
    <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-widest text-brand-600">Complete here in WeHire</p><h2 className="mt-2 text-2xl font-semibold tracking-tight">{data?.submission ? "Your IQ test result" : "IQ test"}</h2></div><Brain aria-hidden className="size-7 text-brand-500" /></div>
    {error && <Alert className="mt-4" action={!data ? <button type="button" onClick={() => void load()} className="underline">Retry</button> : undefined}>{error}</Alert>}
    {!data && !error && <p role="status" className="mt-5 flex items-center gap-2 text-sm"><Spinner />Loading test…</p>}
    {data?.submission ? <div className="mt-5"><IqResult value={data.submission} /></div>
      : data && !data.can_submit ? <p className="mt-5 text-sm leading-6 text-slate-600">The IQ test is closed for this application. A submitted test cannot be retaken.</p>
      : data && definition && !running ? <Intro definition={definition} busy={busy} onStart={() => void start()} />
      : data && definition && current && <div className="mt-5">
        <div className="sticky top-2 z-10 -mx-2 flex flex-wrap items-center justify-between gap-3 rounded-2xl bg-white/85 px-3 py-2.5 shadow-[0_8px_24px_-18px_rgb(76_29_149/0.5)] ring-1 ring-brand-100/80 backdrop-blur dark:bg-[#1b1530]/85 dark:ring-white/10">
          <div className="flex min-w-0 items-center gap-3 text-sm"><span className="font-semibold tabular-nums">{answered} / {questions.length} answered</span><SaveStatus unsaved={unsaved} error={saveError} onRetry={() => void persist()} /></div>
          <Countdown remaining={remaining ?? 0} total={definition.time_limit_seconds} />
        </div>
        <Puzzle definition={definition} question={current} total={questions.length} choice={answers[current.question]} disabled={busy} onChoose={choice => choose(current.question, choice)} />
        <div className="mt-5 flex items-center justify-between gap-3">
          <button type="button" disabled={index === 0} onClick={() => setIndex(i => i - 1)} className={buttonClass({ variant: "secondary" })}><ArrowLeft aria-hidden />Previous</button>
          {index < questions.length - 1
            ? <button type="button" onClick={() => setIndex(i => i + 1)} className={buttonClass({ variant: answers[current.question] === undefined ? "secondary" : "primary" })}>Next<ArrowRight aria-hidden /></button>
            : <button type="button" disabled={busy} onClick={() => void finish()} className={buttonClass({})}>{busy ? <Spinner /> : <Send aria-hidden />}{busy ? "Submitting…" : "Submit test"}</button>}
        </div>
        <Navigator questions={questions} answers={answers} index={index} onGo={setIndex} />
        <div className="mt-6 flex flex-wrap items-center gap-3 border-t border-slate-200/70 pt-5 dark:border-white/10">
          <button type="button" disabled={busy} onClick={() => void finish()} className={buttonClass({ variant: index < questions.length - 1 ? "secondary" : "primary" })}>{busy ? <Spinner /> : <Send aria-hidden />}{busy ? "Submitting…" : "Submit test"}</button>
          <p className="text-xs text-slate-500">Keyboard: A–F to choose, ← → to move. Answers save as you go.</p>
        </div>
        <p className="mt-4 text-xs text-slate-400">{definition.attribution}</p>
      </div>}
    <Dialog open={leaving} onClose={() => setLeaving(false)} title="Your test is still running" size="sm" icon={<Timer />}>
      <p className="text-sm leading-6 text-slate-600">The timer keeps running while you are away. Your saved answers are submitted automatically when time is up, and unanswered questions score zero. Submit the test first if you want to leave now.</p>
      <button type="button" className={buttonClass({ className: "mt-4" })} onClick={() => setLeaving(false)}>Keep working</button>
    </Dialog>
    {confirmation}
  </section>;
}

function Intro({ definition, busy, onStart }: { definition: Definition; busy: boolean; onStart: () => void }) {
  const minutes = Math.round(definition.time_limit_seconds / 60);
  const rules = [
    `${definition.questions.length} puzzles, ${minutes} minutes. The timer starts when you press Start and keeps running if you leave the page.`,
    "Each puzzle is a 3 × 3 grid with the last cell missing. Pick the option from A to F that completes the pattern.",
    "Puzzles get harder as you go, and harder ones are worth more points. Skip one and come back to it if you are stuck.",
    "Answers save as you go. When time is up, the answers you have chosen are submitted for you.",
    "You have one attempt. Your result appears as soon as you submit.",
  ];
  return <div className="mt-5 grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,1fr)_15rem] lg:items-start">
    <div>
      <p className="text-sm leading-7 text-slate-600">{definition.instruction}</p>
      <ul className="mt-4 space-y-2.5">{rules.map(rule => <li key={rule} className="flex gap-3 text-sm leading-6 text-slate-700 dark:text-slate-600"><Check aria-hidden className="mt-1 size-4 shrink-0 text-brand-500" />{rule}</li>)}</ul>
      <button type="button" disabled={busy} onClick={onStart} className={buttonClass({ size: "lg", className: "mt-6" })}>{busy ? <Spinner /> : <Clock3 aria-hidden />}{busy ? "Starting…" : `Start the ${minutes}-minute test`}</button>
      <p className="mt-3 text-xs text-slate-500">Find a quiet place first. Pen and paper are fine; please work alone.</p>
    </div>
    <figure className="mx-auto w-full max-w-[15rem] rounded-2xl p-3 ring-1 ring-slate-200/80" style={{ background: "#fff" }}>
      <Image unoptimized src={`${definition.image_base}/q01.svg`} alt="Example puzzle: a 3 by 3 grid with the bottom-right cell missing" width={338} height={338} className="h-auto w-full" />
      <figcaption className="mt-2 text-center text-xs text-slate-500">Puzzle 1 · the easiest</figcaption>
    </figure>
  </div>;
}

function Puzzle({ definition, question, total, choice, disabled, onChoose }: { definition: Definition; question: Question; total: number; choice?: number; disabled: boolean; onChoose: (choice: number) => void }) {
  const base = `${definition.image_base}/q${pad(question.question)}`;
  // Grid geometry from the exported SVG: 4pt padding, 110pt cells, 338pt square.
  const cell = { left: `${224 / 338 * 100}%`, top: `${224 / 338 * 100}%`, size: `${110 / 338 * 100}%` };
  return <div className="mt-5 grid grid-cols-1 gap-6 lg:grid-cols-2 lg:items-start">
    <figure className="min-w-0">
      <figcaption className="mb-3 flex items-baseline justify-between gap-3"><span className="text-lg font-semibold tracking-tight">Question {question.question} <span className="text-sm font-normal text-slate-400">of {total}</span></span><span className="text-xs font-medium text-slate-500">{question.points} {question.points === 1 ? "point" : "points"}</span></figcaption>
      <div className="relative mx-auto max-w-[26rem] rounded-2xl p-3 shadow-[0_1px_2px_rgb(40_24_80/0.05),0_20px_40px_-30px_rgb(76_29_149/0.55)] ring-1 ring-slate-200/80" style={{ background: "#fff" }}>
        <div className="relative">
          <Image unoptimized priority key={base} src={`${base}.svg`} alt={`Question ${question.question}: 3 by 3 pattern grid with the bottom-right cell missing`} width={338} height={338} className="h-auto w-full select-none" draggable={false} />
          <div aria-hidden className={cn("absolute grid place-items-center transition-colors duration-200", choice === undefined ? "bg-brand-50" : "bg-brand-50/60")} style={{ left: cell.left, top: cell.top, width: cell.size, height: cell.size }}>
            {choice === undefined ? <span className="text-4xl font-semibold text-brand-400" style={{ fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' }}>?</span>
              : <Image unoptimized src={`${base}-${definition.options[choice].toLowerCase()}.svg`} alt="" width={110} height={110} className="h-full w-full" />}
          </div>
        </div>
      </div>
    </figure>
    <fieldset disabled={disabled} className="min-w-0">
      <legend className="mb-3 text-sm font-semibold">Choose the missing piece</legend>
      <div className="grid grid-cols-3 gap-2.5 sm:gap-3">{definition.options.map((letter, i) => {
        const picked = choice === i;
        return <button key={letter} type="button" aria-pressed={picked} aria-label={`Option ${letter}`} onClick={() => onChoose(i)}
          className={cn("group relative rounded-2xl p-2 text-left ring-1 ring-inset transition duration-150 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-200 active:scale-[0.98] disabled:opacity-60",
            picked ? "ring-2 ring-brand-500 shadow-[0_10px_24px_-14px_rgb(109_40_217/0.8)]" : "ring-slate-200/90 hover:ring-brand-300")} style={{ background: "#fff" }}>
          <span className={cn("absolute left-2 top-2 grid size-6 place-items-center rounded-lg text-xs font-semibold", picked ? "bg-brand-600 text-white" : "bg-slate-100 text-slate-600")}>{letter}</span>
          <Image unoptimized src={`${base}-${letter.toLowerCase()}.svg`} alt="" width={110} height={110} className="h-auto w-full select-none" draggable={false} />
        </button>;
      })}</div>
    </fieldset>
  </div>;
}

function Navigator({ questions, answers, index, onGo }: { questions: Question[]; answers: Record<number, number>; index: number; onGo: (index: number) => void }) {
  const bands = [...new Set(questions.map(q => q.points))];
  return <nav aria-label="Questions" className="mt-6 grid grid-cols-1 gap-4 sm:grid-cols-2">{bands.map(points => {
    const group = questions.filter(q => q.points === points);
    return <div key={points}>
      <p className="mb-2 text-xs text-slate-500">Questions {group[0].question}–{group[group.length - 1].question} · {points} {points === 1 ? "point" : "points"} each</p>
      <ol className="flex flex-wrap gap-1.5">{group.map(q => {
        const at = questions.indexOf(q), done = answers[q.question] !== undefined, here = at === index;
        return <li key={q.question}><button type="button" onClick={() => onGo(at)} aria-current={here ? "step" : undefined} aria-label={`Question ${q.question}${done ? ", answered" : ""}`}
          className={cn("grid size-8 place-items-center rounded-lg text-xs font-semibold tabular-nums transition focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-100",
            here ? "bg-brand-600 text-white shadow-[0_6px_14px_-8px_rgb(109_40_217/0.9)]" : done ? "bg-brand-100 text-brand-800 hover:bg-brand-200 dark:bg-brand-500/20 dark:text-[#ddd3ff]" : "bg-slate-100/80 text-slate-500 hover:bg-slate-200 dark:bg-white/5")}>{q.question}</button></li>;
      })}</ol>
    </div>;
  })}</nav>;
}

function Countdown({ remaining, total }: { remaining: number; total: number }) {
  const low = remaining <= 60, warn = remaining <= 300;
  // Text changes only at the thresholds, so screen readers hear two announcements, not a ticking clock.
  const announce = remaining === 0 ? "Time is up" : low ? "Less than a minute left" : warn ? "Less than 5 minutes left" : "";
  return <div className="flex items-center gap-3">
    <div aria-hidden className="hidden h-1.5 w-28 overflow-hidden rounded-full bg-slate-200/70 sm:block dark:bg-white/10"><div className={cn("h-full rounded-full transition-[width] duration-300 motion-reduce:transition-none", low ? "bg-rose-500" : warn ? "bg-amber-500" : "bg-brand-500")} style={{ width: `${remaining / total * 100}%` }} /></div>
    <span role="timer" aria-label={`Time left ${clockText(remaining)}`} className={cn("inline-flex h-9 items-center gap-1.5 rounded-xl px-3 text-base font-semibold tabular-nums ring-1 ring-inset",
      low ? "bg-rose-50 text-rose-700 ring-rose-200" : warn ? "bg-amber-50 text-amber-800 ring-amber-200" : "bg-brand-50 text-brand-800 ring-brand-100 dark:bg-brand-500/10 dark:text-[#ddd3ff] dark:ring-brand-400/20")}><Timer aria-hidden className="size-4" />{clockText(remaining)}</span>
    <span className="sr-only" aria-live="assertive">{announce}</span>
  </div>;
}

function SaveStatus({ unsaved, error, onRetry }: { unsaved: boolean; error: string; onRetry: () => void }) {
  if (unsaved && error) return <span className="inline-flex items-center gap-1.5 text-xs font-medium text-rose-700">Not saved<button type="button" onClick={onRetry} className="underline underline-offset-2">Retry</button></span>;
  if (unsaved) return <span className="inline-flex items-center gap-1.5 text-xs text-slate-500"><Spinner />Saving…</span>;
  return <span className="inline-flex items-center gap-1 text-xs text-slate-500"><Check aria-hidden className="size-3.5 text-emerald-600" />Saved</span>;
}
