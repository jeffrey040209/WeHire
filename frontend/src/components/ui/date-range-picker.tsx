"use client";
import { AnimatePresence, motion } from "motion/react";
import { CalendarDays, ChevronDown, ChevronLeft, ChevronRight, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { cn } from "@/components/ui/styles";

/** Dates are plain "YYYY-MM-DD" strings; arithmetic runs in UTC so no time zone can shift a day. */
const DAY = 86_400_000;
const toTime = (iso: string) => Date.parse(`${iso}T00:00:00Z`);
const toIso = (time: number) => new Date(time).toISOString().slice(0, 10);
const addDays = (iso: string, days: number) => toIso(toTime(iso) + days * DAY);
const span = (a: string, b: string) => Math.round((toTime(b) - toTime(a)) / DAY) + 1;
const localToday = () => { const now = new Date(); return toIso(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate())); };
const label = (iso: string, year = true) => new Date(toTime(iso)).toLocaleDateString("en-GB", { timeZone: "UTC", day: "numeric", month: "short", ...(year ? { year: "numeric" } : {}) });
const monthStart = (iso: string) => `${iso.slice(0, 7)}-01`;
const shiftMonth = (first: string, by: number) => { const d = new Date(toTime(first)); d.setUTCMonth(d.getUTCMonth() + by); return toIso(d.getTime()); };
const WEEKDAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];

type Range = { start: string; end: string };

function presets(today: string): { label: string; range: Range | null }[] {
  const first = monthStart(today);
  const lastMonthStart = shiftMonth(first, -1);
  return [
    { label: "Last 7 days", range: { start: addDays(today, -6), end: today } },
    { label: "Last 30 days", range: null },
    { label: "Last 90 days", range: { start: addDays(today, -89), end: today } },
    { label: "This month", range: { start: first, end: today } },
    { label: "Last month", range: { start: lastMonthStart, end: addDays(first, -1) } },
    { label: "Last 12 months", range: { start: addDays(today, -364), end: today } },
  ];
}

/**
 * One control for a date range: quick presets plus a month calendar (click a start day, then an end day).
 * An empty range means the server default (last 30 days). Ranges are capped at `maxDays` and never pass today.
 */
export function DateRangePicker({ start, end, onChange, maxDays = 366, className, align = "right", openSignal = 0, closeSignal = 0, showPreset = true }: {
  start: string; end: string; onChange: (start: string, end: string) => void; maxDays?: number; className?: string;
  /** Edge of the field the calendar lines up with; "left" opens it rightwards (for fields in a left sidebar). */
  align?: "left" | "right";
  /** Each new non-zero value opens the calendar, so another control (e.g. a "Custom" chip) can open it directly. */
  openSignal?: number;
  /** Each new non-zero value closes the calendar without moving focus (e.g. the pointer moved away). */
  closeSignal?: number;
  /** Show the matching preset's name beside the dates; off where the field is narrow. */
  showPreset?: boolean;
}) {
  const today = localToday();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<{ start: string; end: string | null } | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [month, setMonth] = useState(monthStart(end || today));
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const dialogId = useId();

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);

  const show = () => {
    setDraft(start && end ? { start, end } : null); setHover(null);
    setMonth(monthStart(end || today)); setOpen(true);
  };
  // Open on request from outside (adjusting state during render, not in an effect).
  const [seenSignal, setSeenSignal] = useState(0);
  if (openSignal !== seenSignal) { setSeenSignal(openSignal); if (openSignal && !open) show(); }
  const [seenClose, setSeenClose] = useState(closeSignal);
  if (closeSignal !== seenClose) { setSeenClose(closeSignal); if (closeSignal && open) setOpen(false); }
  const close = () => { setOpen(false); trigger.current?.focus({ preventScroll: true }); };
  const commit = (range: Range | null) => { onChange(range?.start ?? "", range?.end ?? ""); close(); };
  const onKey = (event: KeyboardEvent<HTMLDivElement>) => { if (event.key === "Escape" && open) { event.stopPropagation(); close(); } };

  const list = presets(today);
  const activePreset = list.find(p => p.range ? p.range.start === start && p.range.end === end : !start && !end);
  const summary = start && end ? `${label(start, start.slice(0, 4) !== end.slice(0, 4))} – ${label(end)}` : "Last 30 days";

  // Calendar: draft start fixed, end follows the pointer until the second click.
  const pick = (day: string) => {
    if (!draft || draft.end) { setDraft({ start: day, end: null }); return; }
    const [a, b] = day < draft.start ? [day, draft.start] : [draft.start, day];
    setDraft({ start: a, end: b });
  };
  const previewEnd = draft && !draft.end && hover ? hover : draft?.end ?? null;
  const [lo, hi] = draft && previewEnd ? (previewEnd < draft.start ? [previewEnd, draft.start] : [draft.start, previewEnd]) : [draft?.start ?? null, draft?.start ?? null];
  const disabled = (day: string) => day > today || (!!draft && !draft.end && (day > draft.start ? span(draft.start, day) : span(day, draft.start)) > maxDays);

  const first = month;
  const lead = (new Date(toTime(first)).getUTCDay() + 6) % 7;
  const days = span(first, addDays(shiftMonth(first, 1), -1));
  const cells: (string | null)[] = [...Array(lead).fill(null), ...Array.from({ length: days }, (_, i) => addDays(first, i))];
  while (cells.length % 7) cells.push(null);
  const ready = !!draft?.end;

  return <div ref={root} onKeyDown={onKey} className={cn("relative", className)}>
    <button ref={trigger} type="button" aria-label={`Date range: ${summary}`} aria-haspopup="dialog" aria-expanded={open} aria-controls={dialogId} onClick={() => (open ? close() : show())}
      className={cn("flex h-10 w-full items-center gap-2.5 rounded-full border border-slate-200 bg-field pl-4 pr-2 text-left text-sm text-slate-900 shadow-[inset_0_1px_2px_rgb(0_0_0/0.04)] transition hover:border-slate-300 focus-visible:border-brand-400 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-100", open && "border-brand-400 ring-4 ring-brand-100")}>
      <CalendarDays aria-hidden className="size-4 shrink-0 text-slate-400" />
      <span className="min-w-0 flex-1 truncate tabular-nums">{summary}</span>
      {showPreset && activePreset && start && <span className="hidden shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[0.74rem] font-medium text-slate-500 sm:inline">{activePreset.label}</span>}
      <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-slate-400 transition-transform duration-200", open && "rotate-180")} />
    </button>
    {start && end && <button type="button" aria-label="Reset to last 30 days" onClick={() => onChange("", "")}
      className="absolute -right-2 -top-2 grid size-5 place-items-center rounded-full bg-slate-700 text-white shadow ring-2 ring-white transition hover:bg-slate-900 dark:bg-slate-300 dark:text-slate-900 dark:ring-[#1e1b28]"><X className="size-3" /></button>}

    <AnimatePresence>
      {open && <motion.div id={dialogId} role="dialog" aria-label="Choose a date range"
        initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -4, scale: 0.98, transition: { duration: 0.12 } }}
        transition={{ type: "spring", stiffness: 420, damping: 32 }}
        className={cn("absolute top-full z-50 mt-2 flex w-[min(34rem,calc(100vw-2rem))] flex-col overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-[0_28px_60px_-24px_rgb(28_23_29/0.45),0_2px_6px_rgb(28_23_29/0.06)] sm:flex-row dark:bg-[#1e1b28]", align === "left" ? "left-0 origin-top-left" : "right-0 origin-top-right")}>
        <ul aria-label="Quick ranges" className="flex gap-1 overflow-x-auto border-b border-slate-200/70 p-2 sm:w-40 sm:flex-col sm:border-b-0 sm:border-r">
          {list.map(p => { const on = p === activePreset; return <li key={p.label} className="shrink-0">
            <button type="button" onClick={() => commit(p.range)} aria-pressed={on}
              className={cn("w-full whitespace-nowrap rounded-lg px-3 py-2 text-left text-[0.86rem] transition-colors", on ? "bg-[color-mix(in_oklab,#6d5ce8_10%,transparent)] font-semibold text-[#5b47d6] dark:text-[#c9bfff]" : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900 dark:hover:bg-white/[0.06]")}>{p.label}</button>
          </li>; })}
        </ul>
        <div className="flex-1 p-4">
          <div className="flex items-center justify-between">
            <button type="button" aria-label="Previous month" onClick={() => setMonth(m => shiftMonth(m, -1))} className="grid size-8 place-items-center rounded-full text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 dark:hover:bg-white/[0.08]"><ChevronLeft className="size-4" /></button>
            <p aria-live="polite" className="text-sm font-semibold tracking-tight">{new Date(toTime(first)).toLocaleDateString("en-GB", { timeZone: "UTC", month: "long", year: "numeric" })}</p>
            <button type="button" aria-label="Next month" disabled={shiftMonth(first, 1) > today} onClick={() => setMonth(m => shiftMonth(m, 1))} className="grid size-8 place-items-center rounded-full text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 disabled:pointer-events-none disabled:opacity-30 dark:hover:bg-white/[0.08]"><ChevronRight className="size-4" /></button>
          </div>
          <div role="grid" aria-label="Calendar" className="mt-3 grid grid-cols-7 gap-y-1 text-center" onPointerLeave={() => setHover(null)}>
            {WEEKDAYS.map(d => <span key={d} role="columnheader" className="pb-1 text-[0.7rem] font-semibold uppercase tracking-wider text-slate-400">{d}</span>)}
            {cells.map((day, i) => {
              if (!day) return <span key={`blank-${i}`} />;
              const off = disabled(day);
              const edge = day === lo || day === hi;
              const inside = !!lo && !!hi && day > lo && day < hi;
              const band = !!lo && !!hi && lo !== hi && (inside || edge);
              return <div key={day} role="gridcell" className={cn("relative h-9", band && "bg-[color-mix(in_oklab,#6d5ce8_10%,transparent)]", band && day === lo && "rounded-l-full", band && day === hi && "rounded-r-full")}>
                <button type="button" disabled={off} onClick={() => pick(day)} onPointerEnter={() => setHover(day)} aria-pressed={edge} aria-label={label(day)}
                  className={cn("relative mx-auto grid size-9 place-items-center rounded-full text-[0.86rem] tabular-nums transition-colors disabled:pointer-events-none disabled:text-slate-300 dark:disabled:text-white/20",
                    edge ? "bg-[#5b47d6] font-semibold text-white shadow-[0_6px_14px_-6px_rgb(91_71_214/0.7)] dark:bg-[#cfc6ff] dark:text-[#1a1330]" : inside ? "text-[#4a3bb3] hover:bg-[color-mix(in_oklab,#6d5ce8_16%,transparent)] dark:text-[#d9d2ff]" : "text-slate-700 hover:bg-slate-100 dark:hover:bg-white/[0.08]")}>
                  {Number(day.slice(8))}
                  {day === today && !edge && <span aria-hidden className="absolute bottom-1 size-1 rounded-full bg-[#6d5ce8]" />}
                </button>
              </div>;
            })}
          </div>
          <div className="mt-4 flex items-center justify-between gap-3 border-t border-slate-200/70 pt-3">
            <p className="min-w-0 truncate text-xs tabular-nums text-slate-500">
              {draft ? draft.end ? <><span className="font-medium text-slate-800">{label(draft.start)} – {label(draft.end)}</span> · {span(draft.start, draft.end)} days</> : "Now choose an end date" : `Pick a start date · up to ${maxDays} days`}
            </p>
            <div className="flex shrink-0 gap-2">
              <button type="button" onClick={close} className="h-8 rounded-full px-3 text-xs font-medium text-slate-600 transition hover:bg-slate-100 dark:hover:bg-white/[0.08]">Cancel</button>
              <button type="button" disabled={!ready} onClick={() => draft?.end && commit({ start: draft.start, end: draft.end })}
                className="h-8 rounded-full bg-[#5b47d6] px-4 text-xs font-semibold text-white shadow-[0_6px_14px_-8px_rgb(91_71_214/0.8)] transition hover:bg-[#4a3bb3] disabled:pointer-events-none disabled:opacity-40 dark:bg-[#cfc6ff] dark:text-[#1a1330]">Apply</button>
            </div>
          </div>
        </div>
      </motion.div>}
    </AnimatePresence>
  </div>;
}
