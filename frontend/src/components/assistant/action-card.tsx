"use client";

import { AnimatePresence, motion } from "motion/react";
import { ArrowUpRight, Banknote, Check, ClipboardCheck, Clock3, MessagesSquare, PenLine, RefreshCw, UserSearch, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { adminRequest as request } from "@/lib/admin-api";
import { Spinner } from "@/components/ui/feedback";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { autoTextareaClass, buttonClass, cn, inputClass } from "@/components/ui/styles";
import type { ActionProgress, ActionTool, AssistantAction, SalaryOutcome } from "./contracts";

const ICONS: Record<ActionTool, ReactNode> = {
  record_decision: <ClipboardCheck />,
  reassess_matching: <RefreshCw />,
  draft_interview_questions: <MessagesSquare />,
  revise_vacancy_draft: <PenLine />,
  start_salary_research: <Banknote />,
  find_potential_candidates: <UserSearch />,
};
const OUTCOMES = [
  { value: "shortlist", label: "Shortlist", done: "Shortlisted" },
  { value: "hold", label: "Hold", done: "Put on hold" },
  { value: "reject", label: "Reject", done: "Rejected" },
] as const;
const CONFIRM: Record<ActionTool, string> = {
  record_decision: "Record decision",
  reassess_matching: "Start reassessment",
  draft_interview_questions: "Generate questions",
  revise_vacancy_draft: "Create revision",
  start_salary_research: "Start research",
  find_potential_candidates: "Start search",
};
const DONE: Record<ActionTool, string> = {
  record_decision: "Decision recorded",
  reassess_matching: "Reassessment started",
  draft_interview_questions: "Question generation started",
  revise_vacancy_draft: "Revision started",
  start_salary_research: "Salary research started",
  find_potential_candidates: "Search started",
};
const OPEN: Record<ActionTool, string> = {
  record_decision: "Open review",
  reassess_matching: "Open review",
  draft_interview_questions: "Open interview tab",
  revise_vacancy_draft: "Open vacancy studio",
  start_salary_research: "Open vacancy studio",
  find_potential_candidates: "Open potential candidates",
};
type Edits = Record<string, string | number | null>;

function Field({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return <label className="block">
    <span className="flex items-baseline justify-between gap-2 text-[11px] font-semibold text-slate-600">{label}{hint && <span className="font-normal text-slate-400">{hint}</span>}</span>
    <span className="mt-1.5 block">{children}</span>
  </label>;
}

/** Editable fields per tool. Values start from the card's defaults; staff can change them before confirming. */
function Controls({ action, edits, set, disabled }: { action: AssistantAction; edits: Edits; set: (key: string, value: string | number | null) => void; disabled: boolean }) {
  const small = cn(inputClass, "h-10 text-sm");
  if (action.tool === "record_decision") return <div className="space-y-3">
    <div role="radiogroup" aria-label="Decision" className="grid grid-cols-3 gap-1 rounded-2xl bg-slate-100/80 p-1 ring-1 ring-inset ring-slate-200/70 dark:bg-white/[0.04] dark:ring-white/10">
      {OUTCOMES.map(option => {
        const selected = edits.outcome === option.value;
        return <button key={option.value} type="button" role="radio" aria-checked={selected} disabled={disabled} onClick={() => set("outcome", option.value)}
          className={cn("relative h-9 rounded-xl text-[13px] font-semibold transition-colors disabled:opacity-60",
            selected ? "text-white" : "text-slate-600 hover:text-slate-900 dark:text-white/70")}>
          {selected && <motion.span layoutId={`outcome-${action.id}`} transition={{ type: "spring", stiffness: 500, damping: 38 }}
            className="absolute inset-0 rounded-xl bg-[linear-gradient(135deg,#8b5cf6,#5b21b6)] shadow-[0_8px_18px_-10px_rgb(91_33_182/0.9),inset_0_1px_0_rgb(255_255_255/0.18)]" />}
          <span className="relative">{option.label}</span>
        </button>;
      })}
    </div>
    <Field label="Remark" hint="Optional">
      <textarea value={String(edits.remark ?? "")} maxLength={4000} disabled={disabled} onChange={e => set("remark", e.target.value)}
        placeholder="Why this decision, in a sentence" className={cn(autoTextareaClass, "min-h-11 py-2.5 text-sm")} />
    </Field>
  </div>;
  if (action.tool === "draft_interview_questions") return <div className="space-y-3">
    <Field label="Number of questions">
      <input type="number" min={1} max={15} value={Number(edits.question_count ?? 5)} disabled={disabled}
        onChange={e => set("question_count", Math.max(1, Math.min(15, Number(e.target.value) || 1)))} className={cn(small, "w-24")} />
    </Field>
    {action.options.revisable && <Field label="Revise focus" hint="Leave empty for a new set">
      <textarea value={String(edits.instruction ?? "")} maxLength={4000} disabled={disabled} onChange={e => set("instruction", e.target.value)}
        placeholder="e.g. More on API debugging" className={cn(autoTextareaClass, "min-h-11 py-2.5 text-sm")} />
    </Field>}
  </div>;
  if (action.tool === "revise_vacancy_draft") return <Field label="Requested change">
    <textarea value={String(edits.instruction ?? "")} maxLength={4000} disabled={disabled} onChange={e => set("instruction", e.target.value)}
      className={cn(autoTextareaClass, "min-h-11 py-2.5 text-sm")} />
  </Field>;
  if (action.tool === "start_salary_research") return <div className="grid grid-cols-2 gap-3">
    <Field label="Experience from (years)">
      <input type="number" min={0} max={60} value={edits.experience_min ?? ""} disabled={disabled} onChange={e => set("experience_min", e.target.value === "" ? "" : Number(e.target.value))} className={small} />
    </Field>
    <Field label="To (years)">
      <input type="number" min={0} max={60} value={edits.experience_max ?? ""} disabled={disabled} onChange={e => set("experience_max", e.target.value === "" ? "" : Number(e.target.value))} className={small} />
    </Field>
    <Field label="Currency">
      <input value={String(edits.currency ?? "MYR")} maxLength={3} disabled={disabled} onChange={e => set("currency", e.target.value.toUpperCase())} className={cn(small, "uppercase")} />
    </Field>
    <Field label="Per">
      <select value={String(edits.period ?? "month")} disabled={disabled} onChange={e => set("period", e.target.value)} className={small}>
        <option value="month">Month</option><option value="year">Year</option>
      </select>
    </Field>
  </div>;
  return null;
}

function invalid(action: AssistantAction, edits: Edits) {
  if (action.tool === "record_decision") return !edits.outcome;
  if (action.tool === "revise_vacancy_draft") return !String(edits.instruction ?? "").trim();
  if (action.tool === "start_salary_research") {
    if ([edits.experience_min, edits.experience_max].some(value => value == null || String(value).trim() === "")) return true;
    const low = Number(edits.experience_min), high = Number(edits.experience_max);
    return !Number.isInteger(low) || !Number.isInteger(high) || low < 0 || high > 60 || low > high || !/^[A-Z]{3}$/.test(String(edits.currency ?? ""));
  }
  return false;
}

const READY: Partial<Record<ActionTool, string>> = {
  reassess_matching: "Reassessment complete",
  draft_interview_questions: "Questions ready to review",
  revise_vacancy_draft: "Revision ready to review",
  start_salary_research: "Salary research complete",
  find_potential_candidates: "Search complete",
};
const RUNNING: Partial<Record<ActionTool, string>> = {
  reassess_matching: "Reassessing…",
  draft_interview_questions: "Generating questions…",
  revise_vacancy_draft: "Drafting the revision…",
  start_salary_research: "Searching public salary sources…",
  find_potential_candidates: "Searching and evaluating past applicants…",
};
const working = (action: AssistantAction) => !!action.progress && ["queued", "running"].includes(action.progress.status);

function outcomeSummary(action: AssistantAction) {
  const edits = action.result?.edits ?? {};
  if (action.tool === "record_decision") {
    const label = OUTCOMES.find(o => o.value === edits.outcome)?.done ?? DONE.record_decision;
    return edits.remark ? `${label} · ${String(edits.remark)}` : label;
  }
  const progress = action.progress;
  if (!progress) return DONE[action.tool];
  if (working(action)) return RUNNING[action.tool] ?? DONE[action.tool];
  if (progress.status === "succeeded") return READY[action.tool] ?? DONE[action.tool];
  return progress.failure_reason ?? "This run did not finish. Open the page to retry.";
}

const money = (value: number) => value.toLocaleString("en-MY", { maximumFractionDigits: 0 });

const panel = "mx-4 mt-3 rounded-2xl bg-brand-50/70 px-3.5 py-3 ring-1 ring-inset ring-brand-100 dark:bg-brand-500/10 dark:ring-brand-400/20";
const eyebrow = "text-[10.5px] font-medium text-brand-700 dark:text-[#ddd3ff]";
const REVIEW: Record<string, string> = { priority_review: "Priority review", standard_review: "Standard review", lower_match: "Lower match", requirement_check: "Requirement check", processing_issue: "Processing issue" };
const FIT: Record<string, string> = { strong_potential: "Strong potential", potential_fit: "Potential fit", limited_fit: "Limited fit" };
const score = (value: string | null | undefined) => value == null ? "—" : Number(value).toLocaleString("en-MY", { maximumFractionDigits: 1 });

/** Generated questions, numbered; the first five show, the rest expand. */
function QuestionsResult({ value }: { value: NonNullable<ActionProgress["questions"]> }) {
  const item = (q: { question: string; topic: string }, i: number) => <li key={i} className="flex gap-2.5 text-[12.5px] leading-5 text-slate-700 dark:text-white/80">
    <span aria-hidden className="mt-0.5 grid size-[1.1rem] shrink-0 place-items-center rounded-full bg-white text-[10px] font-semibold tabular-nums text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-white/10 dark:text-[#ddd3ff]">{i + 1}</span>
    <span className="min-w-0">{q.question}{q.topic && <span className="ml-1.5 whitespace-nowrap text-[10.5px] text-slate-400">· {q.topic}</span>}</span>
  </li>;
  return <div className={panel}>
    <p className={eyebrow}>{value.length} interview {value.length === 1 ? "question" : "questions"} · draft</p>
    <ol className="mt-2 space-y-2">{value.slice(0, 5).map(item)}</ol>
    {value.length > 5 && <details className="mt-2"><summary className="cursor-pointer text-[11.5px] font-medium text-brand-700 dark:text-[#ddd3ff]">Show {value.length - 5} more</summary>
      <ol start={6} className="mt-2 space-y-2">{value.slice(5).map((q, i) => item(q, i + 5))}</ol></details>}
    <p className="mt-2.5 text-[11.5px] text-slate-500">Review, edit and save them in the Interview tab.</p>
  </div>;
}

function VacancyResult({ value }: { value: NonNullable<ActionProgress["vacancy"]> }) {
  const list = (label: string, items: string[], total: number) => items.length > 0 && <div className="mt-2.5">
    <p className="text-[10.5px] font-medium text-slate-500">{label}</p>
    <ul className="mt-1 space-y-1">{items.map((text, i) => <li key={i} className="flex gap-2 text-[12px] leading-5 text-slate-700 dark:text-white/80"><span aria-hidden className="mt-[0.55rem] size-1 shrink-0 rounded-full bg-brand-400" />{text}</li>)}</ul>
    {total > items.length && <p className="mt-1 text-[11px] text-slate-400">+{total - items.length} more</p>}
  </div>;
  return <div className={panel}>
    <p className={eyebrow}>Revised draft · not applied</p>
    <p className="mt-0.5 text-[14px] font-semibold text-slate-900 dark:text-white">{value.title}</p>
    {value.about && <p className="mt-1 text-[12px] leading-5 text-slate-600 dark:text-white/70">{value.about}</p>}
    {list("Responsibilities", value.responsibilities, value.responsibility_count)}
    {list("Essential requirements", value.requirements, value.requirement_count)}
    <p className="mt-2.5 text-[11.5px] text-slate-500">Compare and apply it in the vacancy studio.</p>
  </div>;
}

function RecommendationResult({ value }: { value: NonNullable<ActionProgress["recommendation"]> }) {
  return <div className={panel}>
    <p className={eyebrow}>New AI recommendation · needs your review</p>
    <p className="mt-0.5 text-[15px] font-semibold text-slate-900 dark:text-white">{REVIEW[value.category ?? ""] ?? "Recommendation ready"}</p>
    {value.rationale && <p className="mt-1 text-[12px] leading-5 text-slate-600 dark:text-white/70"><EmphasizedText text={value.rationale} /></p>}
    <p className="mt-2 text-[11.5px] text-slate-500">{value.strengths} {value.strengths === 1 ? "strength" : "strengths"} · {value.gaps} {value.gaps === 1 ? "gap" : "gaps"} cited</p>
  </div>;
}

function MatchingResult({ value }: { value: NonNullable<ActionProgress["matching"]> }) {
  const complete = value.final_total != null;
  return <div className={panel}>
    <p className={eyebrow}>New screening score</p>
    <p className="mt-0.5 text-xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-white">{score(complete ? value.final_total : value.earned_points)}<span className="ml-1 text-xs font-medium text-slate-500">/ 100</span></p>
    <p className="mt-1 text-[11.5px] text-slate-500">{complete ? `All ${value.criteria} criteria assessed.` : `Partial: ${score(value.assessed_weight)}% of criteria weight assessed so far.`} Scores support review; they don&apos;t decide.</p>
  </div>;
}

function CandidatesResult({ value }: { value: NonNullable<ActionProgress["candidates"]> }) {
  if (value.evaluated === 0) return <div className="mx-4 mt-3 rounded-2xl bg-slate-50/80 px-3.5 py-3 text-[12.5px] leading-5 text-slate-600 ring-1 ring-inset ring-slate-200/60 dark:bg-white/[0.03] dark:text-white/70 dark:ring-white/10">
    No past applicants with comparable evidence were evaluated for this vacancy.</div>;
  return <div className={panel}>
    <p className={eyebrow}>{value.evaluated} of {value.total} past applicants evaluated</p>
    <div className="mt-1.5 flex flex-wrap gap-1.5">{Object.entries(value.counts).filter(([, n]) => n > 0).map(([key, n]) =>
      <span key={key} className="rounded-full bg-white px-2 py-0.5 text-[11px] font-medium text-slate-700 ring-1 ring-inset ring-slate-200/80 dark:bg-white/10 dark:text-white/80 dark:ring-white/10">{FIT[key] ?? key} <span className="tabular-nums text-slate-400">{n}</span></span>)}</div>
    <ol className="mt-2.5 space-y-1.5">{value.top.map(row => <li key={row.application_id} className="flex items-center justify-between gap-3 text-[12.5px]">
      <span className="min-w-0 truncate text-slate-700 dark:text-white/80">Application {row.application_id} <span className="text-[11px] text-slate-400">· {FIT[row.category ?? ""] ?? "Unrated"}</span></span>
      <span className="shrink-0 font-semibold tabular-nums text-slate-900 dark:text-white">{score(row.score)}<span className="text-[10.5px] font-normal text-slate-400">/100</span></span>
    </li>)}</ol>
    <p className="mt-2.5 text-[11.5px] text-slate-500">Provisional evidence comparison. Interest and availability are unconfirmed.</p>
  </div>;
}

/** The output of whatever the card started, once it is ready. */
function Outcome({ progress }: { progress: ActionProgress }) {
  if (progress.salary) return <SalaryResult value={progress.salary} />;
  if (progress.questions) return <QuestionsResult value={progress.questions} />;
  if (progress.vacancy) return <VacancyResult value={progress.vacancy} />;
  if (progress.recommendation) return <RecommendationResult value={progress.recommendation} />;
  if (progress.matching) return <MatchingResult value={progress.matching} />;
  if (progress.candidates) return <CandidatesResult value={progress.candidates} />;
  return null;
}

/** The researched range, shown in the card once the job finishes. */
function SalaryResult({ value }: { value: SalaryOutcome }) {
  if (value.status !== "proposal" || value.minimum == null || value.maximum == null) return <div className="mx-4 mt-3 rounded-2xl bg-amber-50/80 px-3.5 py-3 text-[12.5px] leading-5 text-amber-900 ring-1 ring-inset ring-amber-200/70 dark:bg-amber-500/10 dark:text-amber-200 dark:ring-amber-400/20">
    {value.issue
      ? `The AI's range was not accepted: it relied on a source that did not qualify, and only ${value.sources}${value.required ? ` of ${value.required}` : ""} required comparable sources did. ${value.market ? "Try a wider experience range or a broader title." : "The evidence is saved; review it in the vacancy studio or research again."}`
      : "Not enough comparable base-pay evidence was found to estimate a range. Try a wider experience range or check again later."}
  </div>;
  return <div className="mx-4 mt-3 rounded-2xl bg-brand-50/70 px-3.5 py-3 ring-1 ring-inset ring-brand-100 dark:bg-brand-500/10 dark:ring-brand-400/20">
    <p className="text-[10.5px] font-medium text-brand-700 dark:text-[#ddd3ff]">Estimated market range · base pay</p>
    <p className="mt-0.5 text-xl font-semibold tracking-tight tabular-nums text-slate-900 dark:text-white">{value.currency} {money(value.minimum)}–{money(value.maximum)}<span className="ml-1 text-xs font-medium text-slate-500">/ {value.period}</span></p>
    <p className="mt-1 text-[11.5px] text-slate-500">AI estimate from {value.sources} comparable public {value.sources === 1 ? "source" : "sources"}{value.as_of ? ` · ${value.as_of}` : ""}. {value.market ? "For reference only; not linked to a vacancy." : "Review and apply it in the vacancy studio."}</p>
    {value.summary && <p className="mt-2 text-[12px] leading-5 text-slate-600 dark:text-white/70"><EmphasizedText text={value.summary} /></p>}
    <SalarySources value={value} />
  </div>;
}

function SalarySources({ value }: { value: SalaryOutcome }) {
  const rows = (value.evidence ?? []).filter(row => /^https?:\/\//.test(row.url));
  if (!rows.length) return null;
  const band = (row: (typeof rows)[number]) => {
    const low = Number(row.minimum), high = Number(row.maximum);
    if (!row.minimum || !row.maximum || !Number.isFinite(low) || !Number.isFinite(high)) return null;
    return low === high ? `${value.currency} ${money(low)}` : `${value.currency} ${money(low)}–${money(high)}`;
  };
  return <div className="mt-3 border-t border-brand-100 pt-2.5 dark:border-white/10">
    <p className="text-[10.5px] font-medium text-slate-500 dark:text-white/55">Sources used</p>
    <ol className="mt-1.5 space-y-1.5">
      {rows.map((row, index) => <li key={row.url + index} className="flex min-w-0 items-baseline gap-2 text-[12px] leading-5">
        <span className="w-3.5 shrink-0 text-right tabular-nums text-slate-400 dark:text-white/40">{index + 1}</span>
        <span className="min-w-0 flex-1">
          <a href={row.url} target="_blank" rel="noopener noreferrer" title={row.title}
            className="group inline-flex max-w-full items-baseline gap-0.5 font-medium text-slate-800 underline decoration-brand-200 underline-offset-2 hover:text-brand-700 hover:decoration-brand-400 dark:text-white/90 dark:decoration-white/25 dark:hover:text-white">
            <span className="truncate">{row.title}</span>
            <ArrowUpRight aria-hidden className="size-3 shrink-0 self-center text-slate-400 group-hover:text-brand-600 dark:text-white/45" />
          </a>
          <span className="block truncate text-[11px] text-slate-500 dark:text-white/50">{row.site}{band(row) ? ` · ${band(row)} / ${value.period}` : ""}</span>
        </span>
      </li>)}
    </ol>
  </div>;
}

export function ActionCard({ action, onChange }: { action: AssistantAction; onChange: (action: AssistantAction) => void }) {
  const [edits, setEdits] = useState<Edits>(() => ({ ...action.defaults }));
  const [busy, setBusy] = useState<"confirm" | "dismiss" | null>(null);
  const [error, setError] = useState("");
  const inflight = useRef(false);
  const open = action.status === "proposed";
  const set = (key: string, value: string | number | null) => { setEdits(previous => ({ ...previous, [key]: value })); setError(""); };
  const running = working(action);
  const changed = useRef(onChange);
  useEffect(() => { changed.current = onChange; });
  // Follow the job a confirmed card started until it finishes, then show its outcome here.
  useEffect(() => {
    if (!running) return;
    let active = true;
    const timer = setInterval(() => {
      if (document.visibilityState === "hidden") return;
      request<AssistantAction>(`/staff/assistant/actions/${action.id}`).then(next => {
        if (!active) return;
        changed.current(next);
        if (next.progress && !["queued", "running"].includes(next.progress.status)) window.dispatchEvent(new Event("wehire:workflow-updated"));
      }).catch(() => {});
    }, 2500);
    return () => { active = false; clearInterval(timer); };
  }, [running, action.id]);

  async function send(kind: "confirm" | "dismiss") {
    if (inflight.current || (kind === "confirm" && invalid(action, edits))) return;
    inflight.current = true; setBusy(kind); setError("");
    try {
      const body = kind === "confirm" ? { edits: action.tool === "record_decision" ? { ...edits, remark: String(edits.remark ?? "").trim() || null } : edits } : undefined;
      const next = await request<AssistantAction>(`/staff/assistant/actions/${action.id}/${kind}`, "POST", body);
      onChange(next);
      // Open pages (review queue, vacancy studio) refresh their own data.
      if (kind === "confirm") window.dispatchEvent(new Event("wehire:workflow-updated"));
    } catch (e) { setError((e as Error).message); }
    finally { inflight.current = false; setBusy(null); }
  }

  const status = action.status === "confirmed" ? { label: "Confirmed", icon: <Check className="size-3" />, tone: "bg-emerald-50 text-emerald-700 ring-emerald-200/70 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/20" }
    : action.status === "dismissed" ? { label: "Dismissed", icon: <X className="size-3" />, tone: "bg-slate-100 text-slate-500 ring-slate-200 dark:bg-white/5 dark:ring-white/10" }
    : action.status === "expired" ? { label: "Expired", icon: <Clock3 className="size-3" />, tone: "bg-slate-100 text-slate-500 ring-slate-200 dark:bg-white/5 dark:ring-white/10" }
    : { label: "Needs your confirmation", icon: <span className="size-1.5 rounded-full bg-brand-500 motion-safe:animate-pulse" />, tone: "bg-brand-50 text-brand-700 ring-brand-100 dark:bg-brand-500/10 dark:text-[#ddd3ff] dark:ring-brand-400/20" };

  return <motion.li layout initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ type: "spring", stiffness: 380, damping: 32 }}
    className={cn("relative overflow-hidden rounded-[1.35rem] border bg-white shadow-[0_1px_2px_rgb(40_24_80/0.05),0_18px_36px_-26px_rgb(76_29_149/0.45)] dark:bg-white/[0.04]",
      open ? "border-brand-200/80 dark:border-brand-400/25" : "border-slate-200/80 dark:border-white/10")}>
    <div className="flex items-start gap-3 px-4 pb-3 pt-4">
      <span aria-hidden className={cn("grid size-9 shrink-0 place-items-center rounded-xl [&_svg]:size-[18px]",
        open ? "bg-[linear-gradient(135deg,#a78bfa,#6d28d9)] text-white shadow-[0_8px_16px_-8px_rgb(109_40_217/0.8),inset_0_1px_0_rgb(255_255_255/0.25)]" : "bg-slate-100 text-slate-500 dark:bg-white/5")}>
        {ICONS[action.tool]}
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-[13.5px] font-semibold text-slate-900 dark:text-white">{action.title}</p>
        <p className="mt-0.5 truncate text-xs text-slate-500" title={action.subject}>{action.subject}</p>
      </div>
      <span className={cn("inline-flex h-6 shrink-0 items-center gap-1.5 rounded-full px-2.5 text-[10.5px] font-semibold ring-1 ring-inset", status.tone)}>{status.icon}{status.label}</span>
    </div>

    {action.details.length > 0 && <dl className="mx-4 grid grid-cols-2 gap-x-4 gap-y-2.5 rounded-2xl bg-slate-50/80 px-3.5 py-3 ring-1 ring-inset ring-slate-200/60 dark:bg-white/[0.03] dark:ring-white/10">
      {action.details.map(item => <div key={item.label} className="min-w-0">
        <dt className="text-[10.5px] font-medium text-slate-500">{item.label}</dt>
        <dd className="mt-0.5 truncate text-[12.5px] font-semibold text-slate-800 dark:text-white/90" title={item.value}>{item.value}</dd>
      </div>)}
    </dl>}

    <AnimatePresence initial={false} mode="wait">
      {open ? <motion.div key="open" exit={{ opacity: 0, height: 0 }} className="space-y-3 px-4 pb-4 pt-3.5">
        <Controls action={action} edits={edits} set={set} disabled={!!busy} />
        <p className="text-xs leading-5 text-slate-500">{action.note}</p>
        {error && <p role="alert" className="rounded-xl bg-red-50 px-3 py-2 text-xs leading-5 text-red-700 ring-1 ring-inset ring-red-100 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/20">{error}</p>}
        <div className="flex items-center justify-end gap-2 pt-0.5">
          <button type="button" disabled={!!busy} onClick={() => void send("dismiss")} className={buttonClass({ variant: "ghost", size: "sm" })}>{busy === "dismiss" ? <Spinner /> : null}Dismiss</button>
          <button type="button" disabled={!!busy || invalid(action, edits)} onClick={() => void send("confirm")} className={buttonClass({ size: "sm" })}>{busy === "confirm" ? <Spinner /> : null}{CONFIRM[action.tool]}</button>
        </div>
      </motion.div>
      : <motion.div key="closed" initial={{ opacity: 0 }} animate={{ opacity: 1 }}>
        {action.progress && <Outcome progress={action.progress} />}
        <div className="flex items-center justify-between gap-3 px-4 pb-4 pt-3">
        <p role="status" className={cn("flex min-w-0 items-center gap-2 text-[12.5px] leading-5", action.progress?.status === "failed" ? "text-red-700 dark:text-red-300" : "text-slate-600 dark:text-white/70")}>
          {running && <Spinner />}
          {action.status === "confirmed" ? outcomeSummary(action) : action.status === "expired" ? "This card expired. Ask again for a fresh one." : "Nothing was changed."}
        </p>
        {action.status === "confirmed" && action.url && /^\/(?:staff(?:[/?]|$)|admin\/vacancies\/[1-9]\d*\?tab=potential$)/.test(action.url) && <a href={action.url}
          className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-brand-700 underline decoration-brand-200 underline-offset-4 hover:decoration-brand-500 dark:text-[#ddd3ff]">{OPEN[action.tool]}<ArrowUpRight aria-hidden className="size-3.5" /></a>}
        </div>
      </motion.div>}
    </AnimatePresence>
  </motion.li>;
}

export function ActionCards({ actions, onChange }: { actions: AssistantAction[]; onChange: (action: AssistantAction) => void }) {
  return <ul aria-label="Prepared actions" className="mt-4 grid max-w-[28rem] grid-cols-1 gap-3">
    {actions.map(action => <ActionCard key={action.id} action={action} onChange={onChange} />)}
  </ul>;
}
