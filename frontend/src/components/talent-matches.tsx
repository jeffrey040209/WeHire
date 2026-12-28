"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { CircleAlert, CircleDashed, RefreshCw } from "lucide-react";
import { adminRequest } from "@/lib/admin-api";
import { Spinner } from "@/components/ui/feedback";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { buttonClass, cn } from "@/components/ui/styles";
import { muted } from "@/components/candidate-profile";
import type { Attachment } from "@/components/assistant/contracts";

/** Matching people in the talent pool to a vacancy's approved scorecard (the discovery runs). */

export type Fit = "strong_potential" | "potential_fit" | "limited_fit";
export type Matchable = { vacancy_id: number; title: string; configuration_id: number; version: number; external: boolean; latest_run: MatchRun | null };
type MatchRun = { id: number; configuration_id: number; status: string; phase: string; stale: boolean; created_at: string; failure_reason: string | null };
type Citation = { evidence_id: number; source_id: number; quote: string };
type Criterion = { criterion_id: number; name: string; weight: string; rating: number | null; points: string | null; explanation: string; citations: Citation[] };
export type MatchItem = {
  id: number; person: string; name: string; uploaded: boolean; application_id: number; status: string; stale: boolean;
  category: Fit | null; failure_reason: string | null; attachments: Attachment[];
  data: { summary: string; calculation: { earned_points: string; criteria: Criterion[] }; gaps: { criterion_id: number; name: string; explanation: string }[] } | null;
};
/** pool: people a search can find now (read and indexed resumes); 0 means none are ready to match. */
export type MatchDetail = MatchRun & { items: MatchItem[]; progress: { total: number; completed: number }; pool: number };

export const FITS: Record<Fit, { label: string; pill: string; bar: string }> = {
  strong_potential: { label: "Strong potential", pill: "bg-[#e3f6ec] text-[#146c47] ring-[#b6e5cd] dark:bg-[#123828] dark:text-[#8be3b6] dark:ring-[#1f5a40]", bar: "bg-[#1e9a63]" },
  potential_fit: { label: "Potential fit", pill: "bg-[#efeaff] text-[#5532c9] ring-[#d9cffb] dark:bg-[#2c2350] dark:text-[#c9bcff] dark:ring-[#4a3c80]", bar: "bg-[#6d4ae0]" },
  limited_fit: { label: "Limited fit", pill: "bg-slate-100 text-slate-600 ring-slate-200 dark:bg-[#2a2338] dark:text-[#a99fc0] dark:ring-[#3a3150]", bar: "bg-slate-400" },
};
const pillBase = "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset";

export const matchApi = {
  vacancies: () => adminRequest<{ items: Matchable[]; enabled: boolean; pool: number }>("/staff/discovery-vacancies"),
};

/** "2026-12-28 17:20:00" -> "28/12/2026, 17:20". */
const stamp = (value: string) => `${value.slice(0, 10).split("-").reverse().join("/")}, ${value.slice(11, 16)}`;
const score = (item: MatchItem) => item.data ? Math.round(Number(item.data.calculation.earned_points)) : null;
/** A result whose fit can be relied on: scored, and the resume has not changed since. */
export const NOT_READY = "None of your resumes are ready to match yet. A resume joins the pool once it has been read and indexed for matching.";
export const scored = (item: MatchItem) => item.status === "succeeded" && !item.stale && item.category !== null;

export function FitPill({ item }: { item: MatchItem }) {
  if (scored(item)) {
    const style = FITS[item.category as Fit];
    return <span className={cn(pillBase, style.pill)}>{style.label}<span className="tabular-nums opacity-80">{score(item)}</span></span>;
  }
  if (item.status === "pending") return <span className={cn(pillBase, "bg-white text-slate-500 ring-slate-200 dark:bg-transparent dark:text-[#a99fc0] dark:ring-white/10")}><Spinner className="size-3" />Checking</span>;
  return <span title={item.stale ? "The resume changed after this match was made" : item.failure_reason ?? undefined}
    className={cn(pillBase, "bg-[#fff8e6] text-[#7a4a00] ring-[#f1dca6] dark:bg-[#33270f] dark:text-[#f3d58e] dark:ring-[#5a4518]")}>{item.stale ? "Resume changed" : "Not checked"}</span>;
}

/** The newest match run of the vacancy's approved scorecard, polled while it runs. Runs are shared by the vacancy's staff. */
export function useMatches(target: Matchable | null) {
  const vid = target?.vacancy_id, cid = target?.configuration_id;
  const [state, setState] = useState<{ cid: number; detail: MatchDetail | null } | null>(null);
  const [failure, setFailure] = useState<{ cid: number; message: string } | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const key = useRef<string | null>(null);
  const load = useCallback(async (signal?: AbortSignal) => {
    if (!vid || !cid) return;
    const base = `/staff/vacancies/${vid}/discovery-runs`;
    try {
      const history = await adminRequest<{ items: MatchRun[] }>(`${base}?configuration_id=${cid}`);
      const id = history.items[0]?.id;
      const detail = id ? await adminRequest<MatchDetail>(`${base}/${id}`) : null;
      if (!signal?.aborted) { setState({ cid, detail }); setFailure(null); }
    } catch (e) { if (!signal?.aborted) setFailure({ cid, message: e instanceof Error ? e.message : "Matches could not be loaded." }); }
  }, [vid, cid]);
  useEffect(() => {
    if (!cid) return;
    const controller = new AbortController();
    const timer = setTimeout(() => void load(controller.signal), 0);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [cid, load]);
  const current = state?.cid === cid ? state : null;
  const detail = current?.detail ?? null;
  const running = detail?.status === "queued" || detail?.status === "running";
  useEffect(() => {
    if (!running) return;
    const controller = new AbortController();
    const timer = setInterval(() => void load(controller.signal), 3500);
    return () => { controller.abort(); clearInterval(timer); };
  }, [running, load]);

  async function refresh() {
    if (!vid || !cid || refreshing) return;
    setRefreshing(true); setFailure(null);
    key.current ??= crypto.randomUUID();
    try {
      await adminRequest(`/staff/vacancies/${vid}/discovery-runs`, "POST", { configuration_id: cid }, { "Idempotency-Key": key.current });
      key.current = null;
      await load();
    } catch (e) { setFailure({ cid, message: e instanceof Error ? e.message : "Matching could not start." }); }
    finally { setRefreshing(false); }
  }
  const error = failure && failure.cid === cid ? failure.message : "";
  return { loading: Boolean(cid) && !current && !error, detail, running, error, refresh, refreshing };
}

/** The strip under the filters: fit chips, when and against what the matches were made, and the refresh button. */
export function MatchBar({ target, matches, fit, onFit, counts, total, pool }: {
  target: Matchable; matches: ReturnType<typeof useMatches>; fit: Fit | "all"; onFit: (fit: Fit | "all") => void;
  counts: Record<Fit, number>; total: number; pool: number | null;
}) {
  const { detail, running, loading, error, refresh, refreshing } = matches;
  const busy = running || refreshing;
  const button = <button type="button" disabled={busy || loading} onClick={() => void refresh()} className={buttonClass({ variant: detail ? "secondary" : "primary", size: "sm" })}>
    <RefreshCw data-button-icon aria-hidden className={cn(refreshing && "animate-spin motion-reduce:animate-none")} />{detail ? "Refresh matches" : "Find matches"}</button>;
  let status: ReactNode;
  if (loading) status = <span className={cn("flex items-center gap-2", muted)}><Spinner className="size-3.5" />Loading matches…</span>;
  else if (error) status = <span className="text-red-700 dark:text-red-300">{error}</span>;
  else if (!detail && pool === 0) status = <span className={muted}>None of your resumes are ready to match yet.</span>;
  else if (!detail) status = <span className={muted}>No one has been matched to {target.title} yet. Matching reads the resumes in your talent pool, so it takes a minute or two.</span>;
  else if (running) status = <span className={cn("flex items-center gap-2", muted)}><Spinner className="size-3.5" />Matching to the {target.title} scorecard… {detail.progress.completed} of {detail.progress.total || "–"} checked</span>;
  else if (detail.status === "failed") status = <span className="text-[#8a5300] dark:text-[#f3d58e]">Matching stopped: {detail.failure_reason ?? "please try again."}</span>;
  else status = detail.stale
    ? <span className="text-[#8a5300] dark:text-[#f3d58e]">Matched to an older {target.title} scorecard on {stamp(detail.created_at)}. Refresh to use the approved one.</span>
    : <span className={muted}>Matched to the approved {target.title} scorecard (v{target.version}) on {stamp(detail.created_at)}</span>;
  return <div className="flex flex-col gap-3 border-b border-slate-200/80 bg-[#faf8ff] px-5 py-3.5 lg:flex-row lg:items-center lg:justify-between dark:border-white/10 dark:bg-white/[0.02]">
    {detail && detail.items.length > 0 ? <div role="group" aria-label="Filter by fit" className="flex shrink-0 flex-wrap gap-1.5">
      {(["all", "strong_potential", "potential_fit", "limited_fit"] as const).map(key => {
        const active = fit === key;
        return <button key={key} type="button" aria-pressed={active} onClick={() => onFit(key)}
          className={cn("inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-[13px] transition", active ? "bg-[#1c171d] font-semibold text-white dark:bg-white dark:text-[#1c171d]" : "bg-white text-slate-600 ring-1 ring-slate-200 hover:text-slate-900 dark:bg-transparent dark:text-[#a99fc0] dark:ring-white/10 dark:hover:text-white")}>
          {key === "all" ? "All matches" : FITS[key].label}
          <span className={cn("tabular-nums text-xs", active ? "opacity-80" : "opacity-70")}>{key === "all" ? total : counts[key]}</span>
        </button>;
      })}
    </div> : <span />}
    <div className="flex min-w-0 flex-wrap items-center gap-3 text-xs lg:flex-nowrap lg:justify-end lg:text-right">{status}<span className="shrink-0">{button}</span></div>
  </div>;
}

/** Why the person matches: the summary, each scorecard criterion with its rating, explanation and the resume's words. */
export function WhyMatch({ item, title }: { item: MatchItem; title: string }) {
  const bar = item.category ? FITS[item.category].bar : "bg-slate-400";
  return <section aria-label={`Why this match for ${title}`} className="mb-6 rounded-3xl bg-[#faf8fd] p-5 ring-1 ring-[#e7e1f3] dark:bg-white/[0.03] dark:ring-white/10">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 flex-1">
        <p className="text-[12px] font-semibold text-[#5b3bd0] dark:text-[#c9bcff]">Why this match for {title}</p>
        {item.data ? <p className="mt-1 text-[15px] leading-6 text-slate-800 dark:text-[#ece8f3]"><EmphasizedText text={item.data.summary} /></p>
          : <p className={cn("mt-1 flex items-center gap-2 text-sm", muted)}><CircleDashed aria-hidden className="size-4 shrink-0" />{item.status === "pending" ? "This resume is still being checked against the scorecard." : item.failure_reason ?? "This resume could not be checked."}</p>}
      </div>
      <FitPill item={item} />
    </div>
    {item.stale && <p className="mt-3 text-[13px] text-[#8a5300] dark:text-[#f3d58e]">The resume changed after this match was made, so the fit may be out of date. Refresh matches to check it again.</p>}
    {item.data && <ul className="mt-5 space-y-4">{item.data.calculation.criteria.map(criterion => <li key={criterion.criterion_id}>
      <div className="flex items-baseline justify-between gap-3 text-[13.5px]">
        <span className="font-semibold text-slate-900 dark:text-white">{criterion.name} <span className={cn("font-normal", muted)}>· {Number(criterion.weight)}%</span></span>
        <span className="shrink-0 tabular-nums text-xs font-semibold text-slate-700 dark:text-[#ece8f3]">{criterion.rating != null ? `${criterion.rating} / 4` : "Not shown"}</span>
      </div>
      <div aria-hidden className="mt-1.5 flex gap-1">{[1, 2, 3, 4].map(n => <span key={n} className={cn("h-1.5 flex-1 rounded-full", criterion.rating != null && n <= criterion.rating ? bar : "bg-slate-200 dark:bg-white/10")} />)}</div>
      <p className={cn("mt-2 text-[13.5px] leading-6", muted)}><EmphasizedText text={criterion.explanation} /></p>
      {criterion.citations.slice(0, 2).map((cite, n) => <blockquote key={n} className="mt-1.5 border-l-[3px] border-[#d9cffb] pl-3 text-[13px] leading-6 text-[#5d5772] dark:border-[#a594ff]/40 dark:text-[#cfc6e6]">“{cite.quote}”</blockquote>)}
    </li>)}</ul>}
    {item.data && item.data.gaps.length > 0 && <div className="mt-5 rounded-2xl bg-[#fff8e6] px-4 py-3 text-[13px] leading-6 text-[#7a4a00] dark:bg-[#33270f] dark:text-[#f3d58e]">
      <p className="font-semibold">Not shown on the resume</p>
      <ul className="mt-1 space-y-1">{item.data.gaps.map(gap => <li key={gap.criterion_id}><span className="font-medium">{gap.name}:</span> <EmphasizedText text={gap.explanation} /></li>)}</ul>
    </div>}
    <p className={cn("mt-5 flex items-start gap-2 text-xs leading-5", muted)}><CircleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />A match is a lead for staff to review, not a screening result. Nothing is sent to the candidate, and their interest and availability are not known.</p>
  </section>;
}
