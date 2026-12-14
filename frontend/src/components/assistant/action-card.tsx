"use client";

import { AnimatePresence, motion } from "motion/react";
import { ArrowUpRight, Banknote, Check, ClipboardCheck, Clock3, MessagesSquare, PenLine, RefreshCw, UserSearch, X } from "lucide-react";
import { useRef, useState, type ReactNode } from "react";
import { adminRequest as request } from "@/lib/admin-api";
import { Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, cn, inputClass } from "@/components/ui/styles";
import type { ActionTool, AssistantAction } from "./contracts";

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
  find_potential_candidates: "Open vacancy",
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
      <input type="number" min={0} max={60} value={Number(edits.experience_min ?? 0)} disabled={disabled} onChange={e => set("experience_min", Number(e.target.value))} className={small} />
    </Field>
    <Field label="To (years)">
      <input type="number" min={0} max={60} value={Number(edits.experience_max ?? 0)} disabled={disabled} onChange={e => set("experience_max", Number(e.target.value))} className={small} />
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
    const low = Number(edits.experience_min), high = Number(edits.experience_max);
    return !Number.isInteger(low) || !Number.isInteger(high) || low < 0 || high > 60 || low > high || !/^[A-Z]{3}$/.test(String(edits.currency ?? ""));
  }
  return false;
}

function outcomeSummary(action: AssistantAction) {
  const edits = action.result?.edits ?? {};
  if (action.tool === "record_decision") {
    const label = OUTCOMES.find(o => o.value === edits.outcome)?.done ?? DONE.record_decision;
    return edits.remark ? `${label} · ${String(edits.remark)}` : label;
  }
  return DONE[action.tool];
}

export function ActionCard({ action, onChange }: { action: AssistantAction; onChange: (action: AssistantAction) => void }) {
  const [edits, setEdits] = useState<Edits>(() => ({ ...action.defaults }));
  const [busy, setBusy] = useState<"confirm" | "dismiss" | null>(null);
  const [error, setError] = useState("");
  const inflight = useRef(false);
  const open = action.status === "proposed";
  const set = (key: string, value: string | number | null) => { setEdits(previous => ({ ...previous, [key]: value })); setError(""); };

  async function send(kind: "confirm" | "dismiss") {
    if (inflight.current) return;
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
    {open && <span aria-hidden className="absolute inset-x-0 top-0 h-[3px] bg-[linear-gradient(90deg,#c4b5fd,#7c3aed,#c4b5fd)]" />}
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
      : <motion.div key="closed" initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="flex items-center justify-between gap-3 px-4 pb-4 pt-3">
        <p className="min-w-0 text-[12.5px] leading-5 text-slate-600 dark:text-white/70">
          {action.status === "confirmed" ? outcomeSummary(action) : action.status === "expired" ? "This card expired. Ask again for a fresh one." : "Nothing was changed."}
        </p>
        {action.status === "confirmed" && /^\/staff(?:[/?]|$)/.test(action.url) && <a href={action.url}
          className="inline-flex shrink-0 items-center gap-1 text-xs font-semibold text-brand-700 underline decoration-brand-200 underline-offset-4 hover:decoration-brand-500 dark:text-[#ddd3ff]">{OPEN[action.tool]}<ArrowUpRight aria-hidden className="size-3.5" /></a>}
      </motion.div>}
    </AnimatePresence>
  </motion.li>;
}

export function ActionCards({ actions, onChange }: { actions: AssistantAction[]; onChange: (action: AssistantAction) => void }) {
  return <ul aria-label="Prepared actions" className="mt-4 grid max-w-[28rem] grid-cols-1 gap-3">
    {actions.map(action => <ActionCard key={action.id} action={action} onChange={onChange} />)}
  </ul>;
}
