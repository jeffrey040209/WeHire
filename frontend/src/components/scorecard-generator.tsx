"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Check, RefreshCw, RotateCcw } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { HALF_STEP_RULE, levelLabel, ratingScale, type Configuration, type Criterion, type Rule, type Vacancy } from "@/lib/vacancies";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, cn } from "@/components/ui/styles";
import { useUnsavedWork } from "@/components/unsaved-work";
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
  // A written proposal waits to be applied to the draft; a typed change request is lost on leaving.
  useUnsavedWork("scorecard-proposal", !locked && proposal && job.status === "succeeded" && !job.applied_revision && !job.stale
    ? { kind: "pending", label: "the AI scorecard proposal is not applied to the draft" } : null);
  useUnsavedWork("scorecard-request", !locked && canRevise && instruction.trim()
    ? { kind: "edit", label: "your scorecard change request", blocker: "Send the scorecard change request with Revise proposal, or clear it." } : null);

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
  const state = !job ? null : job.status === "failed" ? <Badge tone="warning" dot>Not written</Badge>
    : job.status !== "succeeded" ? <Badge tone="brand" dot>{job.status === "queued" ? "Queued" : "Writing"}</Badge>
    : approvedSource ? <Badge tone="success" dot>Approved snapshot</Badge>
    : appliedHere ? <Badge tone="success" dot>Applied to draft</Badge>
    : locked ? <Badge>Earlier proposal</Badge> : <Badge tone="brand" dot>Ready for review</Badge>;
  return <section aria-label="AI scorecard generation" className="space-y-5">
    <div className="flex flex-wrap items-start gap-3">
      <div className="mr-auto min-w-0">
        <h2 className="text-[22px] font-semibold tracking-tight">{locked || proposal ? "Resume scorecards" : "Let AI prepare the scorecard"}</h2>
        <p className={cn("mt-1 max-w-xl text-[13.5px] leading-5", muted)}>{locked
          ? "Each level is scored on its own criteria, with weights adding up to 100%. To change them, create a new draft."
          : "Written from the saved role brief. Review it, ask for changes in plain words, then apply it to your draft. HR approves separately."}</p>
      </div>
      <div className="flex items-center gap-2">
        {state}
        <button type="button" onClick={() => void load()} aria-label="Refresh the proposal" title="Refresh"
          className={buttonClass({ variant: "ghost", size: "sm", className: "size-8 px-0" })}><RefreshCw aria-hidden /></button>
        {!locked && proposal && <button type="button" disabled={unavailable} aria-busy={busy || running} onClick={() => void generate(false)} className={buttonClass({ variant: "secondary", size: "sm" })}>
          {busy || running ? <Spinner /> : <RotateCcw data-button-icon aria-hidden />}{busy || running ? "Writing…" : "Write again"}</button>}
        {!locked && !proposal && <button type="button" disabled={unavailable} aria-busy={busy || running} onClick={() => void generate(false)} className={buttonClass({ size: "lg", className: "group gap-3 pl-6 pr-1.5" })}>
          {busy || running ? "Writing…" : "Generate scorecard"}
          <span aria-hidden className="grid size-9 place-items-center rounded-full bg-white/20 ring-1 ring-inset ring-white/25 transition-colors group-hover:bg-white/30">{busy || running ? <Spinner /> : <ArrowRight data-button-icon="" className="transition-transform duration-300 group-hover:translate-x-0.5" />}</span>
        </button>}
      </div>
    </div>
    {dirty && <Alert tone="warning">Save your role brief before generating or applying a proposal.</Alert>}
    {error && <Alert>{error}</Alert>}
    {job && job.status !== "succeeded" && <div role="status" aria-live="polite" className="flex flex-wrap items-center gap-2 text-sm">
      {job.status !== "failed" && <Spinner />}
      <span className={muted}>{job.status === "failed" ? job.failure_reason || "The scorecard could not be written. Generate it again." : "The AI is writing the scorecard."} Attempt {job.attempts} of {job.max_attempts}.</span></div>}
    {job?.status === "failed" && <FailureReasons calls={job.llm_calls ?? []} />}
    {job?.stale && !appliedHere && <Alert tone="warning">{locked ? "This earlier proposal cannot be applied to the current snapshot. Create a new draft for changes." : "This proposal is out of date because the role brief changed. Generate a fresh one."}</Alert>}
    {proposal && job?.result && <>
      {!approvedSource && locked && <p className={cn("text-xs", muted)}>An earlier proposal. The saved scorecard is in the Preview tab.</p>}
      <ReviewNotes proposal={proposal} />
      <ProposedCriteria key={job.id} criteria={proposal.criteria} />
      {!locked && <>
        {!job.applied_revision && !job.stale && <div className="flex flex-wrap items-center gap-3 rounded-[1.75rem] border border-[#e7e1f3] bg-[#faf8fd] p-2 pl-5 dark:border-white/10 dark:bg-white/[0.04]">
          <label className="mr-auto flex items-center gap-2.5 text-sm"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} className="size-4 accent-[#6d4ae0]" />I reviewed the criteria and the requirements the AI can&apos;t check.</label>
          <button type="button" disabled={unavailable || !reviewed} onClick={() => void apply()} className={buttonClass()}><Check data-button-icon aria-hidden />Apply to draft</button></div>}
        {canRevise && <div className="space-y-3 border-t border-[#e7e1f3] pt-5 dark:border-white/10"><label className="block text-sm font-semibold" htmlFor="scorecard-revision">Ask for changes in plain words</label><textarea id="scorecard-revision" rows={2} maxLength={4000} value={instruction} onChange={e => setInstruction(e.target.value)} placeholder="e.g. For Junior, weigh Python fundamentals and supervised project work more." className={autoTextareaClass} /><button type="button" disabled={unavailable || !instruction.trim()} onClick={() => void generate(true)} className={buttonClass({ variant: "secondary", className: "group" })}>Revise proposal<ArrowRight aria-hidden className="transition-transform duration-300 group-hover:translate-x-0.5" /></button></div>}
      </>}
    </>}
    <p className={cn("text-xs leading-5", muted)}>Missing evidence stays unknown. AI cannot approve a vacancy. DISC stays separate from screening scores.</p>
  </section>;
}

const muted = "text-slate-500 dark:text-[#a9a3b5]";
const weightText = (weight: string | number) => `${Number(weight)}%`;

/** Each level's scorecard as a column, at most three in a row (a fourth and fifth level wrap to a second row), with
 * the picked criterion's 0 to 4 ladder underneath. */
function ProposedCriteria({ criteria }: { criteria: Criterion[] }) {
  const levels = [...new Set(criteria.map(c => c.level ?? ""))];
  const [picked, setPicked] = useState<{ level: string; name: string } | null>(null);
  const chosen = (picked && criteria.find(c => (c.level ?? "") === picked.level && c.name === picked.name)) || criteria[0];
  const heaviest = Math.max(1, ...criteria.map(c => Number(c.weight)));
  if (!chosen) return null;
  const chosenLevel = chosen.level ?? "";
  // With four or five levels the ladder sits below a second row: bring it into view.
  const reveal = () => requestAnimationFrame(() => document.getElementById("criterion-ladder")?.scrollIntoView({ block: "nearest",
    behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }));
  return <div className="space-y-4">
    <div className={cn("grid gap-4", levels.length === 2 && "md:grid-cols-2", levels.length >= 3 && "md:grid-cols-2 lg:grid-cols-3")}>
      {levels.map(level => {
        const shown = criteria.filter(c => (c.level ?? "") === level);
        const total = shown.reduce((sum, c) => sum + Number(c.weight), 0);
        return <section key={level} aria-label={level ? `${levelLabel(level)} scorecard` : "Scorecard"}
          className="rounded-3xl border border-[#e7e1f3] bg-white p-4 dark:border-white/10 dark:bg-white/[0.04]">
          <div className="flex items-center gap-2 px-2 pb-2">
            <h3 className="text-base font-semibold">{level ? levelLabel(level) : "Criteria"}</h3>
            <span className="rounded-full bg-[#f0ebff] px-2.5 py-0.5 text-xs font-semibold text-[#4c2fb8] dark:bg-[#a594ff]/15 dark:text-[#d6ceff]">{shown.length} criteria</span>
            <span className={cn("ml-auto text-xs tabular-nums", muted)}>Total <strong className="font-semibold text-slate-700 dark:text-[#ece8f3]">{weightText(total)}</strong></span>
          </div>
          <ul className="space-y-1">{shown.map(c => {
            const on = c === chosen;
            return <li key={c.name}><button type="button" aria-pressed={on} aria-controls="criterion-ladder" onClick={() => { setPicked({ level, name: c.name }); reveal(); }}
              className={cn("grid w-full grid-cols-[1fr_auto] items-center gap-x-3 gap-y-1.5 rounded-2xl px-3 py-2.5 text-left transition outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]",
                on ? "bg-[#f0ebff] dark:bg-[#a594ff]/15" : "hover:bg-[#faf8fd] dark:hover:bg-white/[0.04]")}>
              <span className="min-w-0 text-[13.5px] leading-5 font-semibold text-slate-800 dark:text-[#ece8f3]">{c.name}</span>
              <span className="text-[13px] font-bold tabular-nums text-[#4c2fb8] dark:text-[#d6ceff]">{weightText(c.weight)}</span>
              <span aria-hidden className="col-span-2 h-1.5 overflow-hidden rounded-full bg-[#ece6f8] dark:bg-white/10">
                <span className="block h-full rounded-full bg-[linear-gradient(90deg,#8d72f0,#5b3bd0)] dark:bg-[linear-gradient(90deg,#a594ff,#8d72f0)]" style={{ width: `${Number(c.weight) / heaviest * 100}%` }} />
              </span>
            </button></li>;
          })}</ul>
        </section>;
      })}
    </div>
    <div id="criterion-ladder" aria-live="polite" className="rounded-3xl border border-[#e7e1f3] bg-[#f6f3fd] px-5 py-5 text-slate-900 sm:px-6 dark:border-white/10 dark:bg-[#1b1922] dark:text-[#f4f1fa]">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="text-base font-semibold">{chosen.name}</h3>
        <span className="rounded-full bg-[#ebe5ff] px-2.5 py-0.5 text-xs font-semibold text-[#4c2fb8] dark:bg-[#2f2945] dark:text-[#d6ceff]">{chosenLevel ? `${levelLabel(chosenLevel)} · ` : ""}{weightText(chosen.weight)}</span>
      </div>
      {chosen.description && <p className="mt-1.5 max-w-3xl text-[13.5px] leading-5 text-[#4b445e] dark:text-[#d4cde2]">{chosen.description}</p>}
      <ol className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-5">{ratingScale(chosen.anchors).filter(a => !a.half).map(a =>
        <li key={a.rating} className="rounded-2xl border border-[#ece6f8] bg-white p-3 text-[13px] leading-5 text-[#2a2438] dark:border-white/[0.06] dark:bg-[#26232e] dark:text-[#ece8f3]">
          <span className="mb-1 block text-lg font-bold text-[#5b3bd0] tabular-nums dark:text-[#c9b8ff]">{a.rating}</span>{a.description}</li>)}</ol>
      <p className="mt-3 text-xs text-[#5f5873] dark:text-[#bdb5cf]">{HALF_STEP_RULE}</p>
    </div>
  </div>;
}

/** Mandatory rules and the requirements the AI can't check: one chip each when there are none. */
function ReviewNotes({ proposal }: { proposal: Pick<Proposal, "unsupported_requirements" | "mandatory_rules"> }) {
  const rules = proposal.mandatory_rules, unsupported = proposal.unsupported_requirements;
  const chip = "rounded-full bg-[#f1eef6] px-3 py-1 text-xs font-semibold text-[#4b445e] dark:bg-white/[0.06] dark:text-[#d9d3e6]";
  return <div className="space-y-3">
    {(!rules.length || !unsupported.length) && <div className="flex flex-wrap gap-2">
      {!rules.length && <span className={chip}>Mandatory rules · none</span>}
      {!unsupported.length && <span className={chip} title="A person still reviews every shortlist.">Requirements the AI can&apos;t check · none</span>}
    </div>}
    {rules.length > 0 && <div><h3 className="text-sm font-semibold">Mandatory rules</h3>
      <div className="mt-2 grid gap-2 md:grid-cols-2">{rules.map(r => <div key={r.name} className="rounded-2xl border border-[#e7e1f3] bg-white p-3.5 text-sm dark:border-white/10 dark:bg-white/[0.04]">
        <strong>{r.name}</strong><p className={cn("mt-1", muted)}>{r.requirement}</p></div>)}</div></div>}
    {unsupported.length > 0 && <div className="rounded-2xl border border-amber-200 bg-amber-50/60 p-4 dark:border-[#f5c96a]/25 dark:bg-[#f5c96a]/10">
      <h3 className="text-sm font-semibold">Requirements the AI can&apos;t check · not enforced</h3>
      <ul className="mt-2 list-disc space-y-1 pl-4 text-sm">{unsupported.map((note, i) => <li key={i}>{note}</li>)}</ul></div>}
  </div>;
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
