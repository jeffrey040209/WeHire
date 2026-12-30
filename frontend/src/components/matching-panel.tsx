"use client";

import { useEffect, useRef, useState } from "react";
import { Calculator, ChevronRight, RefreshCw } from "lucide-react";
import { CitedEvidence, Citation } from "@/components/ui/evidence";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { adminRequest as request } from "@/lib/admin-api";
import { halfStepText } from "@/lib/vacancies";
import { formatDateTime } from "@/lib/datetime";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { buttonClass, cn } from "@/components/ui/styles";

type Criterion = { criterion_id: number; name: string; description: string; weight: string; anchors: { rating: number; description: string }[]; state: "assessed" | "unknown"; rating: number | null; explanation: string; points: string | null; citations: { evidence_id: number; source_id: number; quote: string }[] };
type Result = { id: number; job_id: number; configuration_id: number; document_version: number; extraction_id: number; created_at: string; status: "complete" | "partial"; earned_points: string; assessed_weight: string; unresolved_weight: string; final_total: string | null; superseded: boolean; superseded_at_completion: boolean; criteria: Criterion[]; sources: { source_id: number; location: string; text: string }[] };
type Job = { id: number; status: string; attempts: number; max_attempts: number; failure_reason: string | null; llm_usage: { reported_totals: { total_tokens: number | null } } };
type History = { jobs: Job[]; items: Result[] };

const jobTone: Record<string, "brand" | "success" | "danger" | "neutral"> = { queued: "brand", running: "brand", succeeded: "success", failed: "danger" };
const jobLabel: Record<string, string> = { queued: "Matching queued", running: "Matching in progress", succeeded: "Matching succeeded", failed: "Matching failed" };

/**
 * How each criterion was scored, shown inside the rubric score card: the matching status and re-run
 * controls, then every criterion's explanation, arithmetic, approved anchors and cited resume quotes.
 * Criterion cards carry id="criterion-{id}" so the score card can jump to one.
 */
export function MatchingPanel({ applicationId, documentId, extractionId, enabled }: { applicationId: number; documentId: number; extractionId: number; enabled: boolean }) {
  const base = `/staff/applications/${applicationId}/resumes/${documentId}`;
  const [history, setHistory] = useState<History | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef<string | null>(null);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      try {
        const data = await request<History>(`${base}/matching-results`);
        if (cancelled) return;
        setHistory(data); setError("");
        if (data.jobs.some(j => ["queued", "running"].includes(j.status))) timer = setTimeout(load, 2500);
      } catch (e) { if (!cancelled) { setHistory(null); setError((e as Error).message); } }
    }
    void load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [base, refresh]);
  const running = history?.jobs.some(j => ["queued", "running"].includes(j.status));
  const result = history?.items[0];
  const job = history?.jobs[0];
  async function match() {
    if (busy || running || !history || !enabled) return;
    pending.current ??= crypto.randomUUID();
    setBusy(true); setError("");
    try {
      await request(`${base}/matching-jobs`, "POST", { extraction_id: extractionId }, { "Idempotency-Key": pending.current });
      if (!mounted.current) return;
      pending.current = null; setRefresh(n => n + 1);
    } catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { if (mounted.current) setBusy(false); }
  }
  const criteria = [...(result?.criteria ?? [])].sort((a, b) => Number(b.weight) - Number(a.weight));
  return <div className="space-y-4" aria-label="Resume matching detail">
    <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl bg-slate-50/80 px-4 py-3 ring-1 ring-inset ring-slate-200/60 dark:bg-white/[0.04] dark:ring-white/10">
      <div role="status" aria-live="polite" className="min-w-0 text-sm">
        {job ? <span className="flex flex-wrap items-center gap-2">
          <Badge tone={jobTone[job.status] ?? "neutral"} dot>{jobLabel[job.status] ?? job.status}</Badge>
          <span className="text-xs text-slate-500 dark:text-slate-400">Attempt {job.attempts}/{job.max_attempts}{result && ` · Resume v${result.document_version} · ${formatDateTime(result.created_at)}`}</span>
        </span> : <span className="text-xs text-slate-500">{history ? "No matching request yet." : error ? "Matching history is unavailable." : "Loading matching history…"}</span>}
        {job?.failure_reason && <p className="mt-1.5 text-xs leading-5 text-red-700 dark:text-red-300">{job.failure_reason}. Any saved result below belongs to an earlier successful request.</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={buttonClass({ variant: "ghost", size: "sm" })} onClick={() => setRefresh(n => n + 1)}><RefreshCw aria-hidden />Refresh</button>
        <button type="button" className={buttonClass({ variant: "secondary", size: "sm" })} disabled={!enabled || !history || busy || running} onClick={() => void match()}>{busy || running ? <Spinner /> : <Calculator aria-hidden />}Reassess matching</button>
      </div>
    </div>
    {error && <Alert>{error}</Alert>}
    {!enabled && <Alert tone="info">This resume is read-only. Existing matching history remains available.</Alert>}
    {history && !result && <p className="text-sm text-slate-500">No saved matching result yet.</p>}
    {result && <>
      {(result.superseded || result.superseded_at_completion) && <Alert tone="warning">Newer resume or extraction inputs exist. This saved result is historical.</Alert>}
      {result.status === "partial" && <Alert tone="info">This older result has unrated criteria ({result.unresolved_weight}% of the weight), so no final score is shown. Reassess matching to rate every criterion (missing evidence now rates 0 / 4).</Alert>}
      {criteria.map(c => <article key={c.criterion_id} id={`criterion-${c.criterion_id}`} className="scroll-mt-24 rounded-2xl border border-slate-200/80 bg-white/70 p-5 dark:border-white/10 dark:bg-white/[0.03]">
        <div className="flex items-start justify-between gap-4">
          <div className="min-w-0 flex-1"><h5 className="text-base font-semibold tracking-tight">{c.name}</h5><p className="mt-1 text-sm leading-6 text-slate-500 dark:text-slate-400">{c.description}</p></div>
          <Badge className="shrink-0" tone={c.rating === null || c.rating === 0 ? "warning" : "success"}>{c.rating === null ? "Not rated" : `Rating ${c.rating} / 4`}</Badge>
        </div>
        <p className="mt-4 text-sm leading-7 text-slate-700 dark:text-slate-600"><EmphasizedText text={c.explanation}/></p>
        <p className="mt-4 inline-flex rounded-lg bg-slate-50 px-3 py-1.5 text-sm font-medium tabular-nums ring-1 ring-inset ring-slate-200/70 dark:bg-white/5 dark:ring-white/10">{c.points === null ? `${c.weight}% weight · not rated` : `${c.weight} × ${c.rating} ÷ 4 = ${c.points} points`}</p>
        <details className="group mt-4 text-sm"><summary className="inline-flex cursor-pointer list-none items-center gap-1 font-medium text-slate-600 hover:text-brand-600 dark:text-slate-500 [&::-webkit-details-marker]:hidden"><ChevronRight aria-hidden className="size-4 transition-transform group-open:rotate-90" />Approved rating anchors</summary>
          <ul className="mt-3 space-y-2 leading-6">{[...c.anchors, ...(c.rating !== null && !Number.isInteger(c.rating) ? [{ rating: c.rating, description: halfStepText(c.rating) }] : [])].sort((a, b) => a.rating - b.rating).map(a => <li key={a.rating} className={cn(a.rating === c.rating ? "font-semibold text-brand-700 dark:text-[#cfc6ff]" : "text-slate-500 dark:text-slate-400")}>{a.rating}: {a.description}</li>)}</ul>
        </details>
        {c.citations.length > 0 && <CitedEvidence className="mt-5 border-t border-slate-200/70 pt-4 dark:border-white/10" count={c.citations.length} preview={c.citations[0].quote}>{c.citations.map((cite, i) => { const source = result.sources.find(s => s.source_id === cite.source_id); return <Citation key={i} evidenceId={cite.evidence_id} location={source?.location} quote={cite.quote} sourceText={source?.text} />; })}</CitedEvidence>}
      </article>)}
      <p className="text-xs leading-5 text-slate-500 dark:text-slate-400">Citations confirm source support, not semantic accuracy or truth. Review the separate Quality check findings before making a human decision.</p>
    </>}
  </div>;
}
