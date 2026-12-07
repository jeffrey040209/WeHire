"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowRight, Check, RefreshCw } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import type { Configuration, Criterion, Rule, Vacancy } from "@/lib/vacancies";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, inputClass } from "@/components/ui/styles";

type Proposal = { mandatory_rules: Rule[]; criteria: Criterion[]; assumptions: string[]; unsupported_requirements: string[] };
type Job = { id: number; status: "queued" | "running" | "succeeded" | "failed"; attempts: number; max_attempts: number;
  failure_reason: string | null; stale: boolean; source_revision: number; applied_revision: number | null;
  result: { proposal: Proposal; provider: string; model: string; source_revision: number; model_calls: number } | null };

export function ScorecardGenerator({ vacancyId, version, dirty, locked, onApplied }: {
  vacancyId: number; version: Configuration; dirty: boolean; locked: boolean; onApplied: (record: Vacancy) => void;
}) {
  const base = `/staff/vacancies/${vacancyId}/versions/${version.id}/scorecard-jobs`;
  const [jobs, setJobs] = useState<Job[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [instruction, setInstruction] = useState("");
  const [reviewed, setReviewed] = useState(false);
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
  const job = jobs.find(j => j.id === selectedId) ?? jobs[0];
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
      pending.current = null; setSelectedId(created.id); if (revise) setInstruction(""); await load();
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
    <div className="flex flex-wrap items-center justify-between gap-3"><div><Badge tone="brand">Alibaba · AI drafting</Badge><h2 className="mt-3 text-lg font-semibold">{locked ? "Scorecard proposal history" : "Let AI prepare the scorecard."}</h2><p className="mt-1 text-sm leading-6 text-slate-500">{locked ? "Historical proposals are read-only. View the saved scorecard and approval provenance in the Preview tab." : "Generate from the saved role brief, review the proposal, then apply it to your draft. HR approves separately."}</p></div>{!locked && <button type="button" disabled={unavailable} aria-busy={busy || running} onClick={() => void generate(false)} className={buttonClass({ size: "lg", className: "group gap-3 pl-6 pr-1.5" })}>
      {busy || running ? "Generating…" : "Generate scorecard"}
      <span aria-hidden className="grid size-9 place-items-center rounded-full bg-white/20 ring-1 ring-inset ring-white/25 transition-colors group-hover:bg-white/30">{busy || running ? <Spinner /> : <ArrowRight className="transition-transform duration-300 group-hover:translate-x-0.5" />}</span>
    </button>}</div>
    {dirty && <Alert tone="warning">Save your role brief before generating or applying a proposal.</Alert>}
    {error && <Alert>{error}</Alert>}
    <div className="flex flex-wrap items-center gap-3"><button type="button" onClick={() => void load()} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Refresh proposals</button>{jobs.length > 0 && <select aria-label="Scorecard proposal" value={job?.id ?? ""} onChange={e => { setSelectedId(Number(e.target.value)); setReviewed(false); }} className={`${inputClass} h-11 min-w-0 max-w-full rounded-xl px-3`}>{jobs.map(j => <option key={j.id} value={j.id}>Proposal #{j.id} · {j.status} · source r{j.source_revision}</option>)}</select>}</div>
    {job && <div role="status" aria-live="polite" className="flex flex-wrap items-center gap-3 text-sm"><Badge tone={job.status === "failed" ? "warning" : job.status === "succeeded" ? "success" : "brand"}>{job.status}</Badge>{["queued", "running"].includes(job.status) && <Spinner />}<span className="text-slate-500">Attempt {job.attempts}/{job.max_attempts}</span>{job.status === "failed" && <span>{job.failure_reason || "Generation failed. Try a new generation request."}</span>}</div>}
    {job?.stale && !appliedHere && <Alert tone="warning">{locked ? "This historical proposal cannot be applied to the current snapshot. Create a new draft for changes." : "This proposal is stale because its source draft changed. Generate a fresh proposal."}</Alert>}
    {proposal && job?.result && <>
      <div className="text-xs leading-5 text-slate-500">{job.result.provider} / {job.result.model} · source revision {job.result.source_revision} · {job.result.model_calls} model call(s). {approvedSource ? "Applied to this approved snapshot." : "Proposal history; view the saved configuration in the Preview tab."}</div>
      <ReviewNotes proposal={proposal} />
      <h3 className="text-sm font-semibold">Proposed mandatory rules</h3>{proposal.mandatory_rules.length ? proposal.mandatory_rules.map(r => <div key={r.name} className="rounded-xl border border-slate-200/70 bg-slate-50 p-3.5 text-sm"><strong>{r.name}</strong><p className="mt-1 text-slate-500">{r.requirement}</p></div>) : <p className="text-sm text-slate-500">No explicit mandatory rules proposed.</p>}
      <h3 className="text-sm font-semibold">Proposed weighted criteria · 100%</h3>{proposal.criteria.map(c => <details key={c.name} className="rounded-xl border border-slate-200/70 bg-slate-50 p-4"><summary className="cursor-pointer text-sm font-semibold">{c.name} <span className="ml-2 text-brand-600">{c.weight}%</span></summary><p className="mt-3 text-sm text-slate-500">{c.description}</p><ol className="mt-3 space-y-2">{c.anchors.map(a => <li key={a.rating} className="flex gap-3 text-sm"><strong>{a.rating}</strong><span>{a.description}</span></li>)}</ol></details>)}
      {!locked && <>
        {!job.applied_revision && !job.stale && <><label className="flex items-start gap-3 text-sm"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} className="mt-1" />I reviewed the criteria, assumptions and unsupported requirements for job relevance.</label><button type="button" disabled={unavailable || !reviewed} onClick={() => void apply()} className={buttonClass()}><Check aria-hidden />Apply proposal to draft</button></>}
        {appliedHere && <Alert tone="info">Applied to draft. Assigned staff can approve after completing the role brief and review.</Alert>}
        {canRevise && <div className="space-y-3 border-t border-brand-100 pt-5"><label className="block text-sm font-medium" htmlFor="scorecard-revision">Request changes in plain language</label><textarea id="scorecard-revision" rows={3} maxLength={4000} value={instruction} onChange={e => setInstruction(e.target.value)} placeholder="e.g. For this junior role, emphasise Python fundamentals and supervised project work." className={autoTextareaClass} /><button type="button" disabled={unavailable || !instruction.trim()} onClick={() => void generate(true)} className={buttonClass({ variant: "secondary", className: "group" })}>Revise proposal<ArrowRight aria-hidden className="transition-transform duration-300 group-hover:translate-x-0.5" /></button></div>}
      </>}
    </>}
    <p className="text-xs leading-5 text-slate-500">Missing evidence remains unknown. AI cannot approve a vacancy. DISC stays separate from screening scores.</p>
  </section>;
}

function ReviewNotes({ proposal }: { proposal: Pick<Proposal, "assumptions" | "unsupported_requirements"> }) {
  return <div className="grid gap-3 sm:grid-cols-2">{[["Assumptions to review", proposal.assumptions], ["Unsupported requirements · not enforced", proposal.unsupported_requirements]].map(([title, notes]) => <div key={title as string} className="rounded-xl border border-amber-200 bg-amber-50/60 p-4"><h3 className="text-sm font-semibold">{title as string}</h3>{(notes as string[]).length ? <ul className="mt-2 list-disc space-y-1 pl-4 text-sm">{(notes as string[]).map((note, i) => <li key={i}>{note}</li>)}</ul> : <p className="mt-2 text-sm text-slate-500">None flagged. Human review is still required.</p>}</div>)}</div>;
}
