"use client";
import { useEffect, useMemo, useRef, useState, type CSSProperties, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import Link from "next/link";
import { motion, useReducedMotion } from "motion/react";
import { ArrowUpRight, BriefcaseBusiness, Flag, Hourglass, RefreshCw, TriangleAlert, UserRoundCheck, UsersRound } from "lucide-react";
import { adminRequest } from "@/lib/admin-api";
import { Item, RollingNumber, Stagger } from "@/components/ui/motion";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { decisionTones, recommendationTones } from "@/components/ui/tones";
import { DateRangePicker } from "@/components/ui/date-range-picker";

type Metrics = {
  applications: number;
  active_vacancies: number;
  pending_approvals: number;
  awaiting_review: number;
  shortlisted: number;
  priority_review: number;
  failed_jobs: number;
  processing_jobs: number;
  recommendations: Record<string, number>;
  decisions: Record<string, number>;
  by_vacancy: { vacancy_id: number; title: string; count: number }[];
  trend: { date: string; count: number }[];
  start_date: string;
  end_date: string;
  timezone: string;
};
type Slice = { key: string; label: string; color: string; value: number; href: string };

const ease = [0.22, 1, 0.36, 1] as const;
const LINE = "#6d5ce8";
const pct = (value: number, total: number) => (total ? Math.round((value / total) * 100) : 0);
const tint = (hex: string) => ({ "--c": hex }) as CSSProperties;

export function WorkspaceDashboard({ vacancies }: { vacancies: { id: number; title: string }[] }) {
  const [data, setData] = useState<Metrics | null>(null),
    [error, setError] = useState(""),
    [busy, setBusy] = useState(true),
    [refresh, setRefresh] = useState(0);
  const [vacancy, setVacancy] = useState(""),
    [start, setStart] = useState(""),
    [end, setEnd] = useState("");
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
  const scope = vacancy ? `vacancy_id=${vacancy}&` : "";
  const field = cn(inputClass, "mt-1.5 h-10 rounded-xl text-sm");

  return (
    <section aria-label="Recruitment dashboard" className="mt-8 space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-brand-600">Your workload</p>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight">Recruitment overview</h2>
          <p className="mt-1 text-sm text-slate-500">Live records from your assigned vacancies · Asia/Kuala_Lumpur</p>
        </div>
        <button className={buttonClass({ variant: "soft", size: "sm" })} onClick={() => { setBusy(true); setRefresh(n => n + 1); }} aria-label="Refresh dashboard">
          <RefreshCw className={busy ? "animate-spin" : ""} />Refresh
        </button>
      </div>
      <div className={cn(cardClass, "relative z-20 flex flex-wrap items-end gap-3 p-4")}>
        <label className="min-w-48 flex-1 text-xs font-medium text-slate-600">Vacancy
          <select value={vacancy} onChange={e => { setBusy(true); setVacancy(e.target.value); }} className={field}>
            <option value="">All assigned vacancies</option>
            {vacancies.map(v => <option value={v.id} key={v.id}>{v.title}</option>)}
          </select>
        </label>
        <div className="w-full text-xs font-medium text-slate-600 sm:w-80">
          <span aria-hidden>Date range</span>
          <DateRangePicker className="mt-1.5" start={start} end={end} onChange={(from, through) => { if (from === start && through === end) return; setBusy(true); setStart(from); setEnd(through); }} />
        </div>
      </div>
      {error && <p role="alert" className="rounded-xl bg-red-50 p-4 text-sm text-red-700 dark:bg-red-950/30">{error}</p>}
      {!data && !error && <p role="status" className="p-8 text-center text-slate-500">Loading workload…</p>}
      {data && (
        <div aria-busy={busy} className={cn("space-y-5 transition-opacity", busy && "opacity-60")}>
          <Kpis data={data} />
          <Activity data={data} />
          <div className="grid gap-5 lg:grid-cols-2">
            <Recommendations data={data} scope={scope} />
            <Outcomes data={data} scope={scope} />
          </div>
          <ByVacancy data={data} />
          <p className="text-xs leading-5 text-slate-500">
            Application counts use the submission-date filter and latest recommendation/decision. Job counts use job creation dates.
            Active vacancies and draft configurations are current, independent of dates. Chart links open current review lists; they do
            not carry the date filter. Eligibility, weighted points and DISC/IQ remain separate.
          </p>
        </div>
      )}
    </section>
  );
}

/* ---------------------------------------------------------------- KPI tiles */

function Kpis({ data }: { data: Metrics }) {
  const share = (n: number) => `${pct(n, data.applications)}% of applications`;
  const tiles = [
    { label: "Applications", value: data.applications, icon: UsersRound, hex: "#6d5ce8", href: "/staff/resumes", note: "In the selected period" },
    { label: "Awaiting review", value: data.awaiting_review, icon: Hourglass, hex: "#d97706", href: "/staff/resumes", note: share(data.awaiting_review) },
    { label: "Priority review", value: data.priority_review, icon: Flag, hex: "#0284c7", href: "/staff/resumes", note: share(data.priority_review) },
    { label: "Shortlisted", value: data.shortlisted, icon: UserRoundCheck, hex: "#059669", href: "/staff/resumes", note: share(data.shortlisted) },
    { label: "Active vacancies", value: data.active_vacancies, icon: BriefcaseBusiness, hex: "#a21caf", href: "/staff/vacancies", note: `${data.pending_approvals} draft${data.pending_approvals === 1 ? "" : "s"} awaiting approval` },
    { label: "Failed jobs", value: data.failed_jobs, icon: TriangleAlert, hex: "#dc2626", href: "/staff/resumes", note: `${data.processing_jobs} queued or running` },
  ];
  return (
    <Stagger className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6" gap={0.05}>
      {tiles.map(t => (
        <Item key={t.label} lift className={cn(cardClass, "relative overflow-hidden")}><div style={tint(t.hex)} className="group relative h-full p-4">
          <span aria-hidden className="pointer-events-none absolute -right-8 -top-10 size-28 rounded-full bg-[color-mix(in_oklab,var(--c)_14%,transparent)] blur-2xl transition-opacity duration-500 group-hover:opacity-100 sm:opacity-60" />
          <div className="relative flex items-center justify-between">
            {/* Enamel medallion: hairline gradient rim, soft tinted face, top light and a fine inner keyline. */}
            <span aria-hidden className="rounded-[0.9rem] bg-[linear-gradient(150deg,color-mix(in_oklab,var(--c)_55%,white),color-mix(in_oklab,var(--c)_12%,transparent)_70%)] p-px shadow-[0_10px_20px_-12px_var(--c)] transition-transform duration-500 group-hover:-translate-y-0.5 dark:bg-[linear-gradient(150deg,color-mix(in_oklab,var(--c)_70%,white),color-mix(in_oklab,var(--c)_15%,transparent)_70%)]">
              <span className="relative grid size-10 place-items-center overflow-hidden rounded-[calc(0.9rem-1px)] bg-[linear-gradient(160deg,color-mix(in_oklab,var(--c)_6%,white),color-mix(in_oklab,var(--c)_16%,white))] text-[color-mix(in_oklab,var(--c)_88%,black)] dark:bg-[linear-gradient(160deg,color-mix(in_oklab,var(--c)_26%,#1e1b28),color-mix(in_oklab,var(--c)_12%,#1e1b28))] dark:text-[color-mix(in_oklab,var(--c)_45%,white)]">
                <span className="absolute inset-x-1 top-0 h-1/2 rounded-b-[50%] bg-gradient-to-b from-white/70 to-transparent dark:from-white/10" />
                <span className="absolute inset-[3px] rounded-[calc(0.9rem-4px)] ring-1 ring-inset ring-[color-mix(in_oklab,var(--c)_14%,transparent)]" />
                <t.icon className="relative size-[18px]" strokeWidth={1.6} />
              </span>
            </span>
            <ArrowUpRight aria-hidden className="size-4 text-slate-300 transition duration-300 group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-slate-600" />
          </div>
          <p className="relative mt-4 text-xs font-medium text-slate-500">{t.label}</p>
          <p className="relative mt-1 text-3xl font-semibold tracking-tight tabular-nums"><RollingNumber value={t.value} /></p>
          <p className="relative mt-1.5 truncate text-[11px] text-slate-400">{t.note}</p>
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
    { label: "Busiest day", value: peak && peak.count ? <span className="inline-flex items-center gap-2.5">{dayLabel(peak.date)}<span className="rounded-full bg-brand-50 px-2 py-0.5 text-[11px] font-medium tracking-normal text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-white/[0.06] dark:text-[#cfc6ff] dark:ring-white/10">{peak.count} {peak.count === 1 ? "application" : "applications"}</span></span> : "—" },
  ];
  return (
    <Panel title="Application activity" subtitle={`${dayLabel(data.start_date, true)} – ${dayLabel(data.end_date, true)} · submissions per day`}
      aside={<dl className="flex flex-wrap gap-x-7 gap-y-2">{stats.map(s => <div key={s.label}><dt className="text-[11px] font-medium uppercase tracking-[0.12em] text-slate-400">{s.label}</dt><dd className="mt-0.5 text-lg font-semibold tabular-nums tracking-tight">{s.value}</dd></div>)}</dl>}>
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
  const H = 240, pad = { top: 16, right: 12, bottom: 28, left: 34 };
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
            <text x={pad.left - 10} y={y(t)} dy="0.32em" textAnchor="end" className="fill-slate-400 text-[11px] tabular-nums">{t}</text>
          </g>)}
          {days.map((d, i) => (i % labelEvery === 0 || i === last) && (i === last || last - i >= labelEvery * 0.6) &&
            <text key={d.date} x={x(i)} y={H - 6} textAnchor={i === 0 && days.length > 1 ? "start" : i === last && days.length > 1 ? "end" : "middle"} className="fill-slate-400 text-[11px]">{dayLabel(d.date)}</text>)}
          {area && <motion.path d={area} fill="url(#activity-area)" initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.9, delay: reduce ? 0 : 0.5 }} />}
          {line && <motion.path d={line} fill="none" stroke="url(#activity-line)" strokeWidth={2.25} strokeLinecap="round" strokeLinejoin="round"
            initial={{ pathLength: reduce ? 1 : 0 }} animate={{ pathLength: 1 }} transition={{ duration: 1.3, ease }} />}
          {days.length === 1 && <circle cx={pts[0][0]} cy={pts[0][1]} r={5} fill={LINE} />}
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

function Recommendations({ data, scope }: { data: Metrics; scope: string }) {
  const slices: Slice[] = Object.entries(recommendationTones).map(([key, tone]) => ({
    key, label: tone.label, color: tone.color, value: data.recommendations[key] || 0, href: `/staff/resumes?${scope}recommendation=${key}`,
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
        <p className="text-[11px] text-slate-400">{center.sub}</p>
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

function Outcomes({ data, scope }: { data: Metrics; scope: string }) {
  const reduce = useReducedMotion();
  const slices: Slice[] = Object.entries(decisionTones).map(([key, tone]) => ({
    key, label: tone.label, color: tone.color, value: data.decisions[key] || 0, href: `/staff/resumes?${scope}decision=${key}`,
  }));
  const total = slices.reduce((sum, s) => sum + s.value, 0);
  const reviewed = total - (data.decisions.not_reviewed || 0);
  const rate = pct(reviewed, total);
  const shown = slices.filter(s => s.value > 0);
  return (
    <Panel title="Human outcomes" subtitle="Latest recorded decision per application.">
      <div className="mt-6 flex items-end justify-between gap-4">
        <div>
          <p className="text-[11px] font-medium uppercase tracking-[0.12em] text-slate-400">Reviewed by staff</p>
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

function ByVacancy({ data }: { data: Metrics }) {
  const reduce = useReducedMotion();
  const max = Math.max(...data.by_vacancy.map(v => v.count), 1);
  const total = data.by_vacancy.reduce((sum, v) => sum + v.count, 0);
  return (
    <Panel title="Applications by vacancy" subtitle="Up to 12 busiest vacancies; totals above include every matching application.">
      {data.by_vacancy.length ? (
        <ol className="mt-5 grid gap-x-10 gap-y-1 md:grid-cols-2">
          {data.by_vacancy.map((v, i) => (
            <li key={v.vacancy_id}>
              <Link href={`/staff/resumes?vacancy_id=${v.vacancy_id}`} className="group flex items-center gap-4 rounded-xl px-2 py-2.5 transition hover:bg-slate-100/60">
                <span className="w-6 shrink-0 font-serif text-base italic tabular-nums text-slate-400">{String(i + 1).padStart(2, "0")}</span>
                <span className="min-w-0 flex-1">
                  <span className="flex items-baseline justify-between gap-3">
                    <span className="truncate text-sm font-medium group-hover:underline">{v.title}</span>
                    <span className="shrink-0 text-sm tabular-nums"><strong className="font-semibold">{v.count}</strong><span className="ml-1.5 text-xs text-slate-400">{pct(v.count, total)}%</span></span>
                  </span>
                  <span className="mt-2 block h-1.5 overflow-hidden rounded-full bg-slate-200/60 dark:bg-white/[0.06]">
                    <motion.span className="block h-full rounded-full bg-[linear-gradient(90deg,#8b7cf6,#6d5ce8)]" initial={{ width: 0 }} animate={{ width: `${(v.count / max) * 100}%` }}
                      transition={{ duration: reduce ? 0 : 0.9, delay: reduce ? 0 : 0.15 + i * 0.05, ease }} />
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ol>
      ) : <Empty />}
    </Panel>
  );
}
