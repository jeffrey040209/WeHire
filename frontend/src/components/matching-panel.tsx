"use client";

import { useEffect, useRef, useState } from "react";
import { Calculator, ChevronDown, ChevronRight, RefreshCw } from "lucide-react";
import { CitedEvidence, Citation } from "@/components/ui/evidence";
import { adminRequest as request } from "@/lib/admin-api";
import { halfStepText } from "@/lib/vacancies";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";

const MATCHING_OPEN_KEY = "wehire:matching-open";

type Criterion = { criterion_id: number; name: string; description: string; weight: string; anchors: { rating: number; description: string }[]; state: "assessed" | "unknown"; rating: number | null; explanation: string; points: string | null; citations: { evidence_id: number; source_id: number; quote: string }[] };
type Result = { id: number; job_id: number; configuration_id: number; document_version: number; extraction_id: number; created_at: string; status: "complete" | "partial"; earned_points: string; assessed_weight: string; unresolved_weight: string; final_total: string | null; superseded: boolean; superseded_at_completion: boolean; criteria: Criterion[]; sources: { source_id: number; location: string; text: string }[] };
type Job = { id: number; status: string; attempts: number; max_attempts: number; failure_reason: string | null; llm_usage: { reported_totals: { total_tokens: number | null } } };
type History = { jobs: Job[]; items: Result[] };

export function MatchingPanel({ applicationId, documentId, extractionId, enabled }: { applicationId: number; documentId: number; extractionId: number; enabled: boolean }) {
  const base = `/staff/applications/${applicationId}/resumes/${documentId}`;
  const [history, setHistory] = useState<History | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Open by default; the reviewer's choice is remembered like the evidence section.
  const [open, setOpen] = useState(() => { try { return localStorage.getItem(MATCHING_OPEN_KEY) !== "0"; } catch { return true; } });
  function toggle() { setOpen(value => { try { localStorage.setItem(MATCHING_OPEN_KEY, value ? "0" : "1"); } catch { /* storage unavailable */ } return !value; }); }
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
  const summary = running ? "Matching in progress…" : !history ? "Loading…" : !result ? "No saved result yet"
    : result.status === "complete" ? `${result.final_total ?? result.earned_points} / 100 rubric points` : `${result.earned_points} partial points`;
  return <section className={cn(cardClass, "p-5 sm:p-6", open && "space-y-5")} aria-label="Resume matching">
    <div className="flex flex-wrap items-center justify-between gap-4">
      <h3 className="min-w-0 flex-1 basis-56"><button type="button" aria-expanded={open} aria-controls="matching-body" onClick={toggle} className="group -m-2 flex w-full items-center gap-3 rounded-2xl p-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400">
        <Calculator aria-hidden className="size-5 shrink-0" />
        <span className="min-w-0">
          <span className="block text-xl font-semibold">Resume matching</span>
          {!open && <span className="mt-0.5 block truncate text-sm font-normal text-slate-500">{summary}</span>}
        </span>
        <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-slate-400 transition-transform duration-200 group-hover:text-slate-600", open && "rotate-180 text-brand-500")} />
      </button></h3>
      <button type="button" className={buttonClass()} disabled={!enabled || !history || busy || running} onClick={() => void match()}>{busy || running ? <Spinner /> : <Calculator aria-hidden />}Reassess matching</button>
    </div>
    {open && <div id="matching-body" className="space-y-5">
    <button type="button" className={buttonClass({ variant: "ghost", size: "sm" })} onClick={() => setRefresh(n => n + 1)}><RefreshCw aria-hidden />Refresh matching</button>
    {error && <Alert>{error}</Alert>}
    {!enabled && <Alert tone="info">This resume is read-only. Existing matching history remains available.</Alert>}
    {history?.jobs[0] && <div role="status" aria-live="polite" className="rounded-xl bg-slate-50 p-4 text-sm"><strong>Matching {history.jobs[0].status}</strong><p className="mt-1 text-slate-500">Attempt {history.jobs[0].attempts}/{history.jobs[0].max_attempts}</p>{history.jobs[0].failure_reason && <p className="mt-2 text-red-700">{history.jobs[0].failure_reason}. Any saved result below belongs to an earlier successful request.</p>}</div>}
    {history && !result && <p className="text-sm text-slate-500">No saved matching result yet.</p>}
    {result && <>
      {(result.superseded || result.superseded_at_completion) && <Alert tone="warning">Newer resume or extraction inputs exist. This saved result is historical.</Alert>}
      <div className={`grid gap-3 ${result.status === "partial" ? "sm:grid-cols-3" : "sm:grid-cols-2"}`}><Metric label={result.status === "complete" ? "Final rubric points / 100" : "Partial earned points"} value={result.final_total ?? result.earned_points} /><Metric label="Rated weight" value={`${result.assessed_weight}%`} />{result.status === "partial" && <Metric label="Unrated weight" value={`${result.unresolved_weight}%`} />}</div>
      {result.status === "partial" && <Alert tone="info">This older result has unrated criteria, so no final score is shown. Refresh matching to rate every criterion (missing evidence now rates 0 / 4).</Alert>}
      <p className="text-xs text-slate-500">Based on resume version {result.document_version}. These are rubric points, not a hiring probability.</p>
      {result.criteria.map(c => <article key={c.criterion_id} className="rounded-2xl border border-slate-200 p-5"><div className="flex flex-wrap items-center justify-between gap-3"><h4 className="text-lg font-semibold">{c.name}</h4><Badge tone={c.rating === null || c.rating === 0 ? "warning" : "success"}>{c.rating === null ? "Not rated" : `Rating ${c.rating} / 4`}</Badge></div><p className="mt-1.5 text-sm leading-6 text-slate-500">{c.description}</p><p className="mt-4 text-sm leading-7 text-slate-700">{c.explanation}</p><p className="mt-4 inline-flex rounded-lg bg-slate-50 px-3 py-1.5 text-sm font-medium tabular-nums ring-1 ring-inset ring-slate-200/70">{c.points === null ? `${c.weight}% weight · not rated` : `${c.weight} × ${c.rating} ÷ 4 = ${c.points} points`}</p><details className="group mt-4 text-sm"><summary className="inline-flex cursor-pointer list-none items-center gap-1 font-medium text-slate-600 hover:text-brand-600 [&::-webkit-details-marker]:hidden"><ChevronRight aria-hidden className="size-4 transition-transform group-open:rotate-90" />Approved rating anchors</summary><ul className="mt-3 space-y-2 leading-6">{[...c.anchors, ...(c.rating !== null && !Number.isInteger(c.rating) ? [{ rating: c.rating, description: halfStepText(c.rating) }] : [])].sort((a, b) => a.rating - b.rating).map(a => <li key={a.rating} className={a.rating === c.rating ? "font-semibold text-brand-700" : "text-slate-500"}>{a.rating}: {a.description}</li>)}</ul></details>{c.citations.length > 0 && <CitedEvidence className="mt-5 border-t border-slate-200/70 pt-4" count={c.citations.length} preview={c.citations[0].quote}>{c.citations.map((cite, i) => { const source = result.sources.find(s => s.source_id === cite.source_id); return <Citation key={i} evidenceId={cite.evidence_id} location={source?.location} quote={cite.quote} sourceText={source?.text} />; })}</CitedEvidence>}</article>)}
      <p className="text-xs leading-5 text-slate-500">Citations confirm source support, not semantic accuracy or truth. Review the separate Quality check findings before making a human decision.</p>
    </>}
    </div>}
    {!open && error && <Alert className="mt-4">{error}</Alert>}
  </section>;
}
function Metric({ label, value }: { label: string; value: string }) { return <div className="rounded-2xl bg-brand-50 p-4"><p className="text-xs font-medium text-slate-500">{label}</p><p className="mt-2 text-2xl font-semibold">{value}</p></div>; }
