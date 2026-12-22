"use client";
import Link from "next/link";
import { useRef, useState } from "react";
import { Check, Globe, Inbox, RefreshCw } from "lucide-react";
import { DateRangePicker } from "@/components/ui/date-range-picker";
import { cardClass, cn } from "@/components/ui/styles";

/** Dates are plain "YYYY-MM-DD" strings in UTC arithmetic, matching the date range picker's presets. */
const DAY = 86_400_000;
export const localToday = () => { const now = new Date(); return new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())).toISOString().slice(0, 10); };
export const daysBack = (today: string, days: number) => new Date(Date.parse(`${today}T00:00:00Z`) - days * DAY).toISOString().slice(0, 10);
/** Quick periods; 30 days is the server default, sent as an empty range. */
export const PERIODS = [{ key: "7d", days: 7 }, { key: "30d", days: 30 }, { key: "90d", days: 90 }] as const;
const DOTS = ["#8b5cf6", "#f59e0b", "#0ea5e9", "#10b981", "#d946ef", "#6366f1", "#f43f5e", "#14b8a6"];

type Vacancy = { id: number; title: string; is_external?: boolean };
export type ScopeNote = { assigned: number; hidden: number; admin: boolean };

/**
 * Workspace sidebar: the period as quick chips (plus a custom range), then the vacancy list, which is also the
 * vacancy filter. Each row shows its applications in the selected period.
 */
export function WorkspaceScope({ vacancies, vacancy, onVacancy, start, end, onRange, counts, total, timezone, busy, onRefresh, note }: {
  vacancies: Vacancy[]; vacancy: string; onVacancy: (id: string) => void;
  start: string; end: string; onRange: (start: string, end: string) => void;
  counts: Record<number, number> | null; total: number | null; timezone?: string;
  busy: boolean; onRefresh: () => void; note: ScopeNote;
}) {
  const today = localToday();
  // "Custom" only opens the range picker; the data changes once a range is picked there.
  const [custom, setCustom] = useState(false);
  // "Custom" opens the calendar straight away: on click/tap, or after a short mouse hover (so passing over it doesn't).
  const [openSignal, setOpenSignal] = useState(0);
  const hoverTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const openCustom = () => { clearTimeout(leaveTimer.current); setCustom(true); setOpenSignal(n => n + 1); };
  // Moving the mouse away from the period controls and the calendar closes it; a short grace period lets the
  // pointer cross the gap between the field and the calendar.
  const [closeSignal, setCloseSignal] = useState(0);
  const leaveTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const periodPointer = {
    onPointerEnter: () => clearTimeout(leaveTimer.current),
    onPointerLeave: (e: React.PointerEvent) => { if (e.pointerType === "mouse") leaveTimer.current = setTimeout(() => setCloseSignal(n => n + 1), 300); },
  };
  const preset = !start && !end ? "30d" : PERIODS.find(p => p.key !== "30d" && end === today && start === daysBack(today, p.days - 1))?.key;
  const period = custom || !preset ? "custom" : preset;
  const choose = (key: string) => {
    if (key === "custom") { openCustom(); return; }
    setCustom(false); setOpenSignal(0);
    const days = PERIODS.find(p => p.key === key)!.days;
    if (days === 30) onRange("", ""); else onRange(daysBack(today, days - 1), today);
  };
  const rows: { id: string; title: string; external?: boolean; count: number | null; dot?: string }[] = [
    { id: "", title: "All active vacancies", count: total },
    ...vacancies.map((v, index) => ({ id: String(v.id), title: v.title, external: v.is_external, count: counts ? counts[v.id] ?? 0 : null, dot: DOTS[index % DOTS.length] })),
  ];

  return <section aria-label="Dashboard scope" className={cn(cardClass, "relative z-20 p-4")}>
    <div className="flex items-center justify-between px-1">
      <h2 id="period-heading" className="text-[13px] font-medium text-slate-500">Period</h2>
      <button type="button" onClick={onRefresh} aria-label="Refresh dashboard" title="Refresh"
        className="-mr-1 grid size-8 place-items-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:hover:bg-white/[0.06] dark:hover:text-white">
        <RefreshCw aria-hidden className={cn("size-4", busy && "animate-spin")} />
      </button>
    </div>
    <div {...periodPointer}>
    <div role="group" aria-labelledby="period-heading" className="mt-1.5 grid grid-cols-4 gap-1 rounded-full bg-slate-100 p-1 dark:bg-white/[0.06]">
      {[...PERIODS.map(p => p.key), "custom"].map(key => <button key={key} type="button" aria-pressed={period === key} onClick={() => { clearTimeout(hoverTimer.current); choose(key); }}
        {...(key === "custom" ? { "aria-haspopup": "dialog" as const,
          onPointerEnter: (e: React.PointerEvent) => { if (e.pointerType === "mouse") hoverTimer.current = setTimeout(openCustom, 250); },
          onPointerLeave: () => clearTimeout(hoverTimer.current) } : {})}
        className={cn("rounded-full py-1.5 text-[13px] font-medium transition focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand-500",
          period === key ? "bg-white text-slate-900 shadow-sm ring-1 ring-black/5 dark:bg-white/15 dark:text-white dark:ring-white/10" : "text-slate-500 hover:text-slate-900 dark:hover:text-white")}>
        {key === "custom" ? "Custom" : key}</button>)}
    </div>
    {period === "custom" && <DateRangePicker align="left" className="mt-2" start={start} end={end} onChange={onRange} openSignal={openSignal} closeSignal={closeSignal} showPreset={false} />}
    </div>

    <h2 id="vacancy-heading" className="mt-5 px-1 text-[13px] font-medium text-slate-500">Vacancy</h2>
    {vacancies.length ? <ul aria-labelledby="vacancy-heading" className="-mx-1 mt-2 max-h-[min(28rem,55dvh)] space-y-1 overflow-y-auto px-1 py-0.5">
      {rows.map(row => {
        const active = vacancy === row.id;
        return <li key={row.id || "all"}>
          <button type="button" aria-pressed={active} onClick={() => onVacancy(row.id)} title={row.title}
            className={cn("flex w-full items-center gap-3 rounded-full py-2 pl-2 pr-4 text-left transition focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand-500",
              active ? "bg-[#1c171d] text-white shadow-[0_8px_20px_-10px_rgb(28_23_29/0.6)] dark:bg-white dark:text-[#1c171d]" : "text-slate-800 hover:bg-slate-100 dark:hover:bg-white/[0.05]")}>
            <span aria-hidden className={cn("grid size-7 shrink-0 place-items-center rounded-full", active ? "bg-white/15 dark:bg-[#1c171d]/10" : "bg-slate-100 dark:bg-white/10")}>
              {active ? <Check className="size-3.5" strokeWidth={2.5} /> : <span className="size-1.5 rounded-full" style={{ background: row.dot ?? "#94a3b8" }} />}
            </span>
            <span className="min-w-0 flex-1 truncate text-[14px] font-medium">{row.title}</span>
            {row.external && <span title="External screening" className={cn("shrink-0", active ? "opacity-70" : "text-slate-400")}><Globe aria-hidden className="size-3.5" /><span className="sr-only">External screening</span></span>}
            <span className={cn("min-w-4 text-right text-[13px] tabular-nums", active ? "opacity-80" : "text-slate-500")}>
              {row.count ?? "–"}<span className="sr-only"> {row.count === 1 ? "application" : "applications"}</span>
            </span>
          </button>
        </li>;
      })}
    </ul> : <div className="px-3 pb-2 pt-4 text-center">
      <span aria-hidden className="mx-auto grid size-11 place-items-center rounded-2xl bg-slate-100 text-slate-400 dark:bg-white/[0.06]"><Inbox className="size-5" /></span>
      <p className="mt-3 text-sm font-medium text-slate-800">{note.assigned ? "No approved vacancies yet" : "No vacancies yet"}</p>
      <p className="mt-1 text-xs leading-5 text-slate-500">{note.assigned ? "Approved vacancies appear here." : note.admin ? "Vacancies created by anyone appear here." : "Vacancies you create appear here."}</p>
    </div>}

    <p className="mt-4 px-1 text-[12px] leading-5 text-slate-500">
      Dates follow {timezone ?? "your organisation's time zone"} · <Link href="/staff/vacancies" className="font-medium text-brand-600 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500">Manage vacancies</Link>
      {note.hidden > 0 && <><br />{note.hidden} draft or archived {note.hidden === 1 ? "vacancy is" : "vacancies are"} not listed.</>}
    </p>
  </section>;
}
