"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Check, ChevronDown, RefreshCw } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { HALF_STEP_RULE, levelLabel, ratingScale, type Configuration, type Criterion, type Rule, type Vacancy } from "@/lib/vacancies";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, cn } from "@/components/ui/styles";
import { validationReason, type ValidationFinding } from "@/lib/failure-reasons";

type Proposal = { mandatory_rules: Rule[]; criteria: Criterion[]; assumptions: string[]; unsupported_requirements: string[] };
type Job = { id: number; status: "queued" | "running" | "succeeded" | "failed"; attempts: number; max_attempts: number;
  failure_reason: string | null; stale: boolean; source_revision: number; applied_revision: number | null;
  llm_calls?: { id: number; validation_errors: ValidationFinding[] | null }[];
  result: { proposal: Proposal; provider: string; model: string; source_revision: number; model_calls: number } | null };

export function ScorecardGenerator({ vacancyId, version, dirty, locked, onApplied }: {
  vacancyId: number; version: Configuration; dirty: boolean; locked: boolean; onApplied: (record: Vacancy) => void;
}) {
  const base = `/staff/vacancies/${vacancyId}/versions/${version.id}/scorecard-jobs`;
  const [jobs, setJobs] = useState<Job[]>([]);
  const [instruction, setInstruction] = useState("");
  const [reviewedFor, setReviewedFor] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Retain the same key after a network failure; a changed request gets a new key.
  const pending = useRef<{ fingerprint: string; key: string } | null>(null);
  const load = useCallback(async () => {
    try { const data = await request<{ items: Job[] }>(base); setJobs(data.items); setError(""); }
    catch (e) { setError((e as Error).message); }
  }, [base]);
  useEffect(() => {
    const refresh = () => { void load(); };
    window.addEventListener("wehire:workflow-updated", refresh);
    return () => window.removeEventListener("wehire:workflow-updated", refresh);
  }, [load]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load, version.revision]);
  const running = jobs.some(j => j.status === "queued" || j.status === "running");
  useEffect(() => { if (!running) return; const timer = setInterval(() => void load(), 2000); return () => clearInterval(timer); }, [load, running]);
  const job = (locked ? jobs.find(item => item.id === version.generation_provenance?.job_id) : undefined) ?? jobs[0];
  const reviewed = Boolean(job && reviewedFor === job.id);
  const setReviewed = (value: boolean) => setReviewedFor(value ? job?.id ?? null : null);
  const proposal = job?.result?.proposal;
  const approvedSource = locked && Boolean(job && version.generation_provenance?.job_id === job.id);
  const appliedHere = job?.applied_revision === version.revision || approvedSource;
  const canRevise = Boolean(proposal && (!job.stale || appliedHere));
  const unavailable = locked || dirty || busy || running;

  async function generate(revise: boolean) {
    setBusy(true); setError(""); setReviewed(false);
    const body = { revision: version.revision, ...(revise ? { parent_job_id: job?.id, instruction: instruction.trim() } : {}) };
    const fingerprint = JSON.stringify({ base, body });
    if (pending.current?.fingerprint !== fingerprint) pending.current = { fingerprint, key: crypto.randomUUID() };
    try {
      const created = await request<Job>(base, "POST", body, { "Idempotency-Key": pending.current.key });
      pending.current = null; setJobs(previous => [created, ...previous.filter(job => job.id !== created.id)]); if (revise) setInstruction(""); await load();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function apply() {
    if (!job) return;
    setBusy(true); setError("");
    try {
      const record = await request<Vacancy>(`${base}/${job.id}/apply`, "POST", { revision: version.revision, review_confirmed: true });
      onApplied(record); setReviewed(false); await load();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <section aria-label="AI scorecard generation" className="space-y-5">
    <div className="flex flex-wrap items-center justify-between gap-3"><div><Badge tone="brand">AI drafting</Badge><h2 className="mt-3 text-lg font-semibold">{locked ? "Scorecard proposal" : "Let AI prepare the scorecard."}</h2><p className="mt-1 text-sm leading-6 text-slate-500">{locked ? "Historical proposals are read-only. View the saved scorecard and approval provenance in the Preview tab." : "Generate from the saved role brief, review the proposal, then apply it to your draft. HR approves separately."}</p></div>{!locked && <button type="button" disabled={unavailable} aria-busy={busy || running} onClick={() => void generate(false)} className={buttonClass({ size: "lg", className: "group gap-3 pl-6 pr-1.5" })}>
      {busy || running ? "Generating…" : "Generate scorecard"}
      <span aria-hidden className="grid size-9 place-items-center rounded-full bg-white/20 ring-1 ring-inset ring-white/25 transition-colors group-hover:bg-white/30">{busy || running ? <Spinner /> : <ArrowRight data-button-icon="" className="transition-transform duration-300 group-hover:translate-x-0.5" />}</span>
    </button>}</div>
    {dirty && <Alert tone="warning">Save your role brief before generating or applying a proposal.</Alert>}
    {error && <Alert>{error}</Alert>}
    <div className="flex flex-wrap items-center gap-3"><button type="button" onClick={() => void load()} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Refresh proposal</button></div>
    {job && <div role="status" aria-live="polite" className="flex flex-wrap items-center gap-3 text-sm"><Badge tone={job.status === "failed" ? "warning" : job.status === "succeeded" ? "success" : "brand"}>{job.status === "queued" ? "Scorecard queued" : job.status === "running" ? "Generating scorecard" : job.status === "succeeded" ? "Scorecard ready" : "Scorecard failed"}</Badge>{["queued", "running"].includes(job.status) && <Spinner />}<span className="text-slate-500">Attempt {job.attempts}/{job.max_attempts}</span>{job.status === "failed" && <span>{job.failure_reason || "Generation failed. Try a new generation request."}</span>}</div>}
    {job?.status === "failed" && <FailureReasons calls={job.llm_calls ?? []} />}
    {job?.stale && !appliedHere && <Alert tone="warning">{locked ? "This historical proposal cannot be applied to the current snapshot. Create a new draft for changes." : "This proposal is stale because its source draft changed. Generate a fresh proposal."}</Alert>}
    {proposal && job?.result && <>
      <div className="text-xs leading-5 text-slate-500">{approvedSource ? "Applied to this approved snapshot." : "Proposal history; view the saved configuration in the Preview tab."}</div>
      <ReviewNotes proposal={proposal} />
      <h3 className="text-sm font-semibold">Proposed mandatory rules</h3>{proposal.mandatory_rules.length ? proposal.mandatory_rules.map(r => <div key={r.name} className="rounded-xl border border-slate-200/70 bg-slate-50 p-3.5 text-sm"><strong>{r.name}</strong><p className="mt-1 text-slate-500">{r.requirement}</p></div>) : <p className="text-sm text-slate-500">No explicit mandatory rules proposed.</p>}
      <ProposedCriteria key={job.id} criteria={proposal.criteria} />
      {!locked && <>
        {!job.applied_revision && !job.stale && <><label className="flex items-start gap-3 text-sm"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} className="mt-1" />I reviewed the criteria and unsupported requirements for job relevance.</label><button type="button" disabled={unavailable || !reviewed} onClick={() => void apply()} className={buttonClass()}><Check aria-hidden />Apply proposal to draft</button></>}
        {appliedHere && <Badge tone="success" dot>Applied to draft</Badge>}
        {canRevise && <div className="space-y-3 border-t border-brand-100 pt-5"><label className="block text-sm font-medium" htmlFor="scorecard-revision">Request changes in plain language</label><textarea id="scorecard-revision" rows={3} maxLength={4000} value={instruction} onChange={e => setInstruction(e.target.value)} placeholder="e.g. For this junior role, emphasise Python fundamentals and supervised project work." className={autoTextareaClass} /><button type="button" disabled={unavailable || !instruction.trim()} onClick={() => void generate(true)} className={buttonClass({ variant: "secondary", className: "group" })}>Revise proposal<ArrowRight aria-hidden className="transition-transform duration-300 group-hover:translate-x-0.5" /></button></div>}
      </>}
    </>}
    <p className="text-xs leading-5 text-slate-500">Missing evidence remains unknown. AI cannot approve a vacancy. DISC stays separate from screening scores.</p>
  </section>;
}

const weightText = (weight: string | number) => `${Number(weight)}%`;

// Multi-level proposals hold one scorecard per level; show them as tabs, one level at a time.
function ProposedCriteria({ criteria }: { criteria: Criterion[] }) {
  const levels = [...new Set(criteria.map(c => c.level ?? ""))];
  const [picked, setPicked] = useState(levels[0] ?? "");
  const level = levels.includes(picked) ? picked : levels[0] ?? "";
  const shown = criteria.filter(c => (c.level ?? "") === level);
  const total = shown.reduce((sum, c) => sum + Number(c.weight), 0);
  const tabbed = levels.length > 1 || Boolean(level);
  return <div className="space-y-4">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div>
        <h3 className="text-sm font-semibold">{tabbed ? "Proposed scorecards" : "Proposed weighted criteria"}</h3>
        <p className="mt-1 text-xs leading-5 text-slate-500">{tabbed ? "Each level is scored on its own criteria. Weights add up to 100% per level." : "Weights add up to 100%."}</p>
      </div>
      {tabbed && <div role="tablist" aria-label="Proposed scorecard level" className="inline-flex flex-wrap rounded-full bg-slate-100 p-1 ring-1 ring-slate-200/70 dark:bg-white/5 dark:ring-white/10">
        {levels.map(item => <button key={item} type="button" role="tab" id={`proposal-tab-${item}`} aria-controls="proposal-panel" aria-selected={level === item} onClick={() => setPicked(item)}
          className={cn("h-9 rounded-full px-4 text-sm font-medium transition", level === item ? "bg-[#1c171d] text-white shadow dark:bg-white dark:text-[#1c171d]" : "text-slate-600 hover:text-slate-900 dark:text-white/65 dark:hover:text-white")}>
          {levelLabel(item)}<span className={cn("ml-2 tabular-nums", level === item ? "text-white/60 dark:text-[#1c171d]/55" : "text-slate-400 dark:text-white/40")}>{criteria.filter(c => (c.level ?? "") === item).length}</span>
        </button>)}
      </div>}
    </div>
    <div id="proposal-panel" role={tabbed ? "tabpanel" : undefined} aria-labelledby={tabbed ? `proposal-tab-${level}` : undefined} className="space-y-2.5">
      <div className="flex items-baseline justify-between px-1 text-xs text-slate-500">
        <span>{tabbed ? `${levelLabel(level)} scorecard` : "Criteria"} · {shown.length} criteria</span>
        <span className="tabular-nums">Total <strong className="font-semibold text-slate-700 dark:text-white/80">{weightText(total)}</strong></span>
      </div>
      {shown.map(c => <details key={`${level}-${c.name}`} className="group rounded-2xl border border-slate-200/70 bg-slate-50 transition-colors open:bg-white dark:border-white/10 dark:bg-white/[0.03] dark:open:bg-white/[0.06]">
        <summary className="flex cursor-pointer list-none items-center gap-3 px-4 py-3.5 [&::-webkit-details-marker]:hidden">
          <ChevronDown aria-hidden className="size-4 shrink-0 text-slate-400 transition-transform group-open:rotate-180" />
          <span className="min-w-0 flex-1 text-sm font-semibold">{c.name}</span>
          <span className="shrink-0 rounded-full bg-brand-50 px-2.5 py-0.5 text-xs font-semibold tabular-nums text-brand-700 ring-1 ring-brand-100">{weightText(c.weight)}</span>
        </summary>
        <div className="border-t border-slate-200/70 px-4 pb-4 pt-3 dark:border-white/10">
          <p className="text-sm text-slate-500">{c.description}</p>
          <ol className="mt-3 space-y-2">{ratingScale(c.anchors).map(a => <li key={a.rating} className={cn("flex gap-3 text-sm", a.half && "text-slate-500")}><strong className="w-6 shrink-0 font-semibold tabular-nums">{a.rating}</strong><span>{a.description}</span></li>)}</ol>
          <p className="mt-3 text-xs text-slate-500">{HALF_STEP_RULE}</p>
        </div>
      </details>)}
    </div>
  </div>;
}

function ReviewNotes({ proposal }: { proposal: Pick<Proposal, "unsupported_requirements"> }) {
  return <div className="grid gap-3">{[["Unsupported requirements · not enforced", proposal.unsupported_requirements]].map(([title, notes]) => <div key={title as string} className="rounded-xl border border-amber-200 bg-amber-50/60 p-4"><h3 className="text-sm font-semibold">{title as string}</h3>{(notes as string[]).length ? <ul className="mt-2 list-disc space-y-1 pl-4 text-sm">{(notes as string[]).map((note, i) => <li key={i}>{note}</li>)}</ul> : <p className="mt-2 text-sm text-slate-500">None flagged. Human review is still required.</p>}</div>)}</div>;
}

/** Why the AI's scorecard was rejected, in plain words, from the last call that recorded its findings. */
function FailureReasons({ calls }: { calls: NonNullable<Job["llm_calls"]> }) {
  const findings = [...calls].reverse().find(call => call.validation_errors?.length)?.validation_errors ?? [];
  const reasons = [...new Set(findings.map(validationReason))];
  if (!reasons.length) return null;
  return <div className="rounded-2xl border border-amber-200/80 bg-amber-50/60 px-4 py-3 text-sm dark:border-amber-400/20 dark:bg-amber-400/10">
    <p className="font-medium text-amber-900 dark:text-[#fcd34d]">Why the AI&rsquo;s scorecard was rejected</p>
    <ul className="mt-1.5 list-disc space-y-1 pl-5 leading-6 text-amber-900/90 dark:text-[#fde68a]">{reasons.map(reason => <li key={reason}>{reason}</li>)}</ul>
    <p className="mt-2 text-xs leading-5 text-amber-800/80 dark:text-[#fcd34d]/75">The AI sometimes slips on a rule like this. Generating again usually works.</p>
  </div>;
}
