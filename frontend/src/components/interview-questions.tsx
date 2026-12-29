"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown, Pencil, PenLine, Plus, RotateCcw, Save, Trash2 } from "lucide-react";
import { CodingLanguagePicker } from "@/components/coding-language-picker";
import { findCodingLanguage } from "@/lib/coding-languages";
import { CopyButton } from "@/components/ui/copy-button";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { useConfirm } from "@/components/ui/dialog";
import { autoTextareaClass, buttonClass, cn, inputClass } from "@/components/ui/styles";
import { useUnsavedWork } from "@/components/unsaved-work";
import { levelLabel } from "@/lib/vacancies";
import { ANSWER_LEVELS, BATCH, CODING_DIFFICULTIES, MAX_QUESTIONS, MAX_WRITE, QUESTION_TYPES, jobRunning, questionApi, type BankQuestion, type CodingDifficulty, type QuestionBankView, type QuestionType } from "@/lib/interview-questions";

const muted = "text-slate-500 dark:text-[#a9a3b5]";
const label = "mb-1.5 block text-xs font-semibold text-slate-700 dark:text-[#d9d3e6]";
const field = cn(inputClass, "h-11");
const subhead = "text-[13px] font-bold text-[#17122b] dark:text-[#f4f1fa]";
const chip = "rounded-full bg-[#f0ebff] px-2.5 py-0.5 text-[12px] font-semibold text-[#4c2fb8] dark:bg-[#a594ff]/15 dark:text-[#d6ceff]";
const body = "text-[14.5px] leading-7 text-[#2b2540] dark:text-[#ddd7e8]";

const blank = (): BankQuestion => ({ skill: "", type: "scenario", question: "", answer: "", solution: "", key_points: [],
  answer_levels: [], red_flags: [], follow_ups: [], source: "staff" });
const lines = (text: string) => text.split("\n").map(v => v.trim().replace(/\s+/g, " ")).filter(Boolean);
const message = (e: unknown, fallback: string) => e instanceof Error ? e.message : fallback;

const tidy = (text: string) => text.trim().replace(/\s+/g, " ");
/** Tells the Question Bank page its counts changed. */
export const QUESTIONS_CHANGED = "wehire:questions-changed";
const changed = () => window.dispatchEvent(new Event(QUESTIONS_CHANGED));

/** One level's technical interview questions: the pill toolbar (lead holds the level switch) and the question list.
 * The level's coding language and difficulty sit beside Coding; writing with AI saves them first. */
export function QuestionBankPanel({ vacancyId, level, lead }: { vacancyId: number; level: string; lead: ReactNode }) {
  const [view, setView] = useState<QuestionBankView | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [count, setCount] = useState(3);
  const [coding, setCoding] = useState(true);
  const [editing, setEditing] = useState<number | null>(null);
  const [draft, setDraft] = useState<BankQuestion | null>(null);
  // null until staff type: the field then shows the level's saved coding language.
  const [language, setLanguage] = useState<string | null>(null);
  // null until staff choose: the picker then shows the level's saved difficulty (or its default).
  const [difficulty, setDifficulty] = useState<CodingDifficulty | null>(null);
  const [confirm, confirmDialog] = useConfirm();

  const load = useCallback(() => questionApi.get(vacancyId).then(next => { setView(next); setError(""); },
    e => setError(message(e, "The interview questions could not be loaded."))), [vacancyId]);
  useEffect(() => { void load(); }, [load]);
  const bank = view?.banks.find(b => b.level === level);
  const running = jobRunning(bank?.job ?? null);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(timer);
  }, [running, load]);

  // The AI finished writing: the question count changed.
  const wasRunning = useRef(running);
  useEffect(() => { if (wasRunning.current && !running) changed(); wasRunning.current = running; }, [running]);

  const failed = bank?.job?.status === "failed" && !running;
  const locked = !view?.can_edit || !bank || running || busy;
  const hasAi = Boolean(bank?.questions.some(q => q.source === "ai"));
  const name = level ? levelLabel(level) : "";
  const languageText = language ?? bank?.coding_language ?? "";
  const languageDirty = language !== null && tidy(language) !== (bank?.coding_language ?? "");
  const difficultyValue: CodingDifficulty = difficulty ?? bank?.coding_difficulty ?? "medium";
  const settingsDirty = languageDirty || (difficulty !== null && difficulty !== bank?.coding_difficulty);

  async function write() {
    if (hasAi && !(await confirm({ title: "Write the questions again?", confirmLabel: "Write again",
      message: `The AI replaces its ${name ? `${name} ` : ""}questions with ${count} new ones. Questions you added yourself are kept.` }))) return;
    setBusy(true); setError("");
    // A listed language is saved by its proper name ("sql coding" becomes "SQL"); anything else as typed.
    const codingLanguage = findCodingLanguage(languageText)?.name ?? tidy(languageText);
    try { setView(await questionApi.write(vacancyId, level, count, coding, codingLanguage, difficultyValue)); setLanguage(null); setDifficulty(null); }
    catch (e) { setError(message(e, "The questions could not be requested. Try again.")); }
    finally { setBusy(false); }
  }
  async function save(questions: BankQuestion[]) {
    if (!bank) return false;
    setBusy(true); setError("");
    try { setView(await questionApi.save(vacancyId, { level, revision: bank.revision, questions })); setEditing(null); setDraft(null); changed(); return true; }
    catch (e) { setError(message(e, "Not saved. Try again.")); return false; }
    finally { setBusy(false); }
  }
  function open(at: number) {
    if (!bank) return;
    setEditing(at); setDraft(at < bank.questions.length ? structuredClone(bank.questions[at]) : blank()); setError("");
  }
  function cancel() { setEditing(null); setDraft(null); setError(""); }
  /** The level's questions with the open one saved into them, or what to fix first. */
  function prepared(): BankQuestion[] | string {
    if (!bank || !draft || editing === null) return "Open a question first.";
    const question = draft.question.trim();
    if (question.length < 5) return "Write the question first.";
    const levels = draft.answer_levels.map(v => v.trim());
    if (levels.some(Boolean) && levels.some(v => !v)) return "Fill in all four answer levels, or leave them all empty.";
    const cleaned = { ...draft, question, skill: draft.skill.trim().replace(/\s+/g, " "), answer: draft.answer.trim(),
      solution: draft.type === "coding" ? (draft.solution ?? "").replace(/^\s*\n|\s+$/g, "") : "", answer_levels: levels.some(Boolean) ? levels : [] };
    return editing < bank.questions.length ? bank.questions.map((q, i) => i === editing ? cleaned : q) : [...bank.questions, cleaned];
  }
  function commit() {
    const next = prepared();
    if (typeof next === "string") { setError(next); return; }
    void save(next);
  }
  // An open question with changes is lost on leaving the vacancy: report it so the page can ask.
  const original = bank && editing !== null ? (editing < bank.questions.length ? bank.questions[editing] : blank()) : null;
  const questionChanged = Boolean(draft && original && JSON.stringify(draft) !== JSON.stringify(original));
  const ready = questionChanged ? prepared() : null;
  useUnsavedWork("technical-question", questionChanged ? { kind: "edit", label: `a ${name ? `${name} ` : ""}technical question`,
    blocker: typeof ready === "string" ? ready : undefined, save: async () => { const next = prepared(); return typeof next !== "string" && save(next); } } : null);

  return <div aria-label="Technical interview questions">
    {confirmDialog}
    {/* Hidden when empty: a one-level role the AI cannot write for yet has no level switch and no write controls. */}
    {(lead || view?.can_write) && <div className="mt-6 flex flex-wrap items-center gap-2 rounded-[1.75rem] border border-[#e7e1f3] bg-[#faf8fd] p-2 lg:rounded-full dark:border-white/10 dark:bg-white/[0.04]">
      {lead}
      {view?.can_write && <div className="ml-auto flex flex-wrap items-center gap-2">
        <select value={count} disabled={locked} onChange={e => setCount(Number(e.target.value))} aria-label="How many questions to write"
          className="h-9 !min-h-9 cursor-pointer rounded-full border border-[#e7e1f3] bg-white pl-3.5 text-[13px] font-semibold text-slate-800 outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5] disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-[#26232e] dark:text-[#ece8f3]">
          {Array.from({ length: MAX_WRITE }, (_, i) => i + 1).map(n => <option key={n} value={n}>{n} {n === 1 ? "question" : "questions"}</option>)}</select>
        <label title="Include one coding question if the role writes code" className="flex cursor-pointer items-center gap-2 px-1.5 text-[13px] font-medium text-slate-700 dark:text-[#d9d3e6]">
          <input type="checkbox" checked={coding} disabled={locked} onChange={e => setCoding(e.target.checked)} className="size-4 accent-[#6d4ae0]" />Coding</label>
        {coding && <CodingLanguagePicker value={languageText} onChange={setLanguage} disabled={locked} label={`${name ? `${name} ` : ""}coding language`} />}
        {coding && <select value={difficultyValue} disabled={locked} onChange={e => setDifficulty(e.target.value as CodingDifficulty)}
          aria-label={`${name ? `${name} ` : ""}coding difficulty`} title={CODING_DIFFICULTIES[difficultyValue].hint}
          className="h-9 !min-h-9 cursor-pointer rounded-full border border-[#e7e1f3] bg-white pl-3.5 text-[13px] font-semibold text-slate-800 outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5] disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-[#26232e] dark:text-[#ece8f3]">
          {(Object.keys(CODING_DIFFICULTIES) as CodingDifficulty[]).map(key => <option key={key} value={key}>{CODING_DIFFICULTIES[key].label}</option>)}</select>}
        <button type="button" disabled={locked} onClick={() => void write()} title={settingsDirty ? "Saves the coding settings, then writes the questions" : undefined}
          className={buttonClass({ size: "sm", className: "h-9 px-4 text-[13px]" })}>
          {busy || running ? <Spinner /> : hasAi ? <RotateCcw data-button-icon aria-hidden /> : <PenLine data-button-icon aria-hidden />}
          {running ? "Writing…" : hasAi ? "Write again" : "Write with AI"}</button>
      </div>}
    </div>}

    {view && !view.role_approved && view.can_edit && <Alert tone="info" className="mt-4">Approve the role configuration before the AI can write questions. You can still add your own.</Alert>}
    {running && <p className={cn("mt-4 flex items-center gap-2 px-1 text-sm", muted)} role="status"><Spinner />Writing the questions with model answers. This takes about a minute for every {BATCH} questions.</p>}
    {failed && <Alert className="mt-4">{(bank?.job?.failure_reason || "The questions could not be written").replace(/\.?\s*$/, ".")} Try again.</Alert>}
    {error && <Alert className="mt-4" action={!view ? <button type="button" onClick={() => void load()} className={buttonClass({ variant: "secondary", size: "sm" })}>Try again</button> : undefined}>{error}</Alert>}

    {!view || !bank ? !error && <div className={cn("mt-5 flex items-center gap-2 px-1 text-sm", muted)}><Spinner />Loading the interview questions…</div> : <>
      {bank.questions.length === 0 && !running && editing === null
        && <p className={cn("mt-4 rounded-2xl bg-[#faf8fd] p-4 text-sm dark:bg-white/[0.04]", muted)}>No {name ? `${name} ` : ""}questions yet.{view.can_write ? " Write them with AI, or add your own." : " Add your own."}</p>}
      {bank.questions.length > 1 && <div className="mt-4 flex items-center justify-between gap-3 px-1">
        <p className={cn("text-[13px]", muted)}>{bank.questions.length} questions{name ? ` for ${name}` : ""}</p>
        <CopyButton text={bank.questions.map((q, i) => `${i + 1}. ${q.question}`).join("\n\n")} label="Copy all questions" caption="Copy all" />
      </div>}
      <ol className="mt-3 divide-y divide-[#e7e1f3] dark:divide-white/10">{bank.questions.map((q, i) => <li key={q.key ?? i}>
        {editing === i && draft
          ? <div className="py-3"><QuestionForm draft={draft} onChange={setDraft} saving={busy} onSave={commit} onCancel={cancel} /></div>
          : <QuestionView q={q} number={i + 1} editable={view.can_edit} disabled={locked || editing !== null}
            onEdit={() => open(i)} onRemove={() => void save(bank.questions.filter((_, j) => j !== i))} />}
      </li>)}</ol>
      {editing === bank.questions.length && draft && <div className="mt-2"><QuestionForm draft={draft} onChange={setDraft} saving={busy} onSave={commit} onCancel={cancel} /></div>}
      {view.can_edit && editing === null && bank.questions.length < MAX_QUESTIONS && <button type="button" disabled={locked} onClick={() => open(bank.questions.length)}
        className={buttonClass({ variant: "ghost", size: "sm", className: "mt-2" })}><Plus data-button-icon aria-hidden />Add a question</button>}
    </>}
  </div>;
}

/** Weak → Excellent: red, amber, green, purple, the same order as the feedback score sheet. */
const LEVEL_TONES = [
  { row: "bg-[#fdecea] dark:bg-[#d9473b]/15", label: "text-[#b3261e] dark:text-[#ff9b90]" },
  { row: "bg-[#fff4e0] dark:bg-[#e2a03a]/15", label: "text-[#9a5b00] dark:text-[#f3c47a]" },
  { row: "bg-[#e7f7ef] dark:bg-[#2fb37a]/15", label: "text-[#0f7a55] dark:text-[#7fd9ad]" },
  { row: "bg-[#efeafe] dark:bg-[#a594ff]/15", label: "text-[#4527b0] dark:text-[#cfc6ff]" },
];

function Box({ title, dot, children }: { title: string; dot: string; children: ReactNode }) {
  return <div className="min-w-0 rounded-[1.25rem] border border-[#e7e1f3] p-4 dark:border-white/10">
    <p className="mb-2.5 flex items-center gap-2 text-[13px] font-bold text-[#17122b] dark:text-[#f4f1fa]"><span aria-hidden className={cn("size-2 rounded-full", dot)} />{title}</p>
    {children}
  </div>;
}

function QuestionView({ q, number, editable, disabled, onEdit, onRemove }: {
  q: BankQuestion; number: number; editable: boolean; disabled: boolean; onEdit: () => void; onRemove: () => void;
}) {
  const code = q.type === "coding";
  const guide = q.answer_levels.length === 4;
  const solution = code ? q.solution ?? "" : "";
  const left = Boolean(q.answer || solution);
  const boxes = [q.key_points, q.red_flags, q.follow_ups].filter(list => list.length > 0);
  const pre = "mt-1.5 overflow-x-auto rounded-2xl bg-[#1d1b22] px-4 py-3 font-mono text-[13px] leading-6 text-[#e9e4f5] [color-scheme:dark] dark:bg-[#141218] dark:ring-1 dark:ring-white/10";
  return <details className="group/q">
    <summary className="group grid cursor-pointer list-none grid-cols-[2rem_1fr_auto] items-start gap-3.5 rounded-2xl px-1 py-4 outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5] [&::-webkit-details-marker]:hidden">
      <span className="grid size-8 place-items-center rounded-full bg-[#f0ebff] text-sm font-bold text-[#4c2fb8] tabular-nums dark:bg-[#a594ff]/15 dark:text-[#d6ceff]">{number}</span>
      <span className="min-w-0">
        <span className="block text-[15.5px] leading-7 whitespace-pre-line text-[#17122b] dark:text-[#f4f1fa]">{q.question}</span>
        <span className="mt-2 flex flex-wrap gap-1.5">
          {q.skill && <span className={chip}>{q.skill}</span>}
          <Badge tone={code ? "info" : "neutral"}>{QUESTION_TYPES[q.type]}</Badge>
          {q.source === "staff" && <Badge>Added by staff</Badge>}</span></span>
      <span className="flex items-center gap-1">
        <CopyButton text={q.question} label={`Copy question ${number}`} />
        <ChevronDown aria-hidden className={cn("size-4 transition group-open/q:rotate-180", muted)} />
      </span>
    </summary>
    <div className="space-y-5 pr-1 pb-5 pl-[3.25rem]">
      {(left || guide) && <div className={cn("grid gap-6", left && guide && "lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]")}>
        {left && <div className="min-w-0 space-y-4">
          {solution && <div><p className={subhead}>Model solution</p><pre className={pre}>{solution}</pre></div>}
          {q.answer && <div><p className={subhead}>{solution ? "Why it works" : code ? "Model solution" : "Model answer"}</p>
            {/* Older coding questions kept code and explanation together in answer, often on one line: wrap it. */}
            {code && !solution
              ? <pre className={cn(pre, "whitespace-pre-wrap break-words")}>{q.answer}</pre>
              : <p className={cn("mt-1.5 whitespace-pre-wrap", body)}>{q.answer}</p>}</div>}
        </div>}
        {guide && <div className="min-w-0"><p className={subhead}>What each rating sounds like</p>
          <ol className={cn("mt-1.5 grid gap-2", !left && "lg:grid-cols-2")}>{q.answer_levels.map((text, i) => <li key={i}
            className={cn("grid grid-cols-[6.25rem_1fr] items-start gap-3 rounded-2xl px-3.5 py-2.5", LEVEL_TONES[i].row)}>
            <span className={cn("text-[13.5px] font-bold", LEVEL_TONES[i].label)}>{i + 1} · {ANSWER_LEVELS[i]}</span>
            <span className="text-[14px] leading-6 text-[#17122b] dark:text-[#ece8f3]">{text}</span></li>)}</ol></div>}
      </div>}
      {boxes.length > 0 && <div className={cn("grid gap-3.5", boxes.length === 2 ? "md:grid-cols-2" : boxes.length === 3 && "md:grid-cols-3")}>
        {q.key_points.length > 0 && <Box title="Key points" dot="bg-[#0f8a5f] dark:bg-[#4fc995]">
          <ul className="space-y-2">{q.key_points.map((p, i) => <li key={i} className="flex gap-2.5 text-[14px] leading-6 text-[#17122b] dark:text-[#ece8f3]">
            <span aria-hidden className="mt-1 size-4 shrink-0 rounded-[5px] border-[1.5px] border-[#9fd9bf] bg-[#e7f7ef] dark:border-[#4fc995]/50 dark:bg-[#4fc995]/10" />{p}</li>)}</ul></Box>}
        {q.red_flags.length > 0 && <Box title="Red flags" dot="bg-[#c2352b] dark:bg-[#ff8a7f]">
          <ul className="space-y-2">{q.red_flags.map((p, i) => <li key={i} className="flex gap-2.5 text-[14px] leading-6 text-[#a32020] dark:text-[#ffaaa2]">
            <span aria-hidden className="mt-1 grid size-4 shrink-0 place-items-center rounded-full bg-[#fdecea] text-[10.5px] font-extrabold dark:bg-[#d9473b]/20">!</span>{p}</li>)}</ul></Box>}
        {q.follow_ups.length > 0 && <Box title="Follow-ups" dot="bg-[#5b3bd0] dark:bg-[#a594ff]">
          <ul className="space-y-2">{q.follow_ups.map((p, i) => <li key={i} className="rounded-[1rem_1rem_1rem_0.3rem] bg-[#f3effe] px-3.5 py-2.5 text-[14px] leading-6 text-[#17122b] dark:bg-[#a594ff]/12 dark:text-[#ece8f3]">{p}</li>)}</ul></Box>}
      </div>}
      {editable && <div className="flex gap-2">
        <button type="button" disabled={disabled} onClick={onEdit} className={buttonClass({ variant: "secondary", size: "sm" })}><Pencil data-button-icon aria-hidden />Edit</button>
        <button type="button" disabled={disabled} onClick={onRemove} className={buttonClass({ variant: "ghost", size: "sm" })}><Trash2 data-button-icon aria-hidden />Delete</button>
      </div>}
    </div>
  </details>;
}

function QuestionForm({ draft, onChange, saving, onSave, onCancel }: {
  draft: BankQuestion; onChange: (next: BankQuestion) => void; saving: boolean; onSave: () => void; onCancel: () => void;
}) {
  const set = (next: Partial<BankQuestion>) => onChange({ ...draft, ...next });
  const levels = draft.answer_levels.length === 4 ? draft.answer_levels : ["", "", "", ""];
  const list = (title: string, value: string[], key: "key_points" | "red_flags" | "follow_ups", max: number, hint: string) =>
    <ListField title={title} hint={hint} value={value} onChange={next => set({ [key]: next.slice(0, max) } as Partial<BankQuestion>)} />;
  return <div className="space-y-3 rounded-xl border border-[#d9cdfb] bg-white p-4 dark:border-[#a594ff]/30 dark:bg-[#1d1b22]">
    <label className="block"><span className={label}>Question</span>
      <textarea value={draft.question} maxLength={1500} rows={1} onChange={e => set({ question: e.target.value })} placeholder="What the interviewer asks, out loud" className={autoTextareaClass} /></label>
    <div className="grid gap-3 sm:grid-cols-2">
      <label className="block"><span className={label}>Skill it tests <span className={cn("font-normal", muted)}>optional</span></span>
        <input value={draft.skill} maxLength={80} onChange={e => set({ skill: e.target.value })} placeholder="e.g. API integration" className={field} /></label>
      <label className="block"><span className={label}>Type</span>
        <select value={draft.type} onChange={e => set({ type: e.target.value as QuestionType })} className={field}>
          {(Object.keys(QUESTION_TYPES) as QuestionType[]).map(t => <option key={t} value={t}>{QUESTION_TYPES[t]}</option>)}</select></label>
    </div>
    {draft.type === "coding" && <label className="block"><span className={label}>Model solution <span className={cn("font-normal", muted)}>the working code, optional</span></span>
      <textarea value={draft.solution ?? ""} maxLength={3000} rows={4} spellCheck={false} onChange={e => set({ solution: e.target.value })}
        className={cn(autoTextareaClass, "font-mono text-sm")} /></label>}
    <label className="block"><span className={label}>{draft.type === "coding" ? "Why it works" : "Model answer"} <span className={cn("font-normal", muted)}>optional</span></span>
      <textarea value={draft.answer} maxLength={4000} rows={2} onChange={e => set({ answer: e.target.value })} className={autoTextareaClass} /></label>
    {list("Key points", draft.key_points, "key_points", 6, "one per line, up to 6")}
    <fieldset><legend className={label}>What each rating sounds like <span className={cn("font-normal", muted)}>optional, all four or none</span></legend>
      <div className="grid gap-2 sm:grid-cols-2">{levels.map((text, i) => <input key={i} value={text} maxLength={300} aria-label={`Rating ${i + 1}, ${ANSWER_LEVELS[i]}`}
        placeholder={`${i + 1} · ${ANSWER_LEVELS[i]}`} onChange={e => set({ answer_levels: levels.map((v, j) => j === i ? e.target.value : v) })} className={field} />)}</div></fieldset>
    <div className="grid gap-3 sm:grid-cols-2">
      {list("Red flags", draft.red_flags, "red_flags", 4, "one per line")}
      {list("Follow-up questions", draft.follow_ups, "follow_ups", 3, "one per line")}
    </div>
    <div className="flex gap-2">
      <button type="button" disabled={saving} onClick={onSave} className={buttonClass({ size: "sm" })}>{saving ? <Spinner /> : <Save data-button-icon aria-hidden />}Save question</button>
      <button type="button" disabled={saving} onClick={onCancel} className={buttonClass({ variant: "ghost", size: "sm" })}>Cancel</button>
    </div>
  </div>;
}

/** One item per line. The text is kept as typed, so Enter starts a new line; the list is read from it. */
function ListField({ title, hint, value, onChange }: { title: string; hint: string; value: string[]; onChange: (next: string[]) => void }) {
  const [text, setText] = useState(() => value.join("\n"));
  return <label className="block"><span className={label}>{title} <span className={cn("font-normal", muted)}>{hint}</span></span>
    <textarea value={text} rows={2} onChange={e => { setText(e.target.value); onChange(lines(e.target.value)); }} className={autoTextareaClass} /></label>;
}
