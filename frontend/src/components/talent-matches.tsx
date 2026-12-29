"use client";

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Check, CircleAlert, CircleDashed, RefreshCw } from "lucide-react";
import { adminRequest } from "@/lib/admin-api";
import { Spinner } from "@/components/ui/feedback";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { buttonClass, cn } from "@/components/ui/styles";
import { muted } from "@/components/candidate-profile";
import { Avatar } from "@/components/user-menu";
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

export const FITS: Record<Fit, { label: string; text: string; stroke: string; bar: string }> = {
  strong_potential: { label: "Strong potential", text: "text-[#146c47] dark:text-[#8be3b6]", stroke: "stroke-[#1e9a63] dark:stroke-[#4cc98f]", bar: "bg-[#1e9a63]" },
  potential_fit: { label: "Potential fit", text: "text-[#5532c9] dark:text-[#c9bcff]", stroke: "stroke-[#6d4ae0] dark:stroke-[#a594ff]", bar: "bg-[#6d4ae0]" },
  limited_fit: { label: "Limited fit", text: "text-slate-600 dark:text-[#a99fc0]", stroke: "stroke-slate-400 dark:stroke-[#8f88a0]", bar: "bg-slate-400" },
};
const RING_RADIUS = 15;
const RING_LENGTH = 2 * Math.PI * RING_RADIUS;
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
    // A ring filled to the score, with the score inside and the fit beside it.
    const style = FITS[item.category as Fit];
    const value = Math.max(0, Math.min(100, Number(score(item)) || 0));
    return <span role="img" aria-label={`${style.label}, ${score(item)} out of 100`} className="inline-flex items-center gap-2.5 whitespace-nowrap">
      <span aria-hidden className="relative grid size-10 shrink-0 place-items-center">
        <svg viewBox="0 0 40 40" className="absolute inset-0 -rotate-90">
          <circle cx="20" cy="20" r={RING_RADIUS} fill="none" strokeWidth="3.5" className="stroke-slate-200 dark:stroke-white/10" />
          <circle cx="20" cy="20" r={RING_RADIUS} fill="none" strokeWidth="3.5" strokeLinecap="round" className={style.stroke}
            strokeDasharray={`${RING_LENGTH * value / 100} ${RING_LENGTH}`} />
        </svg>
        <span className="text-[13px] font-bold tabular-nums text-slate-900 dark:text-white">{score(item)}</span>
      </span>
      <span aria-hidden className={cn("text-[13px] font-semibold", style.text)}>{style.label}</span>
    </span>;
  }
  if (item.status === "pending") return <CheckingRing />;
  return <span title={item.stale ? "The resume changed after this match was made" : item.failure_reason ?? undefined}
    className={cn(pillBase, "bg-[#fff8e6] text-[#7a4a00] ring-[#f1dca6] dark:bg-[#33270f] dark:text-[#f3d58e] dark:ring-[#5a4518]")}>{item.stale ? "Resume changed" : "Not checked"}</span>;
}

/** A resume still being read: a spinning arc where the score ring will be, so the row lines up with scored ones. */
export function CheckingRing({ label = "Checking resume…" }: { label?: string }) {
  return <span role="status" className="inline-flex items-center gap-2.5 whitespace-nowrap">
    <span aria-hidden className="relative grid size-10 shrink-0 place-items-center">
      <svg viewBox="0 0 40 40" className="absolute inset-0">
        <circle cx="20" cy="20" r={RING_RADIUS} fill="none" strokeWidth="3.5" className="stroke-[#ece6ff] dark:stroke-white/10" />
        <circle cx="20" cy="20" r={RING_RADIUS} fill="none" strokeWidth="3.5" strokeLinecap="round" strokeDasharray={`${RING_LENGTH * 0.28} ${RING_LENGTH}`}
          className="origin-center animate-spin stroke-[#7b5cf0] [animation-duration:1.1s] motion-reduce:animate-none dark:stroke-[#a594ff]" />
      </svg>
      <span className="size-1.5 rounded-full bg-[#7b5cf0] animate-[soft-blink_1.4s_ease-in-out_infinite] motion-reduce:animate-none dark:bg-[#a594ff]" />
    </span>
    <span className="text-[13px] font-semibold text-[#5532c9] dark:text-[#c9bcff]">{label}</span>
  </span>;
}

/** Where people found so far show on the radar, as blips. */
const BLIPS = [["22%", "30%"], ["60%", "22%"], ["50%", "70%"], ["28%", "64%"], ["70%", "52%"]];

/** The radar: a sweeping beam over rings, with a blip for each person found (three faint ones while it is still searching). */
function RadarDial({ found }: { found: number }) {
  const blips = found ? BLIPS.slice(0, Math.min(found, BLIPS.length)) : BLIPS.slice(0, 3);
  return <div aria-hidden className="relative size-28 shrink-0 rounded-full bg-[#ece6ff] ring-1 ring-[#d9cffb] dark:bg-[#a594ff]/10 dark:ring-[#a594ff]/25">
    {[0.33, 0.66].map(ring => <span key={ring} className="absolute rounded-full ring-1 ring-[#cbbcff] dark:ring-[#a594ff]/25" style={{ inset: `${ring * 50}%` }} />)}
    <span className="absolute inset-0 rounded-full animate-[rim-spin_2.6s_linear_infinite] motion-reduce:animate-none"
      style={{ background: "conic-gradient(from var(--rim-angle), transparent 0deg 300deg, rgb(123 92 240 / 0.55) 360deg)" }} />
    {blips.map(([top, left], i) => <span key={top + left} className={cn("absolute size-2.5 rounded-full bg-[#6d4ae0] shadow-[0_0_0_4px_rgb(109_74_224/0.18)] dark:bg-[#c9bcff]",
      "animate-[soft-blink_2.6s_ease-in-out_infinite] motion-reduce:animate-none", !found && "opacity-40")} style={{ top, left, animationDelay: `${i * 0.5}s` }} />)}
    <span className="absolute inset-[44%] rounded-full bg-[#6d4ae0] dark:bg-[#c9bcff]" />
  </div>;
}

/** One person in the live list: their fit once checked, "Reading resume…" for the one being read, else waiting. */
function FeedRow({ item, reading }: { item: MatchItem; reading: boolean }) {
  const done = scored(item);
  const failed = !done && item.status !== "pending";
  return <li className={cn("flex items-center gap-3 rounded-2xl px-3 py-2.5 ring-1 transition",
    reading ? "bg-[#f6f3ff] ring-[#cbbcff] dark:bg-[#a594ff]/10 dark:ring-[#a594ff]/40" : "bg-white/70 ring-slate-200/70 dark:bg-white/[0.02] dark:ring-white/10",
    !done && !reading && !failed && "opacity-60")}>
    <Avatar email={item.name || item.person} size="sm" />
    <span className="min-w-0 flex-1 truncate text-sm font-semibold text-slate-900 dark:text-white">{item.name || "Unnamed resume"}</span>
    {done ? <span className={cn("flex shrink-0 items-center gap-1.5 text-xs font-semibold", FITS[item.category as Fit].text)}>
        <Check aria-hidden className="size-3.5" strokeWidth={3} />{FITS[item.category as Fit].label} · {score(item)}</span>
      : reading ? <span className="flex shrink-0 items-center gap-2 text-xs font-semibold text-[#5532c9] dark:text-[#c9bcff]">
        <span aria-hidden className="size-3.5 rounded-full border-2 border-[#cbbcff] border-t-[#6d4ae0] animate-spin motion-reduce:animate-none dark:border-[#a594ff]/30 dark:border-t-[#c9bcff]" />Reading resume…</span>
      : failed ? <span className="shrink-0 text-xs font-semibold text-[#8a5300] dark:text-[#f3d58e]">Not checked</span>
      : <span className={cn("shrink-0 text-xs", muted)}>Waiting</span>}
  </li>;
}

/** The live view of a running match: a radar and what it has found on the left, each person and their status on the right. */
function MatchProgress({ target, detail }: { target: Matchable; detail: MatchDetail | null }) {
  const items = detail?.items ?? [];
  const total = detail?.progress.total ?? 0, done = detail?.progress.completed ?? 0;
  const finding = items.length === 0;
  const reading = items.find(item => item.status === "pending")?.id;
  return <div role="status" aria-live="polite" className="grid gap-5 border-b border-[#e4dcff] bg-linear-to-r from-[#f4efff] via-[#faf8ff] to-white px-5 py-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,27rem)] lg:items-center dark:border-white/10 dark:from-[#a594ff]/[0.1] dark:via-white/[0.02] dark:to-transparent">
    <div className="flex items-center gap-5">
      <RadarDial found={items.length} />
      <div className="min-w-0">
        <p className="flex items-center gap-2 text-[12px] font-semibold text-[#5532c9] dark:text-[#c9bcff]">
          <span aria-hidden className="size-2 rounded-full bg-[#1e9a63] animate-[soft-blink_1.4s_ease-in-out_infinite] motion-reduce:animate-none" />Scanning your talent pool</p>
        <p className="mt-1 text-xl font-semibold tracking-tight text-slate-900 dark:text-white">Looking for people who fit {target.title}</p>
        <p className={cn("mt-1 text-sm", muted)}>{finding ? "Searching past applicants and uploaded resumes for the closest people…"
          : `${total || items.length} close ${(total || items.length) === 1 ? "resume" : "resumes"} found · ${done} of ${total || items.length} checked against the v${target.version} scorecard`}</p>
        <div aria-hidden className="relative mt-3 h-1.5 max-w-md overflow-hidden rounded-full bg-[#e4dcff] dark:bg-white/10">
          {finding || !total ? <span className="absolute inset-y-0 left-0 w-1/3 rounded-full bg-linear-to-r from-transparent via-[#7b5cf0] to-transparent animate-[sheen_1.6s_ease-in-out_infinite] motion-reduce:animate-none motion-reduce:w-full motion-reduce:opacity-40 dark:via-[#a594ff]" />
            : <span className="block h-full rounded-full bg-[#6d4ae0] transition-[width] duration-700 ease-out dark:bg-[#a594ff]" style={{ width: `${Math.max(6, (done / total) * 100)}%` }} />}
        </div>
        <p className={cn("mt-2 text-xs", muted)}>Usually a minute or two. You can leave this page and come back.</p>
      </div>
    </div>
    <ul aria-label="People being checked" className="space-y-2">
      {finding ? [0, 1, 2].map(i => <li key={i} aria-hidden className="flex items-center gap-3 rounded-2xl bg-white/70 px-3 py-2.5 ring-1 ring-slate-200/70 dark:bg-white/[0.02] dark:ring-white/10" style={{ opacity: 1 - i * 0.25 }}>
          <span className="skeleton size-8 !rounded-full" /><span className="skeleton block h-3 w-32" /><span className="skeleton ml-auto block h-2.5 w-16" />
        </li>)
        : items.map(item => <FeedRow key={item.id} item={item} reading={item.id === reading} />)}
    </ul>
  </div>;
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
    <RefreshCw data-button-icon aria-hidden className={cn(busy && "animate-spin motion-reduce:animate-none")} />{busy ? "Matching…" : detail ? "Refresh matches" : "Find matches"}</button>;
  let status: ReactNode;
  if (loading) status = <span className={cn("flex items-center gap-2", muted)}><Spinner className="size-3.5" />Loading matches…</span>;
  else if (error) status = <span className="text-red-700 dark:text-red-300">{error}</span>;
  else if (!detail && pool === 0) status = <span className={muted}>None of your resumes are ready to match yet.</span>;
  else if (!detail) status = <span className={muted}>No one has been matched to {target.title} yet. Matching reads the resumes in your talent pool, so it takes a minute or two.</span>;
  else if (running) status = <span className={muted}>Started {stamp(detail.created_at)}</span>;
  else if (detail.status === "failed") status = <span className="text-[#8a5300] dark:text-[#f3d58e]">Matching stopped: {detail.failure_reason ?? "please try again."}</span>;
  else status = detail.stale
    ? <span className="text-[#8a5300] dark:text-[#f3d58e]">Matched to an older {target.title} scorecard on {stamp(detail.created_at)}. Refresh to use the approved one.</span>
    : <span className={muted}>Matched to the approved {target.title} scorecard (v{target.version}) on {stamp(detail.created_at)}</span>;
  return <>
    <div className="flex flex-col gap-3 border-b border-slate-200/80 bg-[#faf8ff] px-5 py-3.5 lg:flex-row lg:items-center lg:justify-between dark:border-white/10 dark:bg-white/[0.02]">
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
    </div>
    {busy && <MatchProgress target={target} detail={running ? detail : null} />}
  </>;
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
