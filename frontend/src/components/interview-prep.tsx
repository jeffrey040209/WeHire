"use client";

import Link from "next/link";
import { FormMark } from "@/components/ui/form-mark";
import "./interview-prep.css";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { Check, ChevronDown, CircleHelp, Ear, ExternalLink, FileText, MapPin, PenLine, Plus, Printer, RotateCcw, Trash2, Users, Video } from "lucide-react";
import { GoogleMeetMark } from "@/components/ui/google-mark";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { LiveBadge, liveAt, useNow } from "@/components/interview-live";
import { useConfirm } from "@/components/ui/dialog";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { autoTextareaClass, buttonClass, cn } from "@/components/ui/styles";
import { recommendationTones } from "@/components/ui/tones";
import { levelLabel } from "@/lib/vacancies";
import { ANSWER_LEVELS } from "@/lib/interview-questions";
import { formatInterviewDuration, interviewSeconds, prepApi, stubParts, type PrepConfirm, type PrepGap, type PrepQuestion, type PrepSheet } from "@/lib/interviews";

const fact = "prep-fact inline-flex min-w-0 max-w-full items-center gap-1.5 rounded-full bg-[#faf8ff] px-3 py-1.5 text-[13px] text-slate-700 ring-1 ring-inset ring-slate-200/80 dark:bg-white/5 dark:text-slate-600 dark:ring-white/10 [&>svg]:size-3.5 [&>svg]:shrink-0 [&>svg]:text-slate-500 print:bg-white";
const box = "rounded-[1.75rem] bg-white ring-1 ring-inset ring-slate-200/80 dark:bg-[#1d1b22] dark:ring-white/10 print:rounded-none print:ring-0";
const heading = "flex flex-wrap items-center gap-x-3 gap-y-1 text-base font-semibold tracking-tight text-slate-900 dark:text-white";
const muted = "prep-muted text-slate-500 dark:text-slate-500";

const ALIGNMENT: Record<string, string> = { strong: "Strong alignment", partial: "Partial alignment", limited: "Limited alignment" };
const CONFIRM_TONE: Record<string, "warning" | "danger" | "brand"> = { not_stated: "warning", unclear: "warning", no_evidence: "brand", below: "danger", declined: "danger", contradicted: "danger" };
const CONFIRM_TAG: Record<string, string> = { not_stated: "Not on resume", unclear: "Unclear answer", no_evidence: "No evidence", below: "Below minimum", declined: "Answered no", contradicted: "Resume differs" };

const years = (value: number | null) => value == null ? "–" : `${Math.round(value * 10) / 10}`;

/** Four small bars for a 0–4 rating: amber for 2, red below. */
function Rating({ value }: { value: number }) {
  return <span className="prep-rating inline-flex gap-[3px]" role="img" aria-label={`Rated ${value} of 4`}>
    {[1, 2, 3, 4].map(step => <i key={step} className={cn("h-1.5 w-4 rounded-full", value >= step ? value < 2 ? "bg-[#d9473b]" : "bg-[#e08a12]" : value >= step - 0.5 ? "bg-[#f0c27a]" : "bg-[#ece7f5] dark:bg-white/10")} />)}
  </span>;
}

function Glance({ sheet }: { sheet: PrepSheet }) {
  const { glance } = sheet;
  const category = glance.category ? recommendationTones[glance.category]?.label : null;
  const cells = [
    { k: "Level", v: sheet.role.level ? levelLabel(sheet.role.level) : "–", sub: null },
    { k: "Years in this work", v: years(glance.relevant_years), sub: glance.field_years != null ? `${years(glance.field_years)} in the field` : null },
    { k: "IQ test", v: glance.iq?.iq != null ? `${glance.iq.iq}` : "–", sub: glance.iq?.percentile != null ? `${glance.iq.percentile}th percentile` : glance.iq ? null : "Not taken" },
    { k: "DISC role fit", v: glance.disc ? ALIGNMENT[glance.disc]?.replace(" alignment", "") ?? glance.disc : "–", sub: glance.disc ? "Advisory only" : "Not available" },
  ];
  return <div className="prep-glance grid grid-cols-2 border-b border-slate-200/80 md:grid-cols-[1.3fr_repeat(4,1fr)] dark:border-white/10">
    <div className="col-span-2 px-5 py-4 md:col-span-1 md:px-6">
      <p className={cn("text-xs", muted)}>Resume score</p>
      <p className="mt-0.5 text-xl font-bold tracking-tight text-slate-900 tabular-nums dark:text-white">{glance.score != null ? Math.round(glance.score) : "–"}
        <span className={cn("ml-1 text-[13px] font-semibold", muted)}>/ 100{category ? ` · ${category}` : ""}</span></p>
      {glance.score != null && <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[#eee9f6] dark:bg-white/10"><i className="block h-full rounded-full bg-linear-90 from-[#7b5cf0] to-[#4c2fb8]" style={{ width: `${Math.min(100, Math.max(0, glance.score))}%` }} /></div>}
    </div>
    {cells.map(cell => <div key={cell.k} className="border-t border-slate-200/80 px-5 py-4 md:border-t-0 md:border-l md:px-6 dark:border-white/10 [&:nth-child(odd)]:border-l">
      <p className={cn("text-xs", muted)}>{cell.k}</p>
      <p className="mt-0.5 text-xl font-bold tracking-tight text-slate-900 tabular-nums dark:text-white">{cell.v}</p>
      {cell.sub && <p className={cn("text-xs", muted)}>{cell.sub}</p>}
    </div>)}
  </div>;
}

function ConfirmList({ items }: { items: PrepConfirm[] }) {
  return <section aria-labelledby="prep-confirm">
    <h2 id="prep-confirm" className={heading}>Confirm in the interview <span className={cn("text-xs font-medium", muted)}>From the requirement checks; ask each one</span></h2>
    <ul className="mt-3 space-y-2.5">
      {items.map((item, index) => <li key={index} className="prep-card break-inside-avoid rounded-2xl bg-[#fffaf0] p-4 ring-1 ring-inset ring-[#f3e3c2] dark:bg-[#2a2418] dark:ring-[#4a3d22]">
        <div className="flex flex-wrap items-center gap-2">
          <p className="mr-auto text-[14.5px] font-semibold text-slate-900 dark:text-white">{item.title}</p>
          <Badge tone={CONFIRM_TONE[item.state] ?? "warning"}>{CONFIRM_TAG[item.state] ?? "Check"}</Badge>
        </div>
        {(item.required || item.found) && <p className={cn("mt-1 text-[13px] leading-5", muted)}>
          {item.required && <>Needs: {item.required}</>}{item.required && item.found && <br />}{item.found && <>Found: {item.found}</>}
        </p>}
        <p className="mt-2.5 flex gap-2 text-[14px] leading-6 text-slate-800 dark:text-slate-800"><CircleHelp aria-hidden className="mt-1 size-4 shrink-0 text-[#b07a12] dark:text-[#e2b765]" />{item.question}</p>
        {item.note && <p className={cn("mt-1 pl-6 text-xs", muted)}>{item.note}</p>}
      </li>)}
    </ul>
  </section>;
}

type Draft = Record<number, PrepQuestion[]>;

function QuestionRow({ q, index }: { q: PrepQuestion; index: number }) {
  return <li className="prep-question grid grid-cols-[1.5rem_1fr] gap-2.5 border-t border-dashed border-slate-200 py-2.5 text-[14px] leading-6 dark:border-white/10">
    <span className="mt-0.5 grid size-[22px] place-items-center rounded-full bg-[#f3efff] text-[11.5px] font-bold text-[#4c2fb8] dark:bg-label-brand dark:text-[#cfc6ff]">{index + 1}</span>
    <div className="min-w-0">
      <p className="text-slate-800 dark:text-slate-800">{q.question}{q.source === "staff" && <span className={cn("ml-2 text-xs", muted)}>Added by staff</span>}</p>
      {q.look_for && <p className={cn("mt-0.5 text-[12.5px] leading-5", muted)}>Listen for: {q.look_for}</p>}
    </div>
  </li>;
}

function QuestionEditor({ questions, onChange }: { questions: PrepQuestion[]; onChange: (next: PrepQuestion[]) => void }) {
  const set = (index: number, patch: Partial<PrepQuestion>) => onChange(questions.map((q, i) => i === index ? { ...q, ...patch } : q));
  return <div className="mt-2 space-y-2.5">
    {questions.map((q, index) => <div key={index} className="grid grid-cols-[1fr_auto] gap-2 rounded-2xl bg-[#faf8ff] p-2.5 dark:bg-white/[0.04]">
      <div className="space-y-2">
        <textarea aria-label={`Question ${index + 1}`} value={q.question} maxLength={300} onChange={e => set(index, { question: e.target.value })} className={cn(autoTextareaClass, "text-[14px]")} placeholder="Question to ask" />
        <textarea aria-label={`What to listen for in question ${index + 1}`} value={q.look_for} maxLength={300} onChange={e => set(index, { look_for: e.target.value })} className={cn(autoTextareaClass, "text-[13px]")} placeholder="What a good answer shows (optional)" />
      </div>
      <button type="button" aria-label={`Remove question ${index + 1}`} onClick={() => onChange(questions.filter((_, i) => i !== index))} className={buttonClass({ variant: "ghost", size: "sm", className: "self-start !px-2.5" })}><Trash2 data-button-icon aria-hidden /></button>
    </div>)}
    {questions.length < 8 && <button type="button" onClick={() => onChange([...questions, { question: "", look_for: "", source: "staff" }])} className={buttonClass({ variant: "ghost", size: "sm" })}><Plus data-button-icon aria-hidden />Add a question</button>}
  </div>;
}

function GapCard({ gap, editing, draft, onDraft }: { gap: PrepGap; editing: boolean; draft: PrepQuestion[]; onDraft: (next: PrepQuestion[]) => void }) {
  return <li className="prep-card break-inside-avoid rounded-[1.25rem] p-4 ring-1 ring-inset ring-slate-200/80 dark:ring-white/10">
    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
      <p className="text-[14.5px] font-semibold text-slate-900 dark:text-white">{gap.name}</p>
      <Rating value={gap.rating} />
      <span className={cn("text-xs tabular-nums", muted)}>{gap.rating} / 4</span>
      {gap.significance === "significant" && <Badge tone="danger">Significant gap</Badge>}
    </div>
    {gap.why && <p className={cn("mt-1.5 text-[13px] leading-5", muted)}><EmphasizedText text={gap.why} /></p>}
    {gap.quotes[0] && <blockquote className="mt-2 border-l-2 border-[#b9a6f5] py-0.5 pl-2.5 text-[12.5px] leading-5 text-slate-600 dark:text-slate-600">&ldquo;{gap.quotes[0]}&rdquo;</blockquote>}
    {editing
      ? <QuestionEditor questions={draft} onChange={onDraft} />
      : gap.questions.length > 0 && <ol className="mt-2.5">{gap.questions.map((q, index) => <QuestionRow key={index} q={q} index={index} />)}</ol>}
  </li>;
}

type GapQuestions = ReturnType<typeof useGapQuestions>;

/** Writing, regenerating and editing the gap questions. Lives above the topic views, so a draft survives switching topics. */
function useGapQuestions(sheet: PrepSheet, interviewId: number, onSheet: (s: PrepSheet) => void) {
  const [confirm, confirmDialog] = useConfirm();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Draft>({});
  const [busy, setBusy] = useState<"" | "generate" | "save">("");
  const [error, setError] = useState("");
  const { gaps, questions } = sheet;
  const running = questions.job?.status === "queued" || questions.job?.status === "running";
  const written = gaps.some(g => g.questions.length > 0);
  const failed = questions.job?.status === "failed" && !running;

  async function generate() {
    if (written && !(await confirm({ title: "Write the questions again?", confirmLabel: "Write again",
      message: "The AI replaces the questions it wrote before. Questions you added yourself stay." }))) return;
    setBusy("generate"); setError("");
    try { onSheet(await prepApi.generate(interviewId)); } catch (e) { setError(e instanceof Error ? e.message : "Could not start. Try again."); } finally { setBusy(""); }
  }
  function startEdit() {
    setDraft(Object.fromEntries(gaps.map(g => [g.criterion_id, g.questions.map(q => ({ ...q }))])));
    setEditing(true); setError("");
  }
  async function save() {
    const body = { gaps: gaps.map(g => ({ criterion_id: g.criterion_id,
      questions: (draft[g.criterion_id] ?? []).map(q => ({ ...q, question: q.question.trim(), look_for: q.look_for.trim() })).filter(q => q.question) })) };
    if (body.gaps.some(g => g.questions.some(q => q.question.length < 3))) { setError("Each question needs at least a few words."); return; }
    setBusy("save"); setError("");
    try { onSheet(await prepApi.save(interviewId, body)); setEditing(false); } catch (e) { setError(e instanceof Error ? e.message : "Not saved. Try again."); } finally { setBusy(""); }
  }
  const status = running ? "Writing the questions. This takes about a minute."
    : questions.edited_at ? `Edited ${questions.edited_at}` : questions.generated_at ? `Written by AI ${questions.generated_at}. Check them before the interview.` : "";
  return { sheet, editing, draft, setDraft, busy, error, running, written, failed, status, generate, startEdit, save,
    cancel: () => setEditing(false), confirmDialog };
}

/** Edit / Write again (or Save / Cancel while editing) for every gap's questions. */
function GapControls({ g }: { g: GapQuestions }) {
  const { sheet, editing, busy, running, written } = g;
  if (!sheet.can_edit || sheet.gaps.length === 0) return null;
  if (editing) return <div className="flex gap-1.5">
    <button type="button" disabled={!!busy} onClick={g.cancel} className={buttonClass({ variant: "ghost", size: "sm" })}>Cancel</button>
    <button type="button" disabled={!!busy} onClick={() => void g.save()} className={buttonClass({ size: "sm" })}>{busy === "save" ? <Spinner /> : <Check data-button-icon aria-hidden />}Save questions</button>
  </div>;
  return <div className="flex flex-wrap gap-1.5">
    {written && <button type="button" disabled={!!busy || running} onClick={g.startEdit} className={buttonClass({ variant: "ghost", size: "sm" })}><PenLine data-button-icon aria-hidden />Edit</button>}
    {sheet.questions.available && <button type="button" disabled={!!busy || running} onClick={() => void g.generate()} className={buttonClass({ variant: written ? "secondary" : "primary", size: "sm" })}>
      {busy === "generate" || running ? <Spinner /> : written ? <RotateCcw data-button-icon aria-hidden /> : <PenLine data-button-icon aria-hidden />}{running ? "Writing…" : written ? "Write again" : "Write questions"}</button>}
    {!written && !sheet.questions.available && <button type="button" disabled={!!busy} onClick={g.startEdit} className={buttonClass({ variant: "secondary", size: "sm" })}><Plus data-button-icon aria-hidden />Add questions</button>}
  </div>;
}

/** Print only: every gap with its questions, read-only. */
function GapsPrint({ sheet }: { sheet: PrepSheet }) {
  return <section aria-labelledby="prep-gaps">
    <h2 id="prep-gaps" className={heading}>Gaps to probe <span className={cn("text-xs font-medium", muted)}>The weakest areas on the resume, weakest first</span></h2>
    {sheet.gaps.length === 0
      ? <p className={cn("mt-3 text-sm", muted)}>No weak areas: every criterion the resume covers was rated 2.5 of 4 or higher.</p>
      : <ul className="mt-3 space-y-3">{sheet.gaps.map(gap => <GapCard key={gap.criterion_id} gap={gap} editing={false} draft={[]} onDraft={() => {}} />)}</ul>}
  </section>;
}

function RoleQuestions({ sheet }: { sheet: PrepSheet }) {
  const levels = [...new Set(sheet.role_questions.map(q => q.level).filter(Boolean))];
  const [level, setLevel] = useState(() => levels.includes(sheet.role.level) ? sheet.role.level : levels[0] ?? "");
  const shown = sheet.role_questions.filter(q => !level || !q.level || q.level === level);
  if (sheet.role_questions.length === 0) return null;
  return <section aria-labelledby="prep-role">
    <div className="flex flex-wrap items-center gap-2">
      <h2 id="prep-role" className={cn(heading, "mr-auto")}>Questions for this role <span className={cn("text-xs font-medium", muted)}>Saved on the vacancy</span></h2>
      {levels.length > 1 && <div role="tablist" aria-label="Level" className="inline-flex rounded-full bg-[#f1eef6] p-[3px] dark:bg-white/5 print:hidden">
        {levels.map(value => <button key={value} type="button" role="tab" aria-selected={value === level} onClick={() => setLevel(value)}
          className={cn("rounded-full px-3 py-1 text-[12.5px] font-semibold", value === level ? "bg-white text-slate-900 shadow-sm dark:bg-[#3a3546] dark:text-white" : muted)}>{levelLabel(value)}</button>)}
      </div>}
    </div>
    <ol className="mt-2">
      {shown.map((q, index) => <li key={index} className="prep-question break-inside-avoid border-t border-slate-200/80 py-3 first:border-t-0 dark:border-white/10">
        <details className="group" open>
          <summary className="grid cursor-pointer list-none grid-cols-[1.75rem_1fr_auto] gap-1.5 text-[14px] leading-6 text-slate-800 dark:text-slate-800 [&::-webkit-details-marker]:hidden">
            <span className={cn("font-semibold tabular-nums", muted)}>{index + 1}.</span>{q.question}
            {q.topic && <span className={cn("hidden text-xs sm:inline", muted)}>{q.topic}</span>}
          </summary>
          {q.look_for.length > 0 && <ul className={cn("mt-1.5 ml-8 list-disc space-y-0.5 pl-4 text-[12.5px]", muted)}>{q.look_for.map((item, i) => <li key={i}>{item}</li>)}</ul>}
          {q.solution && <pre className="mt-2 ml-8 overflow-x-auto rounded-xl bg-[#1d1b22] px-3 py-2 font-mono text-[12px] leading-5 text-[#e9e4f5] dark:bg-[#141218] dark:ring-1 dark:ring-white/10">{q.solution}</pre>}
          {q.answer && <p className="mt-2 ml-8 text-[12.5px] leading-5 text-slate-700 dark:text-slate-700"><span className="font-semibold">{q.solution ? "Why it works. " : "Model answer. "}</span>{q.answer}</p>}
          {q.answer_levels?.length === 4 && <ol className="mt-2 ml-8 grid gap-1 text-[12px] leading-5 sm:grid-cols-2">{q.answer_levels.map((text, i) =>
            <li key={i} className={muted}><span className="font-semibold text-[#4c2fb8] dark:text-[#d6ceff]">{i + 1} · {ANSWER_LEVELS[i]}</span> {text}</li>)}</ol>}
          {(q.follow_ups?.length ?? 0) > 0 && <p className={cn("mt-2 ml-8 text-[12.5px] leading-5", muted)}><span className="font-semibold">Follow up: </span>{(q.follow_ups ?? []).join(" ")}</p>}
        </details>
      </li>)}
    </ol>
  </section>;
}

function Side({ sheet }: { sheet: PrepSheet }) {
  return <aside className="prep-side space-y-7 border-t border-slate-200/80 bg-[#faf8fd] p-5 lg:border-t-0 lg:border-l dark:border-white/10 dark:bg-[#19171e] print:bg-white">
    <section aria-labelledby="prep-strengths">
      <h2 id="prep-strengths" className={heading}>Strengths</h2>
      {sheet.strengths.length === 0
        ? <p className={cn("mt-2 text-[13px]", muted)}>No criterion was rated 3 of 4 or higher.</p>
        : <ul className="mt-1">{sheet.strengths.map(s => <li key={s.criterion_id} className="grid grid-cols-[auto_1fr] gap-2.5 border-t border-slate-200/80 py-2.5 first:border-t-0 dark:border-white/10">
          <span className="mt-0.5 grid size-[22px] place-items-center rounded-full bg-[#e6f6ee] text-[#1f7a50] dark:bg-[#1f7a50]/25 dark:text-[#8fdcb4]"><Check aria-hidden className="size-3.5" /></span>
          <div className="min-w-0">
            <p className="text-[13.5px] font-semibold text-slate-900 dark:text-white">{s.name} <span className={cn("text-xs font-normal tabular-nums", muted)}>{s.rating} / 4</span></p>
            {s.quote && <blockquote className="mt-1 border-l-2 border-[#b9a6f5] py-0.5 pl-2.5 text-[12.5px] leading-5 text-slate-600 dark:text-slate-600">&ldquo;{s.quote}&rdquo;</blockquote>}
          </div>
        </li>)}</ul>}
    </section>
    {sheet.disc && <section aria-labelledby="prep-disc">
      <h2 id="prep-disc" className={heading}>Working style {sheet.disc.alignment && <Badge tone="brand">{ALIGNMENT[sheet.disc.alignment] ?? sheet.disc.alignment}</Badge>}</h2>
      <p className={cn("mt-1 text-xs", muted)}>From the DISC questionnaire. Advisory only; never a reason to reject.</p>
      {sheet.disc.considerations.length > 0 && <ul className="mt-2.5 list-disc space-y-1 pl-4 text-[13px] leading-5 text-slate-700 dark:text-slate-700">{sheet.disc.considerations.map((c, i) => <li key={i}>{c.replace(/\*\*/g, "")}</li>)}</ul>}
      {sheet.disc.questions.length > 0 && <>
        <p className="mt-3.5 text-[13px] font-semibold text-slate-900 dark:text-white">Questions to explore it</p>
        <ul className="mt-1.5 space-y-1.5 text-[13px] leading-5 text-slate-700 dark:text-slate-700">{sheet.disc.questions.map((q, i) => <li key={i} className="flex gap-2"><CircleHelp aria-hidden className="mt-0.5 size-3.5 shrink-0 text-[#7b5cf0]" />{q.replace(/\*\*/g, "")}</li>)}</ul>
      </>}
    </section>}
  </aside>;
}

export function InterviewPrep({ interviewId }: { interviewId: number }) {
  const [sheet, setSheet] = useState<PrepSheet | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => prepApi.get(interviewId).then(next => { setSheet(next); setError(""); },
    e => setError(e instanceof Error ? e.message : "The prep sheet could not be loaded.")), [interviewId]);
  useEffect(() => { void load(); }, [load]);
  const running = sheet?.questions.job?.status === "queued" || sheet?.questions.job?.status === "running";
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void load(), 2500);
    return () => window.clearInterval(timer);
  }, [running, load]);

  if (!sheet) return error ? <Alert className="mt-8" action={<button type="button" onClick={() => void load()} className={buttonClass({ variant: "secondary", size: "sm" })}>Try again</button>}>{error}</Alert>
    : <div className="mt-10 flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading the prep sheet…</div>;

  return <>
    {error && <Alert className="mt-6 print:hidden">{error}</Alert>}
    <PrepSheetView sheet={sheet} interviewId={interviewId} onSheet={setSheet} />
  </>;
}

// ---------- on screen: a rail of topics, one topic at a time ----------

type RoleQuestion = PrepSheet["role_questions"][number];
type Topic = { key: string; label: string; meta: string };

const ink = "text-[#17122b] dark:text-slate-900";
const body = "text-[#2b2540] dark:text-slate-700";
const listen = "flex items-start gap-2 text-[14px] leading-6 text-[#0f7a55] dark:text-[#7fd9ad]";
const isMeet = (link: string) => /^https:\/\/meet\.google\.com\//i.test(link);
const roleTopic = (q: RoleQuestion) => q.topic || "Other questions";

function Num({ n, gap = false }: { n: number; gap?: boolean }) {
  return <span aria-hidden className={cn("mt-0.5 grid size-[26px] shrink-0 place-items-center rounded-full text-[12.5px] font-bold text-white",
    gap ? "bg-[#c2352b] dark:bg-[#d9473b]" : "bg-[#5b3bd0] dark:bg-[#7b5cf0]")}>{n}</span>;
}

function Listen({ text }: { text: string }) {
  return <p className={listen}><Ear aria-hidden className="mt-1 size-4 shrink-0" /><span><span className="sr-only">Listen for: </span>{text}</span></p>;
}

function Evidence({ quote }: { quote: string }) {
  return <blockquote className="mt-4 max-w-[56rem] border-l-[3px] border-[#d9cffb] py-0.5 pl-3.5 text-[14px] leading-6 text-slate-500 dark:border-[#a594ff]/40">&ldquo;{quote}&rdquo;</blockquote>;
}

function TopicTitle({ tag, title, actions }: { tag: ReactNode; title: string; actions?: ReactNode }) {
  return <div className="flex flex-wrap items-start gap-3">
    <div className="mr-auto min-w-0">
      <div className="flex flex-wrap items-center gap-2">{tag}</div>
      <h2 className={cn("mt-2 text-2xl font-semibold tracking-tight", ink)}>{title}</h2>
    </div>
    {actions}
  </div>;
}

function GapView({ gap, index, g }: { gap: PrepGap; index: number; g: GapQuestions }) {
  const draft = g.draft[gap.criterion_id] ?? [];
  return <article aria-labelledby={`gap-${gap.criterion_id}`}>
    {g.confirmDialog}
    <TopicTitle title={gap.name} actions={<GapControls g={g} />} tag={<>
      <Badge tone="danger">{index === 0 ? "Weakest area" : "Gap to probe"} · {gap.rating} / 4</Badge>
      {gap.significance === "significant" && <Badge tone="danger">Significant gap</Badge>}
    </>} />
    {gap.why && <p className={cn("mt-2 max-w-[56rem] text-[15.5px] leading-7", body)}><EmphasizedText text={gap.why} /></p>}
    {gap.quotes[0] && <Evidence quote={gap.quotes[0]} />}
    {g.status && <p className={cn("mt-4 text-[13px]", muted)} role="status">{g.status}</p>}
    {g.sheet.questions.outdated && !g.running && <Alert tone="warning" className="mt-3">The resume was screened again after these questions were written. Write them again to match the new screening.</Alert>}
    {g.failed && <Alert className="mt-3">{(g.sheet.questions.job?.failure_reason || "The questions could not be written").replace(/\.?\s*$/, ".")} Try again.</Alert>}
    {g.error && <Alert className="mt-3">{g.error}</Alert>}
    {g.editing
      ? <div className="mt-4 max-w-[60rem]"><QuestionEditor questions={draft} onChange={next => g.setDraft(current => ({ ...current, [gap.criterion_id]: next }))} /></div>
      : gap.questions.length > 0
        ? <ol className="mt-4 max-w-[60rem]">{gap.questions.map((q, i) => <li key={i} className="grid grid-cols-[26px_1fr] gap-x-3.5 gap-y-1.5 border-t border-[#e7e1f3] py-4 dark:border-white/10">
            <Num n={i + 1} gap />
            <p className={cn("text-[16px] leading-7", ink)}>{q.question}{q.source === "staff" && <span className={cn("ml-2 text-xs", muted)}>Added by staff</span>}</p>
            {q.look_for && <span className="col-start-2"><Listen text={q.look_for} /></span>}
          </li>)}</ol>
        : !g.running && <p className={cn("mt-5 max-w-[52rem] rounded-2xl bg-[#f6f3fc] p-4 text-[14px] leading-6 dark:bg-white/[0.04]", body)}>
            {g.sheet.questions.available ? "Press Write questions and the AI suggests 2–3 follow-up questions for this gap, with what a good answer shows. You can edit them afterwards." : "No questions for this gap yet. Add your own with Add questions."}</p>}
  </article>;
}

function RoleView({ topic, questions, level, levels, onLevel, offset }: {
  topic: string; questions: RoleQuestion[]; level: string; levels: string[]; onLevel: (l: string) => void; offset: number;
}) {
  return <article>
    <TopicTitle title={topic} tag={<Badge tone="brand">Question{questions.length === 1 ? "" : "s"} for this role{level ? ` · ${levelLabel(level)}` : ""}</Badge>}
      actions={levels.length > 1 && <div role="tablist" aria-label="Level" className="inline-flex rounded-full bg-[#f1eef6] p-[3px] dark:bg-white/5">
        {levels.map(value => <button key={value} type="button" role="tab" aria-selected={value === level} onClick={() => onLevel(value)}
          className={cn("rounded-full px-3 py-1 text-[13px] font-semibold", value === level ? "bg-white text-[#17122b] shadow-sm dark:bg-[#3a3546] dark:text-white" : muted)}>{levelLabel(value)}</button>)}
      </div>} />
    <ol className="mt-4 max-w-[60rem]">{questions.map((q, i) => {
      const more = !!(q.answer || q.solution || q.answer_levels?.length === 4 || q.follow_ups?.length);
      return <li key={i} className="grid grid-cols-[26px_1fr] gap-x-3.5 gap-y-1.5 border-t border-[#e7e1f3] py-4 dark:border-white/10">
        <Num n={offset + i + 1} />
        <p className={cn("text-[16px] leading-7 whitespace-pre-line", ink)}>{q.question}</p>
        {q.look_for.length > 0 && <span className="col-start-2"><Listen text={q.look_for.join(" · ")} /></span>}
        {more && <details className="group col-start-2 mt-1">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-full text-[13.5px] font-semibold text-[#4527b0] outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5] dark:text-[#c9bcff] [&::-webkit-details-marker]:hidden">
            {q.solution ? "Model solution and answer levels" : "Model answer and answer levels"}<ChevronDown aria-hidden className="size-4 transition group-open:rotate-180" /></summary>
          <div className="mt-2.5 space-y-2.5 rounded-2xl bg-[#f8f6fd] p-4 dark:bg-white/[0.04]">
            {q.solution && <pre className="overflow-x-auto rounded-xl bg-[#1d1b22] px-3.5 py-2.5 font-mono text-[12.5px] leading-5 text-[#e9e4f5] [color-scheme:dark] dark:bg-[#141218] dark:ring-1 dark:ring-white/10">{q.solution}</pre>}
            {q.answer && <p className={cn("text-[14px] leading-6", body)}><span className="font-semibold">{q.solution ? "Why it works. " : "Model answer. "}</span>{q.answer}</p>}
            {q.answer_levels?.length === 4 && <ol className="grid gap-1.5 text-[13.5px] leading-5 sm:grid-cols-2">{q.answer_levels.map((text, n) =>
              <li key={n} className={body}><span className="font-semibold text-[#4527b0] dark:text-[#d6ceff]">{n + 1} · {ANSWER_LEVELS[n]}</span> {text}</li>)}</ol>}
            {(q.follow_ups?.length ?? 0) > 0 && <p className={cn("text-[13.5px] leading-6", body)}><span className="font-semibold">Follow up: </span>{(q.follow_ups ?? []).join(" ")}</p>}
          </div>
        </details>}
      </li>;
    })}</ol>
  </article>;
}

function StrengthView({ strength }: { strength: PrepSheet["strengths"][number] }) {
  return <article>
    <TopicTitle title={strength.name} tag={<Badge tone="success">Strength · {strength.rating} / 4</Badge>} />
    <p className={cn("mt-2 max-w-[56rem] text-[15.5px] leading-7", body)}>The resume shows this well. Ask for one concrete example to confirm it was their own work.</p>
    {strength.quote && <Evidence quote={strength.quote} />}
  </article>;
}

function ConfirmView({ items }: { items: PrepConfirm[] }) {
  return <article>
    <TopicTitle title="Requirements to confirm" tag={<Badge tone="warning">From the requirement checks</Badge>} />
    <p className={cn("mt-2 max-w-[56rem] text-[15.5px] leading-7", body)}>The resume or answers left these unclear. Ask each one.</p>
    <ol className="mt-4 max-w-[60rem]">{items.map((item, i) => <li key={i} className="grid grid-cols-[26px_1fr] gap-x-3.5 gap-y-1.5 border-t border-[#e7e1f3] py-4 dark:border-white/10">
      <span aria-hidden className="mt-0.5 grid size-[26px] place-items-center rounded-full bg-[#fff1d6] text-[12.5px] font-bold text-[#8a5a00] dark:bg-label-warning dark:text-[#f0cf8a]">{i + 1}</span>
      <div className="min-w-0">
        <div className="flex flex-wrap items-center gap-2"><p className={cn("text-[15px] font-semibold", ink)}>{item.title}</p><Badge tone={CONFIRM_TONE[item.state] ?? "warning"}>{CONFIRM_TAG[item.state] ?? "Check"}</Badge></div>
        {(item.required || item.found) && <p className={cn("mt-1 text-[13.5px] leading-6", muted)}>{item.required && <>Needs: {item.required}</>}{item.required && item.found && " · "}{item.found && <>Found: {item.found}</>}</p>}
        <p className={cn("mt-1.5 text-[16px] leading-7", ink)}>{item.question}</p>
        {item.note && <p className={cn("mt-1 text-[13px]", muted)}>{item.note}</p>}
      </div>
    </li>)}</ol>
  </article>;
}

function DiscView({ disc }: { disc: NonNullable<PrepSheet["disc"]> }) {
  return <article>
    <TopicTitle title="Working style" tag={<Badge tone="brand">{disc.alignment ? ALIGNMENT[disc.alignment] ?? disc.alignment : "DISC questionnaire"}</Badge>} />
    <p className={cn("mt-2 text-[14px]", muted)}>From the DISC questionnaire. Advisory only; never a reason to reject.</p>
    {disc.considerations.length > 0 && <ul className={cn("mt-3 max-w-[56rem] list-disc space-y-1.5 pl-5 text-[15px] leading-7", body)}>{disc.considerations.map((c, i) => <li key={i}>{c.replace(/\*\*/g, "")}</li>)}</ul>}
    {disc.questions.length > 0 && <ol className="mt-4 max-w-[60rem]">{disc.questions.map((q, i) => <li key={i} className="grid grid-cols-[26px_1fr] gap-x-3.5 border-t border-[#e7e1f3] py-4 dark:border-white/10">
      <Num n={i + 1} /><p className={cn("text-[16px] leading-7", ink)}>{q.replace(/\*\*/g, "")}</p></li>)}</ol>}
  </article>;
}

function RailGroup({ title, children }: { title: string; children: ReactNode }) {
  return <div className="contents lg:block">
    <p className={cn("hidden px-2.5 pt-4 pb-1.5 text-[12.5px] font-semibold lg:block", muted)}>{title}</p>
    {children}
  </div>;
}

function RailItem({ topic, on, onPick }: { topic: Topic; on: boolean; onPick: (key: string) => void }) {
  return <button type="button" aria-current={on ? "true" : undefined} onClick={() => onPick(topic.key)}
    className={cn("flex shrink-0 items-center justify-between gap-3 rounded-2xl px-3 py-2.5 text-left text-[14.5px] outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5] lg:w-full",
      ink, on ? "bg-white font-semibold shadow-[inset_0_0_0_1.5px_#5b3bd0] dark:bg-[#26232e] dark:shadow-[inset_0_0_0_1.5px_#a594ff]" : "font-medium hover:bg-white/70 dark:hover:bg-white/[0.05]")}>
    <span className="min-w-0 truncate lg:whitespace-normal">{topic.label}</span>
    {topic.meta && <span className={cn("shrink-0 text-[12.5px] font-medium tabular-nums", muted)}>{topic.meta}</span>}
  </button>;
}

function TopBar({ sheet }: { sheet: PrepSheet }) {
  const { interview, glance } = sheet;
  const reviewHref = `/staff/resumes?vacancy_id=${interview.vacancy_id}&application_id=${interview.application_id}`;
  const pill = "inline-flex min-w-0 max-w-full items-center gap-1.5 rounded-full bg-white px-3 py-1.5 text-[13px] font-medium ring-1 ring-inset ring-[#e7e1f3] dark:bg-label-neutral dark:ring-white/10 [&>svg]:size-3.5 [&>svg]:shrink-0";
  const category = glance.category ? recommendationTones[glance.category]?.label : null;
  const stats = [glance.score != null ? `${Math.round(glance.score)}/100${category ? ` · ${category}` : ""}` : null,
    sheet.role.level ? levelLabel(sheet.role.level) : null, glance.relevant_years != null ? `${years(glance.relevant_years)} yrs` : null].filter(Boolean).join(" · ");
  const link = interview.meeting_link;
  // Facts on the left, actions on the right, level with the first row of facts (chips and buttons are both 2rem tall);
  // when they do not fit on one line the actions get their own row, right-aligned.
  return <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3.5">
    <div className="flex min-w-0 flex-1 basis-[26rem] flex-wrap items-center gap-2">
    {interview.mode === "online"
      ? link ? <a href={link} target="_blank" rel="noreferrer" className={cn(pill, ink, "hover:ring-[#5b3bd0]")}>{isMeet(link) ? <><GoogleMeetMark />Join Meet</> : <><Video aria-hidden />Join meeting</>}</a>
        : <span className={cn(pill, muted)}><Video aria-hidden />Meeting link to be added</span>
      : <span className={cn(pill, ink)}><MapPin aria-hidden /><span className="truncate">{interview.location}</span></span>}
    {interview.documents.length > 0 && (interview.documents_received_at
      ? <span className={cn(pill, ink)}><FileText aria-hidden />Documents received</span>
      : <span className={cn(pill, "bg-[#fff4e0] text-[#8a5a00] ring-[#f6dcaa] dark:bg-[#e2b765]/15 dark:text-[#f0cf8a] dark:ring-[#e2b765]/30")}><FileText aria-hidden />Documents not received</span>)}
    {stats && <span className={cn(pill, ink, "tabular-nums")}>{stats}</span>}
    {glance.iq?.iq != null && <span className={cn(pill, ink, "tabular-nums")}>IQ {glance.iq.iq}</span>}
    {glance.disc && <span className={cn(pill, ink)}>DISC · {ALIGNMENT[glance.disc]?.replace(" alignment", "") ?? glance.disc}</span>}
    </div>
    <div className="ml-auto flex shrink-0 items-center gap-1.5">
      {interview.status === "scheduled" && <Link href={`/staff/interviews/${interview.id}/feedback`} className={buttonClass({ variant: "lavender", size: "sm" })}><FormMark />Feedback</Link>}
      <button type="button" onClick={() => window.print()} className={buttonClass({ variant: "ghost", size: "sm" })}><Printer data-button-icon aria-hidden />Print</button>
      <Link href={reviewHref} className={buttonClass({ variant: "ghost", size: "sm" })}><ExternalLink data-button-icon aria-hidden />Full review</Link>
    </div>
  </div>;
}

/** Print: the whole sheet on paper, every topic in order. */
function PrintSheet({ sheet }: { sheet: PrepSheet }) {
  const { interview } = sheet;
  const stub = stubParts(interview.starts_local);
  return <article className="prep-sheet hidden print:block">
    <header className="prep-header grid gap-5 border-b border-slate-200/80">
      <div className="prep-date flex flex-col items-center">
        <p className="text-[11px] font-bold tracking-wide">{stub.month} {stub.year}</p>
        <p className="text-[2.4rem] leading-none font-bold tabular-nums">{stub.day}</p>
        <p className="text-[12.5px] font-semibold tabular-nums">{stub.time}</p>
      </div>
      <div className="min-w-0">
        <h1 className="text-2xl font-semibold tracking-tight">{sheet.candidate.name}</h1>
        <p className={cn("mt-0.5 text-[14px]", muted)}>{interview.round_name} · {sheet.role.title} · {formatInterviewDuration(interviewSeconds(interview))}{interview.status === "cancelled" ? " · Cancelled" : ""}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {interview.mode === "online"
            ? <span className={fact}><Video aria-hidden /><span className="truncate">{interview.meeting_link?.replace(/^https:\/\//, "") || "Meeting link to be added"}</span></span>
            : <span className={fact}><MapPin aria-hidden /><span className="truncate">{interview.location}</span></span>}
          <span className={fact}><Users aria-hidden /><span className="truncate">{interview.interviewers.map(p => p.role ? `${p.name} (${p.role})` : p.name).join(", ")}</span></span>
          {interview.documents.length > 0 && <span className={fact}><FileText aria-hidden />{interview.documents_received_at ? "Documents received" : "Documents not received yet"}</span>}
        </div>
      </div>
    </header>
    <Glance sheet={sheet} />
    <div className="prep-content space-y-9">
      {sheet.confirm.length > 0 && <ConfirmList items={sheet.confirm} />}
      <GapsPrint sheet={sheet} />
      <RoleQuestions sheet={sheet} />
    </div>
    <Side sheet={sheet} />
  </article>;
}

/** The sheet itself, given its data. On screen: a rail of topics (gaps, requirements, role questions, strengths, working
 * style) and one topic at a time; on paper, everything. Written or edited gap questions come back through onSheet. */
export function PrepSheetView({ sheet, interviewId, onSheet }: { sheet: PrepSheet; interviewId: number; onSheet: (s: PrepSheet) => void }) {
  const { interview } = sheet;
  const stub = stubParts(interview.starts_local);
  const cancelled = interview.status === "cancelled";
  const duration = interviewSeconds(interview);
  const now = useNow(duration < 60 ? 1000 : undefined);
  const running = liveAt(interview.starts_at, duration, now, cancelled);
  const g = useGapQuestions(sheet, interviewId, onSheet);

  const levels = [...new Set(sheet.role_questions.map(q => q.level).filter(Boolean))];
  const [level, setLevel] = useState(() => levels.includes(sheet.role.level) ? sheet.role.level : levels[0] ?? "");
  const roleShown = sheet.role_questions.filter(q => !level || !q.level || q.level === level);
  const roleTopics = [...new Set(roleShown.map(roleTopic))];

  const groups: { title: string; topics: Topic[] }[] = [
    { title: "Probe first", topics: sheet.gaps.map(gap => ({ key: `gap:${gap.criterion_id}`, label: gap.name, meta: `${gap.rating} / 4` })) },
    { title: "Confirm", topics: sheet.confirm.length ? [{ key: "confirm", label: "Requirements", meta: `${sheet.confirm.length}` }] : [] },
    { title: `Role questions${level && levels.length ? ` · ${levelLabel(level)}` : ""}`, topics: roleTopics.map(topic => {
      const n = roleShown.filter(q => roleTopic(q) === topic).length;
      return { key: `role:${topic}`, label: topic, meta: `${n} q` };
    }) },
    { title: "Strengths to confirm", topics: sheet.strengths.map(s => ({ key: `strength:${s.criterion_id}`, label: s.name, meta: `${s.rating}` })) },
    { title: "Working style", topics: sheet.disc ? [{ key: "disc", label: "DISC", meta: sheet.disc.alignment ? ALIGNMENT[sheet.disc.alignment]?.replace(" alignment", "") ?? "" : "" }] : [] },
  ].filter(group => group.topics.length > 0);
  const keys = groups.flatMap(group => group.topics.map(t => t.key));
  const [picked, setPicked] = useState<string | null>(null);
  // A topic can disappear (another level picked, questions rewritten): fall back to the first one.
  const active = picked && keys.includes(picked) ? picked : keys[0] ?? null;

  let view: ReactNode = <p className={cn("text-[15px]", muted)}>Nothing to prepare yet: this sheet fills in once the resume is screened.</p>;
  if (active?.startsWith("gap:")) {
    const index = sheet.gaps.findIndex(gap => `gap:${gap.criterion_id}` === active);
    view = <GapView key={active} gap={sheet.gaps[index]} index={index} g={g} />;
  } else if (active?.startsWith("role:")) {
    const topic = active.slice(5);
    const offset = roleShown.findIndex(q => roleTopic(q) === topic);
    view = <RoleView key={active} topic={topic} questions={roleShown.filter(q => roleTopic(q) === topic)} level={level} levels={levels} onLevel={setLevel} offset={Math.max(0, offset)} />;
  } else if (active?.startsWith("strength:")) {
    const strength = sheet.strengths.find(s => `strength:${s.criterion_id}` === active);
    if (strength) view = <StrengthView strength={strength} />;
  } else if (active === "confirm") view = <ConfirmView items={sheet.confirm} />;
  else if (active === "disc" && sheet.disc) view = <DiscView disc={sheet.disc} />;

  return <div className="mt-6">
    <PrintSheet sheet={sheet} />
    <div className={cn(box, "overflow-hidden lg:grid lg:min-h-[44rem] lg:grid-cols-[20rem_minmax(0,1fr)] print:hidden")}>
      <aside className="border-b border-[#e7e1f3] bg-[#f6f3fc] p-4 lg:border-r lg:border-b-0 dark:border-white/10 dark:bg-[#19171e]">
        <div className="flex items-center gap-3 px-1.5 pb-4 lg:border-b lg:border-[#e7e1f3] lg:dark:border-white/10">
          <div className={cn("grid h-[4.1rem] w-[3.6rem] shrink-0 place-items-center rounded-2xl text-center text-white",
            cancelled ? "bg-linear-160 from-[#8f8697] to-[#6b6373] dark:from-[#4a4553] dark:to-[#302c37]" : "bg-linear-160 from-[#7b5cf0] to-[#4c2fb8]")}>
            <div><p className="text-[10px] font-bold tracking-wide opacity-85">{stub.month}</p><p className="text-[1.45rem] leading-none font-bold tabular-nums">{stub.day}</p>
              <p className="mt-0.5 text-[10px] font-semibold tabular-nums opacity-90">{stub.time.replace(/^0/, "")}</p></div>
          </div>
          <div className="min-w-0">
            <h1 className={cn("truncate text-lg font-semibold tracking-tight", ink)}>{sheet.candidate.name}</h1>
            <p title={sheet.role.title} className={cn("truncate text-[13px]", muted)}>{sheet.role.title}</p>
            <p className={cn("truncate text-[13px]", muted)}>{interview.round_name} · {formatInterviewDuration(interviewSeconds(interview))}{cancelled ? " · Cancelled" : ""}</p>
            {running && <LiveBadge live={running} className="mt-1.5" />}
          </div>
        </div>
        <nav aria-label="Prep sheet topics" className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1 lg:mx-0 lg:block lg:overflow-visible lg:px-0 lg:pb-0">
          {groups.map(group => <RailGroup key={group.title} title={group.title}>
            {group.topics.map(topic => <RailItem key={topic.key} topic={topic} on={topic.key === active} onPick={setPicked} />)}
          </RailGroup>)}
        </nav>
        {sheet.gaps.length === 0 && <p className={cn("mt-4 hidden px-2.5 text-[13px] leading-5 lg:block", muted)}>No weak areas: every criterion the resume covers was rated 2.5 of 4 or higher.</p>}
      </aside>
      <section aria-label="Topic" className="min-w-0 p-5 sm:p-7">
        <TopBar sheet={sheet} />
        <div className="mt-8">{view}</div>
      </section>
    </div>
  </div>;
}
