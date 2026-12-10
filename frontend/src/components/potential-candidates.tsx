"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { motion, useReducedMotion } from "motion/react";
import { AlertCircle, ArrowDownWideNarrow, ChevronDown, CircleDashed, FileSearch, History, RefreshCw, ShieldAlert, UsersRound } from "lucide-react";
import { adminRequest } from "@/lib/admin-api";
import { formatDateTime } from "@/lib/datetime";
import { Alert, Badge, Skeleton } from "@/components/ui/feedback";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { EmptyPanel, PanelHeader } from "@/components/ui/panel";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { AttachmentCards } from "@/components/assistant/attachment-cards";
import type { Attachment } from "@/components/assistant/contracts";

type Category = "strong_potential" | "potential_fit" | "limited_fit";
type Run = { candidate_limit: number; id: number; configuration_id: number; trigger: string; status: string; phase: string; stale: boolean; created_at: string; failure_reason: string | null };
type Citation = { evidence_id: number; source_id: number; quote: string };
type Criterion = { criterion_id: number; name: string; weight: string; rating: number; points: string | null; explanation: string; citations: Citation[] };
type Result = { id: number; candidate_id: number; application_id: number; document_id: number; document_version: number | null; extraction_id: number; status: string; stale: boolean; category: Category | null; category_label: string | null; failure_reason: string | null; attachments: Attachment[];
  data: { summary: string; calculation: { earned_points: string; final_total: string | null; assessed_weight: string; unresolved_weight: string; criteria: Criterion[] }; gaps: { criterion_id: number; name: string; explanation: string }[]; citations: Citation[] } | null };
type Detail = Run & { items: Result[]; progress: { total: number; completed: number; succeeded: number; failed: number; unavailable: number }; notice: string };
const labels: Record<Category, string> = { strong_potential: "Strong potential", potential_fit: "Potential fit", limited_fit: "Limited fit" };
const tones = { strong_potential: "success", potential_fit: "brand", limited_fit: "neutral" } as const;

export function PotentialCandidates({ vacancyId, configurationId, approved }: { vacancyId: number; configurationId: number; approved: boolean }) {
  const [runs, setRuns] = useState<Run[]>([]);
  const [selected, setSelected] = useState<number | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [category, setCategory] = useState<Category | "all">("all");
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [cursor, setCursor] = useState<number | null>(null);
  const key = useRef<string | null>(null);
  const paginated = useRef(false);
  const reduced = useReducedMotion();
  const base = `/staff/vacancies/${vacancyId}/discovery-runs`;
  const load = useCallback(async (signal?: AbortSignal) => {
    try {
      const history = await adminRequest<{ items: Run[]; next_before: number | null }>(`${base}?configuration_id=${configurationId}`);
      if (signal?.aborted) return;
      setRuns(previous => [...history.items, ...previous.filter(row => !history.items.some(current => current.id === row.id))]);
      if (!paginated.current) setCursor(history.next_before);
      const id = selected ?? history.items[0]?.id;
      if (id) {
        const saved = await adminRequest<Detail>(`${base}/${id}`);
        if (signal?.aborted) return;
        setDetail(saved);
        setRuns(previous => previous.map(row => row.id === saved.id
          ? { ...row, status: saved.status, phase: saved.phase, stale: saved.stale } : row));
      } else setDetail(null);
      setError("");
    } catch (e) { if (!signal?.aborted) setError(e instanceof Error ? e.message : "Unable to load potential candidates."); }
    finally { if (!signal?.aborted) setLoading(false); }
  }, [base, configurationId, selected]);
  useEffect(() => {
    if (!approved) return;
    const controller = new AbortController();
    const timer = setTimeout(() => void load(controller.signal), 0);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [approved, load]);
  useEffect(() => {
    if (detail?.status !== "running" && detail?.status !== "queued") return;
    const controller = new AbortController();
    const timer = setInterval(() => void load(controller.signal), 3500);
    return () => { controller.abort(); clearInterval(timer); };
  }, [detail?.status, load]);
  async function refresh() {
    if (refreshing) return;
    setRefreshing(true); setError("");
    key.current ??= crypto.randomUUID();
    try {
      const result = await adminRequest<{ id: number }>(base, "POST", { configuration_id: configurationId }, { "Idempotency-Key": key.current });
      key.current = null; setSelected(result.id);
      setDetail(await adminRequest<Detail>(`${base}/${result.id}`));
      const history = await adminRequest<{ items: Run[]; next_before: number | null }>(`${base}?configuration_id=${configurationId}`);
      paginated.current = false; setRuns(history.items); setCursor(history.next_before);
    } catch (e) { setError(e instanceof Error ? e.message : "Unable to refresh recommendations."); }
    finally { setRefreshing(false); }
  }
  async function older() {
    if (!cursor) return;
    try {
      const response = await adminRequest<{ items: Run[]; next_before: number | null }>(`${base}?configuration_id=${configurationId}&before_id=${cursor}`);
      setRuns(previous => [...previous, ...response.items.filter(row => !previous.some(old => old.id === row.id))]);
      paginated.current = true; setCursor(response.next_before);
    } catch (e) { setError(e instanceof Error ? e.message : "Unable to load history."); }
  }
  const active = detail?.status === "running" || detail?.status === "queued" || runs.some(run => run.status === "running" || run.status === "queued");
  const items = detail?.items.filter(item => category === "all" || item.category === category) ?? [];
  const progress = detail?.progress;
  const percent = progress?.total ? Math.round(progress.completed / progress.total * 100) : detail?.status === "ready" ? 100 : 0;
  const status = detail?.status === "ready" ? ["success", "Completed"] as const : detail?.status === "failed" ? ["warning", "Retrieval failed"] as const : ["brand", "In progress"] as const;
  const filters: [Category | "all", string][] = [["all", "All results"], ...Object.entries(labels) as [Category, string][]];

  if (!approved) return <EmptyPanel icon={UsersRound} title="Not available yet" body="Potential candidates are available after this configuration is approved." />;
  return <div className={cn(cardClass, "p-5 sm:p-7")}>
    <PanelHeader eyebrow="Historical talent" title="Potential candidates"
      body="Provisional evidence matches to this approved scorecard. These people have not applied to this role, so their interest, availability and eligibility are unconfirmed."
      aside={<button disabled={refreshing || active} onClick={() => void refresh()} className={buttonClass({ variant: "primary", size: "sm" })}><RefreshCw aria-hidden className={cn("size-4", refreshing && "animate-spin motion-reduce:animate-none")} />{refreshing ? "Queueing…" : "Refresh recommendations"}</button>} />

    <div className="mt-6 space-y-4">
      {error && <Alert action={<button onClick={() => void load()} className="underline">Retry loading</button>}>{error}</Alert>}
      {loading && <div role="status" aria-label="Loading discovery history"><Skeleton className="h-24 w-full rounded-2xl" /></div>}

      {detail && <section aria-label="Discovery run" className="rounded-2xl border border-slate-200/70 bg-white/50 p-5 dark:bg-white/[0.02]">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex min-w-0 flex-wrap items-center gap-2.5">
            <Badge tone={status[0]} dot>{status[1]}</Badge>
            {runs.length > 0 && <label className="relative inline-flex min-w-0 items-center">
              <span className="sr-only">Discovery run history</span>
              <History aria-hidden className="pointer-events-none absolute left-3 z-10 size-4 text-slate-400" />
              <select value={selected ?? runs[0]?.id ?? ""} onChange={event => setSelected(Number(event.target.value))} className="h-9 max-w-full rounded-full border border-slate-200 bg-surface pl-9 text-sm text-slate-800 transition hover:border-slate-300">
                {runs.map(run => <option key={run.id} value={run.id}>Run {run.id} · {formatDateTime(run.created_at)} · {run.status}</option>)}
              </select>
            </label>}
            {cursor && <button onClick={() => void older()} className={buttonClass({ variant: "ghost", size: "sm" })}>Older runs</button>}
          </div>
          <p className="text-sm tabular-nums text-slate-500"><span className="font-semibold text-slate-800">{progress?.completed ?? 0}</span> / {progress?.total ?? 0} evaluated</p>
        </div>
        <div role="progressbar" aria-label="Candidate evaluation progress" aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} className="mt-4 h-1.5 overflow-hidden rounded-full bg-slate-100 dark:bg-white/10"><motion.div animate={{ width: `${percent}%` }} transition={{ duration: reduced ? 0 : 0.4 }} className="h-full rounded-full bg-emerald-500" /></div>
        <dl className="mt-3 flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-500">
          <div className="flex gap-1"><dt>Limit</dt><dd className="font-medium text-slate-700">{detail.candidate_limit} candidates</dd></div>
          <div className="flex gap-1"><dt>Failed</dt><dd className="font-medium tabular-nums text-slate-700">{progress?.failed ?? 0}</dd></div>
          <div className="flex gap-1"><dt>Unavailable</dt><dd className="font-medium tabular-nums text-slate-700">{progress?.unavailable ?? 0}</dd></div>
        </dl>
        {(detail.stale || detail.failure_reason) && <div className="mt-4 space-y-2">
          {detail.stale && <Alert>This run uses an older approved scorecard. Refresh against the latest approved configuration before relying on the results.</Alert>}
          {detail.failure_reason && <Alert>{detail.failure_reason}</Alert>}
        </div>}
      </section>}

      {!loading && !detail && !error && <div className="rounded-2xl border border-dashed border-slate-200 px-6 py-12 text-center">
        <span aria-hidden className="mx-auto grid size-12 place-items-center rounded-2xl bg-slate-100 text-slate-500 dark:bg-white/5"><FileSearch className="size-5" /></span>
        <p className="mt-4 font-semibold">No saved discovery run for your account</p>
        <p className="mx-auto mt-1.5 max-w-lg text-sm leading-6 text-slate-500">New approvals queue discovery for the approving staff member. Refresh recommendations to search your authorised historical records. Reloading this page does not run AI.</p>
      </div>}
    </div>

    {detail && <>
      <div className="mt-6 flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Filter by category">
          {filters.map(([value, label]) => <button key={value} type="button" aria-pressed={category === value} onClick={() => setCategory(value)}
            className={cn("rounded-full px-3 py-1.5 text-xs font-medium ring-1 ring-inset transition", category === value ? "bg-brand-600 text-white ring-brand-600 dark:bg-brand-400/25 dark:ring-brand-400/40" : "bg-surface text-slate-600 ring-slate-200 hover:ring-slate-300")}>{label}</button>)}
        </div>
        <p className="flex items-center gap-1.5 text-xs text-slate-500"><ArrowDownWideNarrow aria-hidden className="size-4" />Fresh scores, highest first</p>
      </div>

      <ol aria-live="polite" className="mt-5 space-y-3">{items.map((item, index) => <motion.li key={item.id} initial={reduced ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, delay: Math.min(index * 0.035, 0.25) }}
        className={cn("rounded-2xl border bg-white/50 dark:bg-white/[0.02]", item.stale ? "border-amber-200 dark:border-amber-400/30" : "border-slate-200/70")}>
        <div className="flex gap-4 p-5">
          <span aria-hidden className="w-7 shrink-0 text-xl font-semibold leading-7 tracking-tight text-brand-300 tabular-nums dark:text-brand-400/60">{String(index + 1).padStart(2, "0")}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">Historical candidate</p>
                <h3 className="mt-1.5 text-[17px] font-semibold leading-7">Candidate #{item.candidate_id}</h3>
                <p className="mt-0.5 text-xs text-slate-500">Source application #{item.application_id} · Résumé v{item.document_version ?? "—"} · Extraction #{item.extraction_id}</p>
              </div>
              <div className="text-right">
                {item.category ? <Badge tone={tones[item.category]}>{item.category_label}</Badge>
                  : <Badge tone={item.status === "pending" ? "brand" : "warning"}>{item.status === "pending" ? "Awaiting evaluation" : item.status === "unavailable" ? "Unavailable" : "Evaluation failed"}</Badge>}
                {item.data && <p className="mt-2 text-2xl font-semibold tabular-nums tracking-tight">{item.data.calculation.earned_points}<span className="ml-1 text-sm font-normal text-slate-400">/100</span></p>}
                {item.data && <p className="text-[11px] uppercase tracking-[0.14em] text-slate-400">Provisional</p>}
              </div>
            </div>
            {item.stale && <p className="mt-3 flex items-center gap-2 text-sm font-medium text-amber-700 dark:text-amber-300"><AlertCircle aria-hidden className="size-4 shrink-0" />Inputs changed. This is a historical result and is excluded from the fresh ranking.</p>}
            {item.data ? <>
              <p className="mt-3 max-w-4xl break-words text-sm leading-6 text-slate-600"><EmphasizedText text={item.data.summary} /></p>
              <p className="mt-3 flex flex-wrap gap-1.5 text-xs">
                <span className="rounded-full border border-slate-200 px-2.5 py-0.5 text-slate-500">Assessed <strong className="font-semibold text-slate-700">{item.data.calculation.assessed_weight}%</strong></span>
                <span className="rounded-full border border-slate-200 px-2.5 py-0.5 text-slate-500">Unresolved <strong className="font-semibold text-slate-700">{item.data.calculation.unresolved_weight}%</strong></span>
                {item.data.calculation.final_total === null && <span className="rounded-full border border-amber-200 px-2.5 py-0.5 text-amber-800 dark:border-amber-400/30 dark:text-amber-300">Partial evidence coverage</span>}
              </p>
              {item.data.gaps.length > 0 && <div className="mt-4 flex gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-sm leading-6 text-amber-900 dark:border-amber-400/20 dark:bg-amber-400/10 dark:text-amber-300">
                <ShieldAlert aria-hidden className="mt-0.5 size-4 shrink-0" />
                <div className="min-w-0"><p className="font-semibold">Evidence gaps ({item.data.gaps.length})</p><ul className="mt-1 space-y-1">{item.data.gaps.map(gap => <li key={gap.criterion_id}><span className="font-medium">{gap.name}:</span> <EmphasizedText text={gap.explanation} /></li>)}</ul></div>
              </div>}
              <details className="group/d mt-4">
                <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900 [&::-webkit-details-marker]:hidden">Ratings and cited evidence<ChevronDown aria-hidden className="size-4 transition-transform group-open/d:rotate-180" /></summary>
                <ol className="mt-3 space-y-3 rounded-xl bg-slate-50/80 p-4 dark:bg-white/[0.03]">{item.data.calculation.criteria.map(criterion => <li key={criterion.criterion_id}>
                  <div className="flex flex-wrap items-baseline justify-between gap-2"><p className="text-sm font-semibold text-slate-800">{criterion.name}</p><p className="text-xs tabular-nums text-slate-500">{criterion.rating}/4 · {criterion.points ?? "Unresolved"} points</p></div>
                  <p className="mt-1 text-sm leading-6 text-slate-600"><EmphasizedText text={criterion.explanation} /></p>
                  {criterion.citations.map((cite, n) => <blockquote key={n} className="mt-2 border-l-2 border-brand-200 pl-3 text-xs leading-6 text-slate-500">“{cite.quote}”<footer className="text-slate-400">Evidence #{cite.evidence_id} · Source #{cite.source_id}</footer></blockquote>)}
                </li>)}</ol>
              </details>
            </> : <p className="mt-3 flex items-center gap-2 text-sm text-slate-500"><CircleDashed aria-hidden className="size-4 shrink-0" />{item.failure_reason ?? "This candidate is queued for evidence evaluation. No score or fit label is available yet."}</p>}
            {item.attachments.length > 0 && <AttachmentCards attachments={item.attachments} />}
          </div>
        </div>
      </motion.li>)}</ol>
      {items.length === 0 && <p className="mt-5 rounded-2xl border border-dashed border-slate-200 p-8 text-center text-sm text-slate-500">{active ? "Retrieving authorised historical evidence…" : "No visible candidates match this filter. Unindexed or inaccessible records are not included."}</p>}
    </>}
  </div>;
}
