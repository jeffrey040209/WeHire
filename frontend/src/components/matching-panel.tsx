"use client";

import { useEffect, useRef, useState } from "react";
import { Calculator, ChevronRight, Quote, RefreshCw } from "lucide-react";
import { Citation, SectionLabel } from "@/components/ui/evidence";
import { adminRequest as request } from "@/lib/admin-api";
import { formatDateTime } from "@/lib/datetime";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, inputClass } from "@/components/ui/styles";

type Criterion = { criterion_id: number; name: string; description: string; weight: string; anchors: { rating: number; description: string }[]; state: "assessed" | "unknown"; rating: number | null; explanation: string; points: string | null; citations: { evidence_id: number; source_id: number; quote: string }[] };
type Result = { id: number; job_id: number; configuration_id: number; document_version: number; extraction_id: number; created_at: string; status: "complete" | "partial"; earned_points: string; assessed_weight: string; unresolved_weight: string; final_total: string | null; superseded: boolean; superseded_at_completion: boolean; criteria: Criterion[]; sources: { source_id: number; location: string; text: string }[] };
type Job = { id: number; status: string; attempts: number; max_attempts: number; failure_reason: string | null; llm_usage: { reported_totals: { total_tokens: number | null } } };
type History = { jobs: Job[]; items: Result[] };

export function MatchingPanel({ applicationId, documentId, extractionId, enabled }: { applicationId: number; documentId: number; extractionId: number; enabled: boolean }) {
  const base = `/staff/applications/${applicationId}/resumes/${documentId}`;
  const [history, setHistory] = useState<History | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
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
  const result = history?.items.find(r => r.id === selected) ?? history?.items[0];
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
  return <section className={`${cardClass} space-y-5 p-5 sm:p-6`} aria-label="Resume matching">
    <div className="flex flex-wrap items-start justify-between gap-4"><div><h3 className="flex items-center gap-2 text-xl font-semibold"><Calculator aria-hidden className="size-5" />Resume matching</h3><p className="mt-2 max-w-xl text-sm leading-6 text-slate-500">Compare extraction {extractionId} with the application’s pinned scorecard. Eligibility and DISC stay separate. Results require human review.</p></div><button type="button" className={buttonClass()} disabled={!enabled || !history || busy || running} onClick={() => void match()}>{busy || running ? <Spinner /> : <Calculator aria-hidden />}Reassess matching</button></div>
    <button type="button" className={buttonClass({ variant: "ghost", size: "sm" })} onClick={() => setRefresh(n => n + 1)}><RefreshCw aria-hidden />Refresh matching</button>
    {error && <Alert>{error}</Alert>}
    {!enabled && <Alert tone="info">This resume is read-only. Existing matching history remains available.</Alert>}
    {history?.jobs[0] && <div role="status" aria-live="polite" className="rounded-xl bg-slate-50 p-4 text-sm"><strong>Request {history.jobs[0].id} · {history.jobs[0].status}</strong><p className="mt-1 text-slate-500">Attempt {history.jobs[0].attempts}/{history.jobs[0].max_attempts} · Reported tokens: {history.jobs[0].llm_usage.reported_totals.total_tokens ?? "Not reported"}</p>{history.jobs[0].failure_reason && <p className="mt-2 text-red-700">{history.jobs[0].failure_reason}. Any saved result below belongs to an earlier successful request.</p>}</div>}
    {history && !result && <p className="text-sm text-slate-500">No saved matching result yet.</p>}
    {result && <><label className="block font-medium">Matching result history<select className={`${inputClass} mt-2 h-12`} value={result.id} onChange={e => setSelected(Number(e.target.value))}>{history?.items.map(r => <option key={r.id} value={r.id}>Request {r.job_id} · extraction {r.extraction_id} · {formatDateTime(r.created_at)}</option>)}</select></label>
      {(result.superseded || result.superseded_at_completion) && <Alert tone="warning">Newer resume or extraction inputs exist. This saved result is historical.</Alert>}
      <div className={`grid gap-3 ${result.status === "partial" ? "sm:grid-cols-3" : "sm:grid-cols-2"}`}><Metric label={result.status === "complete" ? "Final rubric points / 100" : "Partial earned points"} value={result.final_total ?? result.earned_points} /><Metric label="Rated weight" value={`${result.assessed_weight}%`} />{result.status === "partial" && <Metric label="Unrated weight" value={`${result.unresolved_weight}%`} />}</div>
      {result.status === "partial" && <Alert tone="info">This older result has unrated criteria, so no final score is shown. Refresh matching to rate every criterion (missing evidence now rates 0 / 4).</Alert>}
      <p className="text-xs text-slate-500">Configuration {result.configuration_id} · resume version {result.document_version} · extraction {result.extraction_id}. These are rubric points, not a hiring probability.</p>
      {result.criteria.map(c => <article key={c.criterion_id} className="rounded-2xl border border-slate-200 p-5"><div className="flex flex-wrap items-center justify-between gap-3"><h4 className="text-lg font-semibold">{c.name}</h4><Badge tone={c.rating === null || c.rating === 0 ? "warning" : "success"}>{c.rating === null ? "Not rated" : `Rating ${c.rating} / 4`}</Badge></div><p className="mt-1.5 text-sm leading-6 text-slate-500">{c.description}</p><p className="mt-4 text-sm leading-7 text-slate-700">{c.explanation}</p><p className="mt-4 inline-flex rounded-lg bg-slate-50 px-3 py-1.5 text-sm font-medium tabular-nums ring-1 ring-inset ring-slate-200/70">{c.points === null ? `${c.weight}% weight · not rated` : `${c.weight} × ${c.rating} ÷ 4 = ${c.points} points`}</p><details className="group mt-4 text-sm"><summary className="inline-flex cursor-pointer list-none items-center gap-1 font-medium text-slate-600 hover:text-brand-600 [&::-webkit-details-marker]:hidden"><ChevronRight aria-hidden className="size-4 transition-transform group-open:rotate-90" />Approved rating anchors</summary><ul className="mt-3 space-y-2 leading-6">{c.anchors.map(a => <li key={a.rating} className={a.rating === c.rating ? "font-semibold text-brand-700" : "text-slate-500"}>{a.rating}: {a.description}</li>)}</ul></details>{c.citations.length > 0 && <div className="mt-5 space-y-2.5 border-t border-slate-200/70 pt-4"><SectionLabel icon={<Quote />} count={c.citations.length}>Cited evidence</SectionLabel>{c.citations.map((cite, i) => { const source = result.sources.find(s => s.source_id === cite.source_id); return <Citation key={i} evidenceId={cite.evidence_id} location={source?.location} quote={cite.quote} sourceText={source?.text} />; })}</div>}</article>)}
      <p className="text-xs leading-5 text-slate-500">Citations confirm source support, not semantic accuracy or truth. Review the separate Quality check findings before making a human decision.</p>
    </>}
  </section>;
}
function Metric({ label, value }: { label: string; value: string }) { return <div className="rounded-2xl bg-brand-50 p-4"><p className="text-xs font-medium text-slate-500">{label}</p><p className="mt-2 text-2xl font-semibold">{value}</p></div>; }
