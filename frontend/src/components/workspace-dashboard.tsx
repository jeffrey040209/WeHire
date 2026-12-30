"use client";
import { useEffect, useId, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { AnimatePresence, motion, useInView, useReducedMotion } from "motion/react";
import { ArrowUpRight, BriefcaseBusiness, CalendarClock, Hourglass, MapPin, TriangleAlert, UserRoundCheck, UsersRound, Video } from "lucide-react";
import { adminRequest } from "@/lib/admin-api";
import { setSearchParams } from "@/lib/url-state";
import { Item, RollingNumber, Stagger } from "@/components/ui/motion";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { CandidatePhoto } from "@/components/ui/candidate-photo";
import { SheetMark } from "@/components/ui/form-mark";
import { GoogleMeetMark } from "@/components/ui/google-mark";
import { decisionTones, recommendationTones } from "@/components/ui/tones";
import { badgeClass } from "@/components/ui/feedback";
import { PERIODS, WorkspaceScope, daysBack, localToday, type ScopeNote } from "@/components/workspace-scope";
import { LiveBadge, liveAt, useNow } from "@/components/interview-live";
import { formatInterviewDuration, interviewSeconds } from "@/lib/interviews";

type Metrics = {
  applications: number;
  active_vacancies: number;
  pending_approvals: number;
  awaiting_review: number;
  shortlisted: number;
  priority_review: number;
  processing_issues: number;
  processing_jobs: number;
  recommendations: Record<string, number>;
  decisions: Record<string, number>;
  by_vacancy: { vacancy_id: number; title: string; count: number }[];
  trend: { date: string; count: number }[];
  /** Per category, the vacancy holding most matching applications; links open that vacancy's review queue. */
  link_vacancy?: { recommendation: Record<string, number>; decision: Record<string, number> };
  /** How far the period's applications got: each step counts applications that reached it. */
  funnel?: { key: string; label: string; count: number }[];
  /** Interviews under way or starting in the next 7 days, soonest first. */
  upcoming?: Upcoming[];
  start_date: string;
  end_date: string;
  timezone: string;
};
type Upcoming = {
  id: number; application_id: number; vacancy_id: number; vacancy_title: string; candidate_name: string; round_name: string;
  starts_at: string; duration_minutes: number; duration_seconds?: number; mode: string; meeting_link: string | null; location: string | null;
  invite_sent: boolean; documents: { needed: number; received: boolean };
};
type Slice = { key: string; label: string; color: string; value: number; href: string };

const ease = [0.22, 1, 0.36, 1] as const;
const LINE = "#6d5ce8";
const pct = (value: number, total: number) => (total ? Math.round((value / total) * 100) : 0);
const tint = (hex: string) => ({ "--c": hex }) as CSSProperties;
/** Link into the resume review queue, pre-filtered and on the vacancy that holds the matches. */
type Linker = (filter?: { recommendation?: string; decision?: string }) => string;
function linker(data: Metrics, vacancy: string): Linker {
  return filter => {
    const params = new URLSearchParams();
    const kind = filter?.recommendation ? "recommendation" : filter?.decision ? "decision" : null;
    const key = filter?.recommendation ?? filter?.decision;
    const target = vacancy || (kind && key ? data.link_vacancy?.[kind]?.[key] : undefined);
    if (target) params.set("vacancy_id", String(target));
    if (kind && key) params.set(kind, key);
    const query = params.toString();
    return `/staff/resumes${query ? `?${query}` : ""}`;
  };
}

/**
 * Staff dashboard. "home": the greeting, headline numbers, the next interview and the funnel for the last 30 days
 * across every active vacancy. "analytics": the full set of charts, with the period and vacancy as a filter row
 * kept in the address bar.
 */
export function WorkspaceDashboard({ vacancies, name, note, view = "analytics" }: { vacancies: { id: number; title: string; is_external?: boolean }[]; name: string; note: ScopeNote; view?: "home" | "analytics" }) {
  const home = view === "home";
  const [data, setData] = useState<Metrics | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(true),
    [refresh, setRefresh] = useState(0);
  // The vacancy and period live in the address bar, so a reload keeps them. A quick period (7 or 90 days) is
  // kept by name so it still ends today on a later visit; a custom range is kept as its dates.
  const search = useSearchParams();
  const day = (value: string | null) => value && /^\d{4}-\d{2}-\d{2}$/.test(value) ? value : "";
  const linked = search.get("vacancy_id") ?? "";
  const quick = PERIODS.find(p => p.key !== "30d" && p.key === search.get("period"));
  const [vacancy, setVacancy] = useState(!home && vacancies.some(item => String(item.id) === linked) ? linked : ""),
    [start, setStart] = useState(() => home ? "" : quick ? daysBack(localToday(), quick.days - 1) : day(search.get("start"))),
    [end, setEnd] = useState(() => home ? "" : quick ? localToday() : day(search.get("end")));
  useEffect(() => {
    if (home) return;
    const today = localToday();
    const named = PERIODS.find(p => p.key !== "30d" && end === today && start === daysBack(today, p.days - 1));
    setSearchParams({ vacancy_id: vacancy || null, period: named?.key ?? null, start: named ? null : start || null, end: named ? null : end || null });
  }, [home, vacancy, start, end]);
  useEffect(() => {
    let active = true;
    const params = new URLSearchParams();
    if (vacancy) params.set("vacancy_id", vacancy);
    if (start) params.set("start_date", start);
    if (end) params.set("end_date", end);
    void adminRequest<Metrics>(`/staff/dashboard/metrics?${params}`)
      .then(d => { if (active) { setData(d); setError(""); setBusy(false); } })
      .catch(e => { if (active) { setError(e.message); setData(null); setBusy(false); } });
    return () => { active = false; };
  }, [vacancy, start, end, refresh]);
  // Sidebar counts cover every vacancy for the period; while one vacancy is selected the main metrics only hold
  // that vacancy, so the all-vacancy figures come from a second, unfiltered request.
  const [allCounts, setAllCounts] = useState<{ key: string; data: Metrics } | null>(null);
  const countsKey = `${start}|${end}|${refresh}`;
  useEffect(() => {
    if (!vacancy) return;
    let active = true;
    const params = new URLSearchParams();
    if (start) params.set("start_date", start);
    if (end) params.set("end_date", end);
    void adminRequest<Metrics>(`/staff/dashboard/metrics?${params}`).then(d => { if (active) setAllCounts({ key: countsKey, data: d }); }).catch(() => {});
    return () => { active = false; };
  }, [vacancy, start, end, countsKey]);
  const overall = !vacancy ? data : allCounts?.key === countsKey ? allCounts.data : null;
  const counts = overall ? Object.fromEntries(overall.by_vacancy.map(v => [v.vacancy_id, v.count])) : null;
  const link = data ? linker(data, vacancy) : null;

  const status = <>
    {error && <p role="alert" className="rounded-xl bg-red-50 p-4 text-sm text-red-700 dark:bg-red-950/30">{error}</p>}
    {!data && !error && <p role="status" className="p-8 text-center text-slate-500">Loading workload…</p>}
  </>;

  if (home) return (
    <div className="space-y-5">
      <Greeting title={`Hi, ${name}!`} data={data} />
      {status}
      {data && link && <section aria-label="Hiring at a glance" className="space-y-5">
        <Kpis data={data} link={link} />
        <div className="grid gap-5 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <NextInterview items={data.upcoming ?? []} zone={data.timezone} />
          <Funnel data={data} link={link} />
        </div>
        <p className="px-1 text-sm text-slate-500">Last 30 days across every active vacancy. <Link href="/staff/analytics" className="font-medium text-brand-700 hover:underline dark:text-[#c4b8ff]">Open Analytics</Link> to change the period, pick a vacancy or see every chart.</p>
      </section>}
    </div>
  );

  return (
    <div className="space-y-5">
      <Greeting title="Analytics" data={data} />
      {/* Own layer above the charts so the date picker's calendar and the vacancy list can open over them. */}
      <div className="relative z-20">
        <WorkspaceScope layout="row" vacancies={vacancies} vacancy={vacancy} onVacancy={id => { if (id === vacancy) return; setBusy(true); setVacancy(id); }}
          start={start} end={end} onRange={(from, through) => { if (from === start && through === end) return; setBusy(true); setStart(from); setEnd(through); }}
          counts={counts} total={overall?.applications ?? null} timezone={data?.timezone} busy={busy} onRefresh={() => { setBusy(true); setRefresh(n => n + 1); }} note={note} />
      </div>
      {status}
      {data && link && (
        <section aria-label="Recruitment analytics" aria-busy={busy} className={cn("space-y-5 transition-opacity", busy && "opacity-60")}>
          <Kpis data={data} link={link} />
          <Funnel data={data} link={link} />
          <Activity data={data} />
          <div className="grid gap-5 xl:grid-cols-2">
            <Recommendations data={data} link={link} />
            <Outcomes data={data} link={link} />
          </div>
          <ByVacancy data={data} />
        </section>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- greeting */

/** The page heading ("Hi, name!" or "Analytics") with the period in words, directly on the page background. */
function Greeting({ title, data }: { title: string; data: Metrics | null }) {
  const period = data ? `${dayLabel(data.start_date)} – ${dayLabel(data.end_date, true)}` : null;
  return <div className="px-1 pb-2">
    <h1 id="workspace-heading" className="text-[1.95rem] font-semibold leading-tight tracking-tight text-slate-900 sm:text-[2.4rem]">{title}</h1>
    <p className="mt-2.5 text-[1rem] text-slate-500 sm:text-[1.05rem]">{period ? <>Here&apos;s where hiring stands for {period}.</> : "Gathering your latest numbers…"}</p>
  </div>;
}

/* ---------------------------------------------------------------- KPI tiles */

function Kpis({ data, link }: { data: Metrics; link: Linker }) {
  const share = (n: number) => `${pct(n, data.applications)}% of applications`;
  const tiles = [
    { label: "Applications", value: data.applications, icon: UsersRound, hex: "#6d5ce8", href: link(), note: "In the selected period" },
    { label: "Awaiting review", value: data.awaiting_review, icon: Hourglass, hex: "#d97706", href: link({ decision: "not_reviewed" }), note: share(data.awaiting_review) },
    { label: "Shortlisted", value: data.shortlisted, icon: UserRoundCheck, hex: "#059669", href: link({ decision: "shortlist" }), note: share(data.shortlisted) },
    { label: "Active vacancies", value: data.active_vacancies, icon: BriefcaseBusiness, hex: "#a21caf", href: "/staff/vacancies", note: `${data.pending_approvals} draft${data.pending_approvals === 1 ? "" : "s"} awaiting approval` },
    { label: "Processing issues", value: data.processing_issues, icon: TriangleAlert, hex: "#dc2626", href: link({ recommendation: "processing_issue" }), note: `Applications to retry · ${data.processing_jobs} queued or running` },
  ];
  return (
    <Stagger className="grid grid-cols-2 gap-3 xl:grid-cols-5 [&>*:last-child]:col-span-2 xl:[&>*:last-child]:col-span-1" gap={0.05}>
      {tiles.map(t => (
        <Item key={t.label} lift className={cn(cardClass, "relative overflow-hidden")}><div style={tint(t.hex)} className="group relative h-full p-4">
          <span aria-hidden className="pointer-events-none absolute -right-8 -top-10 size-28 rounded-full bg-[color-mix(in_oklab,var(--c)_14%,transparent)] blur-2xl transition-opacity duration-500 group-hover:opacity-100 sm:opacity-60" />
          <div className="relative flex items-center justify-between">
            {/* Jewel medallion: saturated tone gradient, white glyph and a glossy top light; no shadow. */}
            <span aria-hidden className="rounded-[0.9rem] bg-[linear-gradient(150deg,color-mix(in_oklab,var(--c)_45%,white),color-mix(in_oklab,var(--c)_80%,black))] p-px transition-transform duration-500 group-hover:-translate-y-0.5">
              <span className="relative grid size-10 place-items-center overflow-hidden rounded-[calc(0.9rem-1px)] bg-[linear-gradient(155deg,color-mix(in_oklab,var(--c)_72%,white)_0%,var(--c)_48%,color-mix(in_oklab,var(--c)_72%,black)_100%)] text-white">
                <span className="absolute inset-x-1 top-0 h-1/2 rounded-b-[50%] bg-gradient-to-b from-white/25 to-transparent" />
                <span className="absolute inset-0 rounded-[calc(0.9rem-1px)] ring-1 ring-inset ring-white/20" />
                <t.icon className="relative size-[18px]" strokeWidth={2} />
              </span>
            </span>
            <ArrowUpRight aria-hidden className="size-4 text-slate-400 transition duration-300 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-slate-600" />
          </div>
          <p className="relative mt-4 text-xs font-medium text-slate-600">{t.label}</p>
          <p className="relative mt-1 text-3xl font-semibold tracking-tight tabular-nums"><RollingNumber value={t.value} /></p>
          <p className="relative mt-1.5 truncate text-[12px] text-slate-500">{t.note}</p>
          <Link href={t.href} className="absolute inset-0 rounded-3xl focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-brand-500"><span className="sr-only">Open {t.label}</span></Link>
        </div></Item>
      ))}
    </Stagger>
  );
}

/* ---------------------------------------------------------------- shared card */

function Panel({ title, subtitle, aside, children, className }: { title: string; subtitle: string; aside?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <motion.div initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease }} className={cn(cardClass, "flex flex-col p-5 sm:p-6", className)}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="font-semibold tracking-tight">{title}</h3>
          <p className="mt-1 text-xs leading-5 text-slate-500">{subtitle}</p>
        </div>
        {aside}
      </div>
      {children}
    </motion.div>
  );
}

function Empty({ children = "No applications in this period." }: { children?: ReactNode }) {
  return <p className="grid min-h-40 place-items-center text-sm text-slate-500">{children}</p>;
}

/* ---------------------------------------------------------------- next interview */

const isMeet = (link: string) => /^https:\/\/meet\.google\.com\//i.test(link);
const localDay = (date: Date, zone: string) => date.toLocaleDateString("en-CA", { timeZone: zone });

/** "today", "tomorrow" or "Mon 28 Dec", in the workspace's time zone. */
function dayWord(date: Date, now: Date, zone: string) {
  const day = localDay(date, zone);
  if (day === localDay(now, zone)) return "today";
  if (day === localDay(new Date(now.getTime() + 864e5), zone)) return "tomorrow";
  return date.toLocaleDateString("en-GB", { timeZone: zone, weekday: "short", day: "numeric", month: "short" });
}
const clock = (date: Date, zone: string) => date.toLocaleTimeString("en-US", { timeZone: zone, hour: "numeric", minute: "2-digit" });

function countdown(date: Date, now: Date, zone: string) {
  const seconds = Math.ceil((date.getTime() - now.getTime()) / 1000);
  if (seconds <= 0) return "under way now";
  if (seconds < 60) return `in ${seconds} sec`;
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `in ${minutes} min`;
  if (minutes < 24 * 60) { const h = Math.floor(minutes / 60), m = minutes % 60; return `in ${h} h${m ? ` ${m} min` : ""}`; }
  const word = dayWord(date, now, zone);
  return word === "tomorrow" ? "tomorrow" : `on ${word}`;
}

/** The very next interview in a purple spotlight (join, prep sheet), then the rest of the week as a short list. */
function NextInterview({ items, zone }: { items: Upcoming[]; zone: string }) {
  const now = useNow(items.some(item => interviewSeconds(item) < 60) ? 1000 : undefined);
  const [next, ...later] = items.filter(item => Date.parse(item.starts_at) + interviewSeconds(item) * 1000 > now.getTime());
  if (!next) return (
    <Panel title="Upcoming interviews" subtitle="Next 7 days">
      <div className="grid min-h-40 place-items-center text-center">
        <div><CalendarClock aria-hidden className="mx-auto size-6 text-slate-400" /><p className="mt-2 text-sm text-slate-500">No interviews in the next 7 days.</p>
          <Link href="/staff/interviews" className={buttonClass({ variant: "secondary", size: "sm", className: "mt-3" })}>Open Interviews</Link></div>
      </div>
    </Panel>
  );
  const starts = new Date(next.starts_at);
  const running = liveAt(next.starts_at, interviewSeconds(next), now);
  const name = next.candidate_name || `Application ${next.application_id}`;
  return (
    <motion.section aria-label="Upcoming interviews" initial={{ opacity: 0, y: 18 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease }}
      className={cn(cardClass, "flex flex-col overflow-hidden")}>
      <div className="bg-[linear-gradient(135deg,#4a2bc0,#7b55ea)] px-5 py-5 text-white sm:px-6 sm:py-6">
        {running
          ? <p className="flex items-center gap-2.5 text-[13px] font-semibold text-white/85"><LiveBadge live={running} tone="light" />Happening now</p>
          : <p className="text-[13px] font-semibold text-white/85">Next interview · {countdown(starts, now, zone)}</p>}
        <div className="mt-3.5 flex items-center gap-3.5">
          <CandidatePhoto applicationId={next.application_id} email={name} size="lg" className="ring-[3px] ring-white/35" />
          <div className="min-w-0">
            <Link href={`/staff/resumes?vacancy_id=${next.vacancy_id}&application_id=${next.application_id}&interview=${next.id}`} className="block truncate text-[1.3rem] font-semibold tracking-tight hover:underline">{name}</Link>
            <p className="mt-0.5 truncate text-sm text-white/80">{next.vacancy_title} · {next.round_name}</p>
          </div>
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-3">
          <p className="flex items-baseline gap-2 whitespace-nowrap"><span className="text-[1.85rem] font-semibold leading-none tracking-tight tabular-nums">{clock(starts, zone)}</span>
            <span className="text-sm text-white/75">{dayWord(starts, now, zone)} · {formatInterviewDuration(interviewSeconds(next))}</span></p>
          <div className="ml-auto flex flex-wrap gap-2">
            {next.meeting_link
              ? <a href={next.meeting_link} target="_blank" rel="noreferrer" className="inline-flex h-8 items-center gap-2 whitespace-nowrap rounded-full bg-white px-3.5 text-xs font-semibold text-[#2a1870] transition hover:bg-white/90 [&_svg]:size-4">
                  {isMeet(next.meeting_link) ? <><GoogleMeetMark />Join Meet</> : <><Video aria-hidden />Join meeting</>}</a>
              : next.location && <span className="inline-flex h-8 max-w-56 items-center gap-1.5 truncate rounded-full bg-white/15 px-3 text-xs font-semibold"><MapPin aria-hidden className="size-3.5 shrink-0" />{next.location}</span>}
            <Link href={`/staff/interviews/${next.id}/prep`} className="inline-flex h-8 items-center gap-2 whitespace-nowrap rounded-full bg-white/15 px-3.5 text-xs font-semibold ring-1 ring-inset ring-white/30 transition hover:bg-white/25"><SheetMark />Prep sheet</Link>
          </div>
        </div>
        {running && <span role="progressbar" aria-label="Time gone" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(running.share * 100)} className="mt-4 block h-1 overflow-hidden rounded-full bg-white/20">
          <span className="block h-full rounded-full bg-white transition-[width] duration-1000" style={{ width: `${Math.round(running.share * 100)}%` }} /></span>}
        {!next.invite_sent && <p className="mt-3 text-xs font-medium text-amber-100">The invite email hasn&apos;t been sent yet.</p>}
      </div>
      <div className="flex flex-1 flex-col px-5 pb-5 pt-4 sm:px-6">
        <div className="flex items-center justify-between">
          <p className="text-[13px] font-semibold text-slate-500">{later.length ? "Later this week" : "Nothing else this week"}</p>
          <Link href="/staff/interviews" className="text-[13px] font-semibold text-brand-700 hover:underline dark:text-[#c4b8ff]">All interviews</Link>
        </div>
        <ul className="mt-1.5 divide-y divide-slate-200/70">
          {later.slice(0, 4).map(item => {
            const at = new Date(item.starts_at), who = item.candidate_name || `Application ${item.application_id}`;
            const word = dayWord(at, now, zone);
            const todo = `/staff/interviews?interview=${item.id}`;
            const itemLive = liveAt(item.starts_at, interviewSeconds(item), now);
            return <li key={item.id} className="flex items-center gap-3 py-2.5">
              {/* The row opens the prep sheet; the status badges open the Interviews tab, where those tasks are done. */}
              <Link href={`/staff/interviews/${item.id}/prep`} className="group flex min-w-0 flex-1 items-center gap-3">
                <span className="w-[6.4rem] shrink-0 whitespace-nowrap text-[13.5px] font-semibold text-slate-900">
                  {word === "today" ? "Today" : at.toLocaleDateString("en-GB", { timeZone: zone, weekday: "short" })} {clock(at, zone)}</span>
                <CandidatePhoto applicationId={item.application_id} email={who} size="sm" />
                <span className="min-w-0 flex-1 truncate text-[13.5px]"><b className="font-semibold text-slate-900 group-hover:underline">{who}</b>
                  <span className="text-slate-500"> · {item.round_name} · {item.vacancy_title}</span></span>
              </Link>
              {itemLive && <LiveBadge live={itemLive} className="shrink-0" />}
              {!itemLive && item.documents.needed > 0 && !item.documents.received && <Link href={todo} title="Open in Interviews" className={badgeClass("warning", "shrink-0 hover:ring-1 hover:ring-current")}>Docs pending</Link>}
              {!itemLive && !item.invite_sent && <Link href={todo} title="Open in Interviews to send it" className={badgeClass("brand", "shrink-0 hover:ring-1 hover:ring-current")}>Invite not sent</Link>}
            </li>;
          })}
        </ul>
        {later.length > 4 && <p className="mt-1 text-xs text-slate-500">+{later.length - 4} more this week</p>}
      </div>
    </motion.section>
  );
}

/* ---------------------------------------------------------------- hiring funnel */

// One purple, light to dark down the steps; dark mode steps run from a muted to a bright violet on the dark card.
/* One purple, deepening step by step (lighter on dark), so later steps read as further along. */
const FUNNEL_TONES = [
  "bg-[#d9cdfb] dark:bg-[#3f3578]", "bg-[#bfaef7] dark:bg-[#4b3d9c]", "bg-[#a28ef1] dark:bg-[#5a48bd]", "bg-[#8670e8] dark:bg-[#6a55d4]",
  "bg-[#6b52db] dark:bg-[#7d66e4]", "bg-[#5134c4] dark:bg-[#937ff0]", "bg-[#3a1f9e] dark:bg-[#ae9fff]",
];

/** How far the period's applications got, as one bar per step with the share that moved on from the step before. */
function Funnel({ data, link }: { data: Metrics; link: Linker }) {
  const steps = data.funnel ?? [];
  const top = steps[0]?.count ?? 0;
  const href = (key: string) => key === "applications" ? link() : key === "shortlisted" ? link({ decision: "shortlist" })
    : key === "offer" || key === "hired" ? "/staff/pipeline" : "/staff/interviews";
  return (
    <Panel title="Hiring funnel" subtitle="Applications in the selected period, and how far each one got">
      {top ? (
        <ol className="mt-5 grid flex-1 content-around gap-3">
          {steps.map((step, index) => {
            const before = index ? steps[index - 1].count : 0;
            const width = top ? (step.count / top) * 100 : 0;
            return <li key={step.key}>
              <Link href={href(step.key)} title={`${step.count} of ${top} applications (${pct(step.count, top)}%)`}
                className="group grid grid-cols-[9.75rem_minmax(0,1fr)_1.5rem] items-center gap-3 rounded-xl sm:grid-cols-[10rem_minmax(0,1fr)_2rem_7.5rem]">
                <span className="truncate text-sm font-medium text-slate-800 group-hover:text-slate-950">{step.label}</span>
                <span className="h-6 rounded-lg bg-slate-100/70">
                  <motion.span initial={{ width: 0 }} animate={{ width: `${step.count ? Math.max(width, 2) : 0}%` }} transition={{ duration: 0.7, delay: index * 0.06, ease }}
                    className={cn("block h-full rounded-lg transition-[filter] group-hover:brightness-105", FUNNEL_TONES[index] ?? FUNNEL_TONES.at(-1))} />
                </span>
                <span className="text-right text-[15px] font-semibold tabular-nums text-slate-900">{step.count}</span>
                <span className="hidden text-[13px] text-slate-500 sm:block">{index ? `${pct(step.count, before)}% moved on` : ""}</span>
              </Link>
            </li>;
          })}
        </ol>
      ) : <Empty />}
    </Panel>
  );
}

/* ---------------------------------------------------------------- activity line chart */

function fillDays(trend: Metrics["trend"], from: string, to: string) {
  const counts = new Map(trend.map(d => [d.date, d.count]));
  const days: { date: string; count: number }[] = [];
  const cursor = new Date(`${from}T00:00:00Z`), last = new Date(`${to}T00:00:00Z`);
  if (Number.isNaN(cursor.getTime()) || Number.isNaN(last.getTime()) || cursor > last) return trend;
  while (cursor <= last && days.length < 400) {
    const key = cursor.toISOString().slice(0, 10);
    days.push({ date: key, count: counts.get(key) ?? 0 });
    cursor.setUTCDate(cursor.getUTCDate() + 1);
  }
  return days;
}

const dayLabel = (date: string, long = false) =>
  new Date(`${date}T00:00:00Z`).toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short", ...(long ? { weekday: "short", year: "numeric" } : {}) });

/** Monotone cubic path (Fritsch–Carlson): smooth, never overshoots below zero. */
function monotonePath(pts: [number, number][]) {
  if (pts.length < 2) return "";
  const n = pts.length, dx: number[] = [], m: number[] = [], t: number[] = [];
  for (let i = 0; i < n - 1; i++) { dx[i] = pts[i + 1][0] - pts[i][0]; m[i] = (pts[i + 1][1] - pts[i][1]) / dx[i]; }
  t[0] = m[0]; t[n - 1] = m[n - 2];
  for (let i = 1; i < n - 1; i++) t[i] = m[i - 1] * m[i] <= 0 ? 0 : (3 * (dx[i - 1] + dx[i])) / ((2 * dx[i] + dx[i - 1]) / m[i - 1] + (dx[i] + 2 * dx[i - 1]) / m[i]);
  let d = `M${pts[0][0]},${pts[0][1]}`;
  for (let i = 0; i < n - 1; i++) {
    const h = dx[i] / 3;
    d += `C${pts[i][0] + h},${pts[i][1] + t[i] * h} ${pts[i + 1][0] - h},${pts[i + 1][1] - t[i + 1] * h} ${pts[i + 1][0]},${pts[i + 1][1]}`;
  }
  return d;
}

function Activity({ data }: { data: Metrics }) {
  const days = useMemo(() => fillDays(data.trend, data.start_date, data.end_date), [data.trend, data.start_date, data.end_date]);
  const total = days.reduce((sum, d) => sum + d.count, 0);
  const peak = days.reduce<{ date: string; count: number } | null>((best, d) => (!best || d.count > best.count ? d : best), null);
  const stats: { label: string; value: ReactNode }[] = [
    { label: "Submitted", value: String(total) },
    { label: "Daily average", value: days.length ? (total / days.length).toFixed(1) : "0" },
    { label: "Busiest day", value: peak && peak.count ? dayLabel(peak.date) : "—" },
  ];
  return (
    <Panel title="Application activity" subtitle={`${dayLabel(data.start_date, true)} – ${dayLabel(data.end_date, true)} · submissions per day`}
      aside={<dl className="flex flex-wrap gap-x-7 gap-y-2">{stats.map(s => <div key={s.label}><dt className="text-[12px] font-medium uppercase tracking-[0.12em] text-slate-400">{s.label}</dt><dd className="mt-0.5 text-lg font-semibold tabular-nums tracking-tight">{s.value}</dd></div>)}</dl>}>
      {total ? <LineChart days={days} /> : <Empty />}
    </Panel>
  );
}

function LineChart({ days }: { days: { date: string; count: number }[] }) {
  const wrap = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const [active, setActive] = useState<number | null>(null);
  const reduce = useReducedMotion();
  useEffect(() => {
    const el = wrap.current; if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    ro.observe(el); return () => ro.disconnect();
  }, []);
  const H = 240, pad = { top: 26, right: 12, bottom: 28, left: 34 };
  const max = Math.max(...days.map(d => d.count), 1);
  const step = Math.max(1, Math.ceil(max / 4));
  const top = step * Math.ceil(max / step);
  const ticks = Array.from({ length: top / step + 1 }, (_, i) => i * step);
  const innerW = Math.max(0, width - pad.left - pad.right), innerH = H - pad.top - pad.bottom;
  const x = (i: number) => pad.left + (days.length === 1 ? innerW / 2 : (i / (days.length - 1)) * innerW);
  const y = (v: number) => pad.top + innerH - (v / top) * innerH;
  const pts = days.map((d, i) => [x(i), y(d.count)] as [number, number]);
  const line = monotonePath(pts);
  const area = line && `${line}L${pts[pts.length - 1][0]},${y(0)}L${pts[0][0]},${y(0)}Z`;
  const labelEvery = Math.max(1, Math.ceil(days.length / Math.max(2, Math.floor(innerW / 84))));
  const pick = (clientX: number) => {
    const box = wrap.current?.getBoundingClientRect(); if (!box || !innerW) return;
    const rel = (clientX - box.left - pad.left) / innerW;
    setActive(Math.min(days.length - 1, Math.max(0, Math.round(rel * (days.length - 1)))));
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight" && e.key !== "Home" && e.key !== "End") return;
    e.preventDefault();
    setActive(i => e.key === "Home" ? 0 : e.key === "End" ? days.length - 1 : Math.min(days.length - 1, Math.max(0, (i ?? days.length - 1) + (e.key === "ArrowRight" ? 1 : -1))));
  };
  const point = active === null ? null : days[active];
  const last = days.length - 1;
  // Count above every day that had submissions; on long, dense ranges keep only the local peaks so labels don't collide.
  const dense = innerW / Math.max(1, days.length) < 16;
  const counted = days.map((d, i) => ({ ...d, i })).filter(({ count, i }) => count > 0 && (!dense || (count >= (days[i - 1]?.count ?? 0) && count >= (days[i + 1]?.count ?? 0))));

  return (
    <div className="mt-6 min-w-0">
      <div ref={wrap} tabIndex={0} role="group" aria-label="Daily applications line chart. Use the arrow keys to read each day."
        onPointerMove={(e: PointerEvent<HTMLDivElement>) => pick(e.clientX)} onPointerLeave={() => setActive(null)} onKeyDown={onKey} onBlur={() => setActive(null)}
        className="relative h-[240px] touch-pan-y select-none rounded-xl outline-none focus-visible:ring-2 focus-visible:ring-brand-400/60">
        {width > 0 && <svg width={width} height={H} aria-hidden className="absolute left-0 top-0 overflow-visible">
          <defs>
            <linearGradient id="activity-area" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor={LINE} stopOpacity="0.28" />
              <stop offset="100%" stopColor={LINE} stopOpacity="0" />
            </linearGradient>
            <linearGradient id="activity-line" x1="0" x2="1" y1="0" y2="0">
              <stop offset="0%" stopColor="#8b7cf6" /><stop offset="100%" stopColor={LINE} />
            </linearGradient>
          </defs>
          {ticks.map(t => <g key={t}>
            <line x1={pad.left} x2={width - pad.right} y1={y(t)} y2={y(t)} className={t ? "stroke-slate-200/70" : "stroke-slate-300"} strokeWidth={1} />
            <text x={pad.left - 10} y={y(t)} dy="0.32em" textAnchor="end" className="fill-slate-400 text-[12px] tabular-nums">{t}</text>
          </g>)}
          {days.map((d, i) => (i % labelEvery === 0 || i === last) && (i === last || last - i >= labelEvery * 0.6) &&
            <text key={d.date} x={x(i)} y={H - 6} textAnchor={i === 0 && days.length > 1 ? "start" : i === last && days.length > 1 ? "end" : "middle"} className="fill-slate-400 text-[12px]">{dayLabel(d.date)}</text>)}
          {area && <motion.path d={area} fill="url(#activity-area)" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.9, delay: reduce ? 0 : 0.5 }} />}
          {line && <motion.path d={line} fill="none" stroke="url(#activity-line)" strokeWidth={2.25} strokeLinecap="round" strokeLinejoin="round"
            initial={{ pathLength: reduce ? 1 : 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.3, ease }} />}
          {days.length === 1 && <circle cx={pts[0][0]} cy={pts[0][1]} r={5} fill={LINE} />}
          {counted.map(({ date, count, i }, n) => (
            <motion.g key={date} initial={{ opacity: 0, y: reduce ? 0 : 6 }} animate={{ opacity: 1, y: 0 }}
              transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 300, damping: 22, delay: 1.1 + n * 0.04 }}>
              <g className="transition-opacity duration-300" opacity={active === null || active === i ? 1 : 0.35}>
              {days.length > 1 && active !== i && <circle cx={x(i)} cy={y(count)} r={3.5} fill={LINE} className="stroke-[var(--color-surface-solid)]" strokeWidth={1.5} />}
              <text x={x(i)} y={y(count) - (active === i ? 16 : 10)} textAnchor="middle" paintOrder="stroke" strokeWidth={4} strokeLinejoin="round"
                className="fill-slate-700 stroke-[var(--color-surface-solid)] text-[12px] font-semibold tabular-nums">{count}</text>
              </g>
            </motion.g>
          ))}
          {point && <>
            <line x1={x(active!)} x2={x(active!)} y1={pad.top} y2={y(0)} className="stroke-slate-300" strokeWidth={1} />
            <circle cx={x(active!)} cy={y(point.count)} r={9} fill={LINE} opacity={0.16} />
            <circle cx={x(active!)} cy={y(point.count)} r={5} fill={LINE} className="stroke-[var(--color-surface-solid)]" strokeWidth={2} />
          </>}
          {!point && days.length > 1 && <motion.circle cx={pts[last][0]} cy={pts[last][1]} r={4.5} fill={LINE} className="stroke-[var(--color-surface-solid)]" strokeWidth={2}
            initial={{ scale: 0 }} animate={{ scale: 1 }} transition={{ delay: reduce ? 0 : 1.2, type: "spring", stiffness: 400, damping: 18 }} />}
        </svg>}
        {point && <div role="status" className="pointer-events-none absolute z-10 w-37 rounded-xl border border-slate-200/80 bg-[var(--color-surface-solid)] px-3 py-2 text-xs shadow-[0_12px_30px_-12px_rgb(15_23_42/0.35)]"
          style={{ left: x(active!) + 164 > width ? x(active!) - 164 : x(active!) + 16, top: Math.min(Math.max(0, y(point.count) - 28), H - pad.bottom - 60) }}>
          <p className="text-slate-500">{dayLabel(point.date, true)}</p>
          <p className="mt-0.5 flex items-center gap-2 font-semibold text-slate-900"><span aria-hidden className="size-2 rounded-full" style={{ background: LINE }} />{point.count} application{point.count === 1 ? "" : "s"}</p>
        </div>}
      </div>
      <table className="sr-only"><caption>Applications per day</caption><thead><tr><th>Date</th><th>Applications</th></tr></thead>
        <tbody>{days.map(d => <tr key={d.date}><td>{d.date}</td><td>{d.count}</td></tr>)}</tbody></table>
    </div>
  );
}

/* ---------------------------------------------------------------- recommendation donut */

function Recommendations({ data, link }: { data: Metrics; link: Linker }) {
  const slices: Slice[] = Object.entries(recommendationTones).map(([key, tone]) => ({
    key, label: tone.label, color: tone.color, value: data.recommendations[key] || 0, href: link({ recommendation: key }),
  }));
  const total = slices.reduce((sum, s) => sum + s.value, 0);
  const [hover, setHover] = useState<string | null>(null);
  const focus = slices.find(s => s.key === hover);
  return (
    <Panel title="Recommendation mix" subtitle="AI review categories; these are separate from human outcomes.">
      <div className="my-auto grid items-center gap-6 pt-6 sm:grid-cols-[13rem_1fr]">
        <Donut slices={slices} total={total} hover={hover} setHover={setHover}
          center={focus ? { value: focus.value, caption: focus.label, sub: `${pct(focus.value, total)}%` } : { value: total, caption: "Categorised", sub: `of ${data.applications} applications` }} />
        <Legend slices={slices} total={total} hover={hover} setHover={setHover} />
      </div>
    </Panel>
  );
}

function Donut({ slices, total, hover, setHover, center }: {
  slices: Slice[]; total: number; hover: string | null; setHover: (k: string | null) => void;
  center: { value: number; caption: string; sub: string };
}) {
  const reduce = useReducedMotion();
  const size = 208, stroke = 22, r = (size - stroke) / 2 - 6, C = 2 * Math.PI * r, gap = 3;
  const shown = slices.filter(s => s.value > 0);
  let offset = 0;
  return (
    <div className="relative mx-auto size-52">
      <svg viewBox={`0 0 ${size} ${size}`} className="size-full -rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth={stroke} className="stroke-slate-200/60 dark:stroke-white/[0.06]" />
        {total > 0 && shown.map((s, i) => {
          const len = (s.value / total) * C;
          const dash = Math.max(0.001, len - (shown.length > 1 ? gap : 0));
          const start = offset; offset += len;
          const dim = hover && hover !== s.key;
          return <motion.circle key={s.key} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={s.color} strokeLinecap="butt"
            onPointerEnter={() => setHover(s.key)} onPointerLeave={() => setHover(null)} className="cursor-pointer"
            strokeDashoffset={-start} initial={{ strokeDasharray: `0 ${C}` }} animate={{ strokeDasharray: `${dash} ${C}`, opacity: dim ? 0.3 : 1, strokeWidth: hover === s.key ? stroke + 6 : stroke }}
            transition={{ strokeDasharray: { duration: reduce ? 0 : 0.8, delay: reduce ? 0 : 0.15 + i * 0.14, ease }, opacity: { duration: 0.25 }, strokeWidth: { type: "spring", stiffness: 380, damping: 24 } }} />;
        })}
      </svg>
      <div className="pointer-events-none absolute inset-0 grid place-content-center text-center">
        <motion.p key={center.caption} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} className="text-4xl font-semibold tracking-tight tabular-nums">{center.value}</motion.p>
        <p className="mt-0.5 text-xs font-medium text-slate-600">{center.caption}</p>
        <p className="text-[12px] text-slate-400">{center.sub}</p>
      </div>
    </div>
  );
}

function Legend({ slices, total, hover, setHover }: { slices: Slice[]; total: number; hover: string | null; setHover: (k: string | null) => void }) {
  return (
    <ul className="space-y-1">
      {slices.map(s => (
        <li key={s.key}>
          <Link href={s.href} onPointerEnter={() => setHover(s.key)} onPointerLeave={() => setHover(null)} onFocus={() => setHover(s.key)} onBlur={() => setHover(null)}
            className={cn("group flex items-center gap-3 rounded-xl px-3 py-2 transition", hover === s.key ? "bg-slate-100/80 dark:bg-white/[0.06]" : "hover:bg-slate-100/60", hover && hover !== s.key && "opacity-55")}>
            <span aria-hidden className="size-2.5 shrink-0 rounded-full ring-2 ring-[color-mix(in_oklab,var(--c)_22%,transparent)]" style={{ ...tint(s.color), background: s.color }} />
            <span className="min-w-0 flex-1 truncate text-sm">{s.label}</span>
            <span className="text-sm font-semibold tabular-nums">{s.value}</span>
            <span className="w-10 text-right text-xs tabular-nums text-slate-400">{pct(s.value, total)}%</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

/* ---------------------------------------------------------------- human outcomes */

function Outcomes({ data, link }: { data: Metrics; link: Linker }) {
  const reduce = useReducedMotion();
  const slices: Slice[] = Object.entries(decisionTones).map(([key, tone]) => ({
    key, label: tone.label, color: tone.color, value: data.decisions[key] || 0, href: link({ decision: key }),
  }));
  const total = slices.reduce((sum, s) => sum + s.value, 0);
  const reviewed = total - (data.decisions.not_reviewed || 0);
  const rate = pct(reviewed, total);
  const shown = slices.filter(s => s.value > 0);
  return (
    <Panel title="Human outcomes" subtitle="Latest recorded decision per application.">
      <div className="mt-6 flex items-end justify-between gap-4">
        <div>
          <p className="text-[12px] font-medium uppercase tracking-[0.12em] text-slate-400">Reviewed by staff</p>
          <p className="mt-1 text-4xl font-semibold tracking-tight tabular-nums">{rate}<span className="text-xl text-slate-400">%</span></p>
        </div>
        <p className="pb-1.5 text-sm tabular-nums text-slate-500">{reviewed} of {total}</p>
      </div>
      <div role="img" aria-label={slices.map(s => `${s.label} ${s.value}`).join(", ")} className="mt-4 flex h-3.5 gap-[3px] overflow-hidden rounded-full bg-slate-200/60 dark:bg-white/[0.06]">
        {shown.map((s, i) => <motion.span key={s.key} className="h-full first:rounded-l-full last:rounded-r-full" style={{ background: s.color }}
          initial={{ flexGrow: 0 }} animate={{ flexGrow: s.value }} transition={{ duration: reduce ? 0 : 0.9, delay: reduce ? 0 : 0.2 + i * 0.08, ease }} />)}
      </div>
      <ul className="mt-5 grid grid-cols-2 gap-2.5">
        {slices.map(s => (
          <li key={s.key}>
            <Link href={s.href} style={tint(s.color)} className="group relative block overflow-hidden rounded-2xl bg-[color-mix(in_oklab,var(--c)_7%,transparent)] p-3.5 ring-1 ring-inset ring-[color-mix(in_oklab,var(--c)_18%,transparent)] transition hover:bg-[color-mix(in_oklab,var(--c)_12%,transparent)] dark:bg-[color-mix(in_oklab,var(--c)_12%,transparent)]">
              <span className="flex items-center gap-2 text-xs font-medium text-slate-600"><span aria-hidden className="size-2 rounded-full" style={{ background: s.color }} />{s.label}</span>
              <span className="mt-2 flex items-baseline justify-between gap-2">
                <span className="text-2xl font-semibold tracking-tight tabular-nums">{s.value}</span>
                <span className="text-xs tabular-nums text-slate-400">{pct(s.value, total)}%</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/* ---------------------------------------------------------------- by vacancy */

/** Colour tracks volume: quieter vacancies sit at teal, the busiest at deep violet. */
const RAMP = ["#14b8a6", "#0ea5e9", "#6366f1", "#7c3aed"];
const RAMP_DARK = ["#5eead4", "#7dd3fc", "#a5b4fc", "#c4b5fd"];
const ramp = (stops: string[], t: number) => {
  const x = Math.min(1, Math.max(0, t)) * (stops.length - 1), i = Math.min(stops.length - 2, Math.floor(x)), f = x - i;
  return `color-mix(in oklch, ${stops[i]} ${Math.round((1 - f) * 100)}%, ${stops[i + 1]})`;
};
const GLIDE = { type: "spring", stiffness: 380, damping: 34 } as const;
const PLOT = 224, HEAD = 32, TIP_W = 208, TIP_H = 134;
const DASH = "bg-[repeating-linear-gradient(90deg,currentColor_0_5px,transparent_5px_9px)]";

function ByVacancy({ data }: { data: Metrics }) {
  const reduce = useReducedMotion();
  const id = useId();
  const wrap = useRef<HTMLDivElement>(null);
  const links = useRef<(HTMLAnchorElement | null)[]>([]);
  const seen = useInView(wrap, { once: true, amount: 0.25 });
  const [width, setWidth] = useState(0);
  const [active, setActive] = useState<number | null>(null);
  const [focus, setFocus] = useState(0);
  const [order, setOrder] = useState<"busiest" | "az">("busiest");
  const hasRows = data.by_vacancy.length > 0;
  useEffect(() => {
    const el = wrap.current; if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    ro.observe(el); return () => ro.disconnect();
  }, [hasRows]);
  const rows = useMemo(() => [...data.by_vacancy].sort((a, b) => order === "az" ? a.title.localeCompare(b.title) : b.count - a.count || a.title.localeCompare(b.title)), [data.by_vacancy, order]);
  const rank = useMemo(() => new Map([...data.by_vacancy].sort((a, b) => b.count - a.count).map((v, i) => [v.vacancy_id, i + 1])), [data.by_vacancy]);
  const total = rows.reduce((sum, v) => sum + v.count, 0);
  const max = Math.max(...rows.map(v => v.count), 1);
  const step = Math.max(1, Math.ceil(max / 4));
  const top = step * Math.ceil(max / step);
  const ticks = Array.from({ length: top / step + 1 }, (_, i) => i * step);
  const avg = rows.length ? total / rows.length : 0;
  const slot = rows.length ? width / rows.length : 0;
  const bar = slot ? Math.min(slot * 0.62, 64) : 0;
  // Names fit under columns only when each slot is wide enough; otherwise numbered slots + tooltip.
  const named = slot >= 72;
  const tone = (count: number) => ({ "--c": ramp(RAMP, count / max), "--d": ramp(RAMP_DARK, count / max) }) as CSSProperties;
  const spring = reduce ? { duration: 0 } : GLIDE;
  const cur = active === null ? null : rows[active] ?? null;
  const tip = { x: 0, y: 0 };
  if (cur && active !== null) {
    // Sit beside the column when there is room; on narrow plots float above it instead.
    const center = (active + 0.5) * slot, toRight = active < rows.length / 2, barTop = HEAD + PLOT * (1 - cur.count / top);
    const x = toRight ? center + bar / 2 + 10 : center - bar / 2 - 10 - TIP_W;
    const beside = x >= 0 && x + TIP_W <= width;
    tip.x = Math.min(Math.max(0, beside ? x : center - TIP_W / 2), Math.max(0, width - TIP_W));
    tip.y = beside ? Math.min(Math.max(0, barTop - 6), HEAD + PLOT - TIP_H) : Math.max(0, barTop - TIP_H - 10);
  }
  const pick = (e: PointerEvent<HTMLDivElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    setActive(Math.min(rows.length - 1, Math.max(0, Math.floor(((e.clientX - r.left) / r.width) * rows.length))));
  };
  const onKey = (e: KeyboardEvent<HTMLOListElement>) => {
    const next = ({ ArrowRight: focus + 1, ArrowLeft: focus - 1, Home: 0, End: rows.length - 1 } as Record<string, number>)[e.key];
    if (next === undefined) return;
    e.preventDefault();
    const i = Math.min(rows.length - 1, Math.max(0, next));
    setFocus(i); links.current[i]?.focus();
  };
  const tabbable = Math.min(focus, rows.length - 1);
  const plural = (n: number) => n === 1 ? "application" : "applications";
  return (
    <Panel title="Applications by vacancy" subtitle="Up to 12 busiest vacancies; totals above include every matching application."
      aside={total ? (
        <div className="flex flex-wrap items-center gap-4">
          <p className="text-sm text-slate-500"><RollingNumber value={total} className="mr-1.5 text-lg font-semibold tabular-nums text-slate-900" />{plural(total)}</p>
          <div role="radiogroup" aria-label="Sort vacancies" className="flex rounded-full bg-slate-100 p-0.5 text-xs ring-1 ring-inset ring-slate-200/60 dark:bg-white/[0.05] dark:ring-white/10">
            {(["busiest", "az"] as const).map(k => (
              <button key={k} type="button" role="radio" aria-checked={order === k} onClick={() => { setOrder(k); setActive(null); }}
                className={cn("relative rounded-full px-3 py-1 font-medium outline-none transition-colors focus-visible:ring-2 focus-visible:ring-brand-400", order === k ? "text-slate-900" : "text-slate-500 hover:text-slate-700")}>
                {order === k && <motion.span layoutId={`${id}-sort`} transition={spring} className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-slate-200/80 dark:bg-white/10 dark:ring-white/10" />}
                <span className="relative">{k === "busiest" ? "Busiest" : "A–Z"}</span>
              </button>
            ))}
          </div>
        </div>
      ) : undefined}>
      {rows.length ? (
        <>
          <div className="mt-4 flex gap-3">
            <div aria-hidden className="relative w-6 shrink-0" style={{ height: HEAD + PLOT }}>
              <div className="absolute inset-x-0 bottom-0" style={{ height: PLOT }}>
                {ticks.map(t => <span key={t} className="absolute right-0 translate-y-1/2 text-[12px] tabular-nums text-slate-400" style={{ bottom: `${(t / top) * 100}%` }}>{t}</span>)}
              </div>
            </div>
            <div ref={wrap} className="relative min-w-0 flex-1" onPointerMove={pick} onPointerLeave={() => setActive(null)}>
              <div aria-hidden className="pointer-events-none absolute inset-x-0" style={{ top: HEAD, height: PLOT }}>
                {ticks.map(t => <span key={t} className={cn("absolute inset-x-0 border-t", t === 0 ? "border-slate-300 dark:border-white/20" : "border-dashed border-slate-200/80 dark:border-white/[0.07]")} style={{ bottom: `${(t / top) * 100}%` }} />)}
                <motion.span className={cn("absolute inset-x-0 h-px origin-left text-slate-400 dark:text-white/35", DASH)} style={{ bottom: `${(avg / top) * 100}%` }}
                  initial={{ scaleX: 0 }} animate={{ scaleX: seen ? 1 : 0 }} transition={{ duration: reduce ? 0 : 1, delay: reduce ? 0 : 0.7, ease }} />
              </div>
              <ol className="relative flex" onKeyDown={onKey}>
                {rows.map((v, i) => {
                  const on = active === i, dim = active !== null && !on, h = (v.count / top) * PLOT;
                  return (
                    <motion.li key={v.vacancy_id} layout={reduce ? false : "position"} transition={spring} className="relative flex min-w-0 flex-1 flex-col items-center" style={tone(v.count)}>
                      {on && <motion.span layoutId={`${id}-spot`} transition={spring} aria-hidden className="absolute inset-x-[6%] -bottom-1 top-1 rounded-2xl bg-slate-900/[0.035] ring-1 ring-inset ring-slate-900/[0.04] dark:bg-white/[0.045] dark:ring-white/[0.06]" />}
                      <div className="relative flex w-full items-end justify-center" style={{ height: HEAD + PLOT }}>
                        <motion.span aria-hidden className="absolute inset-x-0 text-center text-xs font-semibold tabular-nums text-slate-700 [text-shadow:0_0_3px_var(--color-surface-solid),0_0_6px_var(--color-surface-solid)]"
                          initial={{ opacity: 0, bottom: h + 6 }} animate={{ opacity: seen ? (dim ? 0.3 : 1) : 0, bottom: h + 6 }}
                          transition={{ bottom: spring, opacity: { duration: reduce ? 0 : 0.35, delay: reduce || dim || on ? 0 : 0.45 + i * 0.06 } }}>
                          <RollingNumber value={v.count} delay={450 + i * 60} />
                        </motion.span>
                        <Link ref={el => { links.current[i] = el; }} href={`/staff/resumes?vacancy_id=${v.vacancy_id}`} tabIndex={i === tabbable ? 0 : -1}
                          aria-label={`${v.title}: ${v.count} ${plural(v.count)}, ${pct(v.count, total)}% of total, rank ${rank.get(v.vacancy_id)} of ${rows.length}`}
                          onFocus={() => { setActive(i); setFocus(i); }} onBlur={() => setActive(null)}
                          className="relative flex h-full items-end rounded-t-[10px] outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-4 focus-visible:ring-offset-transparent"
                          style={{ width: bar || "62%" }}>
                          <motion.span className={cn("relative block w-full origin-bottom overflow-hidden rounded-t-[10px] bg-[linear-gradient(to_top,color-mix(in_oklch,var(--c)_86%,black),var(--c))] transition-[opacity,box-shadow,filter] duration-300 dark:bg-[linear-gradient(to_top,color-mix(in_oklch,var(--d)_72%,#1e1b28),var(--d))]",
                            on && "shadow-[0_14px_32px_-10px_var(--c)] brightness-110 dark:shadow-[0_14px_32px_-10px_var(--d)]", dim && "opacity-30")}
                            initial={{ height: h, scaleY: 0 }} animate={{ height: h, scaleY: seen ? 1 : 0 }}
                            transition={{ height: spring, scaleY: reduce ? { duration: 0 } : { type: "spring", stiffness: 120, damping: 17, mass: 0.9, delay: 0.15 + i * 0.06 } }}>
                            <span className="absolute inset-x-0 top-0 h-2/5 bg-gradient-to-b from-white/30 to-transparent dark:from-white/20" />
                          </motion.span>
                        </Link>
                      </div>
                      <div aria-hidden className={cn("relative mt-2.5 w-full min-w-0 px-1 text-center text-[12px] leading-4 transition-colors", on ? "font-medium text-slate-900" : "text-slate-500")}>
                        {named ? <span className="line-clamp-2 break-words">{v.title}</span> : <span className="tabular-nums">{String(i + 1).padStart(2, "0")}</span>}
                      </div>
                    </motion.li>
                  );
                })}
              </ol>
              <AnimatePresence>
                {cur && (
                  <motion.div key="tip" role="presentation" style={tone(cur.count)}
                    className="pointer-events-none absolute left-0 top-0 z-20 rounded-2xl border border-slate-200/80 bg-white/95 p-3 shadow-xl shadow-slate-900/10 backdrop-blur-md dark:border-white/10 dark:bg-[#1e1b28]/95 dark:shadow-black/40"
                    initial={{ opacity: 0, scale: 0.94, x: tip.x, y: tip.y }} animate={{ opacity: 1, scale: 1, x: tip.x, y: tip.y }}
                    exit={{ opacity: 0, scale: 0.96, transition: { duration: 0.15 } }} transition={spring}>
                    <div style={{ width: TIP_W - 26 }}>
                      <div className="flex items-center gap-2">
                        <span className="size-2.5 shrink-0 rounded-full bg-(--c) ring-2 ring-[color-mix(in_oklch,var(--c)_25%,transparent)] dark:bg-(--d) dark:ring-[color-mix(in_oklch,var(--d)_25%,transparent)]" />
                        <p className="truncate text-xs font-semibold text-slate-900">{cur.title}</p>
                      </div>
                      <p className="mt-2 flex items-baseline gap-1.5"><RollingNumber value={cur.count} delay={0} className="text-2xl font-semibold tracking-tight tabular-nums text-slate-900" /><span className="text-xs text-slate-500">{plural(cur.count)}</span></p>
                      <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100 dark:bg-white/10">
                        <motion.div className="h-full rounded-full bg-(--c) dark:bg-(--d)" initial={{ width: 0 }} animate={{ width: `${pct(cur.count, total)}%` }} transition={spring} />
                      </div>
                      <p className="mt-1.5 flex justify-between text-[12px] tabular-nums text-slate-500"><span>{pct(cur.count, total)}% of total</span><span>Rank {rank.get(cur.vacancy_id)} of {rows.length}</span></p>
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          </div>
          <div className="mt-5 flex flex-wrap items-center justify-between gap-3 border-t border-slate-200/70 pt-3 text-[12px] text-slate-500 dark:border-white/10">
            <span className="inline-flex items-center gap-2"><span aria-hidden className={cn("h-px w-6 text-slate-400 dark:text-white/35", DASH)} />Average <strong className="font-semibold tabular-nums text-slate-700">{Number.isInteger(avg) ? avg : avg.toFixed(1)}</strong> per vacancy</span>
            <span className="inline-flex items-center gap-2">Fewer<span aria-hidden className="h-1.5 w-20 rounded-full bg-[linear-gradient(90deg,#14b8a6,#0ea5e9,#6366f1,#7c3aed)] dark:bg-[linear-gradient(90deg,#5eead4,#7dd3fc,#a5b4fc,#c4b5fd)]" />More</span>
          </div>
          <table className="sr-only"><caption>Applications by vacancy</caption><thead><tr><th>Vacancy</th><th>Applications</th><th>Share</th></tr></thead>
            <tbody>{rows.map(v => <tr key={v.vacancy_id}><td>{v.title}</td><td>{v.count}</td><td>{pct(v.count, total)}%</td></tr>)}</tbody></table>
        </>
      ) : <Empty />}
    </Panel>
  );
}
