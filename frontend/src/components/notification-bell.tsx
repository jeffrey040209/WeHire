"use client";

import { Bell, CalendarClock, ClipboardCheck, Inbox, MessageSquareText, Settings } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { Avatar } from "@/components/user-menu";
import { cn } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";

type Kind = "application" | "interview" | "feedback" | "decision";
type Item = { kind: Kind; key: string; application_id: number; vacancy_id: number; vacancy_title: string; candidate: string; text: string;
  created_at: string; new: boolean; starts_at?: string; interview_id?: number };

/** Where each notification opens: new feedback on its feedback page, a reminder on the interview's card, the rest on the
 * application's review. */
function itemHref(item: Item) {
  const review = `/staff/resumes?vacancy_id=${item.vacancy_id}&application_id=${item.application_id}`;
  if (item.kind === "feedback" && item.interview_id) return `/staff/interviews/${item.interview_id}/feedback`;
  if (item.kind === "interview" && item.interview_id) return `${review}&interview=${item.interview_id}`;
  return review;
}
type Feed = { unread: number; items: Item[]; muted: Kind[] };

const KIND_ICON = { interview: CalendarClock, feedback: MessageSquareText, decision: ClipboardCheck } as const;

/** "in 3 h", "in 40 min": when a reminded interview starts. */
function startsIn(iso: string) {
  const minutes = Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 60_000));
  return minutes < 60 ? `in ${minutes} min` : `in ${Math.round(minutes / 60)} h`;
}

const POLL_MS = 60_000;

/** "Just now", "12 min ago", "3 h ago", "Yesterday", then a short date. */
function ago(iso: string) {
  const date = new Date(iso);
  const minutes = Math.round((Date.now() - date.getTime()) / 60_000);
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 24 * 60) return `${Math.round(minutes / 60)} h ago`;
  if (minutes < 48 * 60) return "Yesterday";
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}

/**
 * Staff bell for the vacancies they are assigned to: new applications, interview reminders, panel feedback and
 * colleagues' decisions (each can be turned off in Settings). The red badge counts what is new since the last
 * look; opening the panel lists it (new ones marked) and clears the badge.
 */
export function NotificationBell() {
  const [feed, setFeed] = useState<Feed | null>(null);
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState<Feed | null>(null);   // the list as it was when the panel opened
  const [status, setStatus] = useState<"idle" | "loading" | "failed">("idle");
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  const reduce = useReducedMotion();

  // Background refreshes stay quiet on failure; the open panel says so and offers a retry.
  const load = useCallback(async () => {
    try { const data = await request<Feed>("/staff/notifications?limit=12"); setFeed(data); setStatus("idle"); return data; }
    catch { setStatus("failed"); return null; }
  }, []);

  useEffect(() => {
    const first = setTimeout(() => void load(), 0);
    const timer = setInterval(() => { if (document.visibilityState === "visible") void load(); }, POLL_MS);
    const focus = () => void load();
    window.addEventListener("focus", focus);
    return () => { clearTimeout(first); clearInterval(timer); window.removeEventListener("focus", focus); };
  }, [load]);

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { setOpen(false); button.current?.focus(); } };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);

  async function toggle() {
    if (open) { setOpen(false); return; }
    setOpen(true);
    await refresh();
  }

  async function refresh() {
    setStatus("loading");
    const data = await load();
    setShown(previous => data ?? previous);   // keep the last list if a refresh fails
    // Opening counts as seeing them: mark up to the newest listed items, keep the "new" marks on screen.
    const applications = data?.items.filter(item => item.kind === "application").map(item => item.application_id) ?? [];
    const others = data?.items.filter(item => item.kind !== "application").map(item => item.created_at).sort() ?? [];
    if (data && data.unread > 0 && (applications.length || others.length)) {
      setFeed({ ...data, unread: 0 });
      try { await request("/staff/notifications/seen", "POST", { last_id: Math.max(0, ...applications), seen_at: others.at(-1) ?? null }); }
      catch { /* retried on next open */ }
    }
  }

  const unread = feed?.unread ?? 0;
  const list = shown;
  const fresh = list?.items.filter(item => item.new).length ?? 0;
  const more = Math.max(0, (list?.unread ?? 0) - fresh);
  const label = unread ? `Notifications, ${unread} new` : "Notifications";
  const allOff = (list?.muted.length ?? 0) >= 4;

  return <div ref={root} className="relative">
    <button ref={button} type="button" aria-expanded={open} aria-controls={panelId} aria-label={label} title={label} onClick={() => void toggle()}
      className="glass relative grid size-10 place-items-center rounded-full text-slate-600 transition hover:text-slate-900 hover:shadow-lift active:scale-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:text-slate-500 dark:hover:text-white">
      {/* One small swing when the count goes up; nothing moves otherwise. */}
      <motion.span key={unread} initial={reduce || !unread ? false : { rotate: 0 }} animate={reduce || !unread ? undefined : { rotate: [0, -14, 11, -6, 0] }}
        transition={{ duration: 0.6, ease: "easeOut" }} className="grid origin-top place-items-center">
        <Bell aria-hidden className="size-[18px]" strokeWidth={1.9} />
      </motion.span>
      <AnimatePresence>{unread > 0 && <motion.span key="badge" initial={{ scale: 0.4, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} exit={{ scale: 0.4, opacity: 0 }}
        transition={{ type: "spring", stiffness: 520, damping: 26 }} aria-hidden
        className="absolute -right-1 -top-1 grid h-[1.15rem] min-w-[1.15rem] place-items-center rounded-full bg-red-500 px-1 text-[11px] font-semibold leading-none tabular-nums text-white shadow-[0_2px_6px_-1px_rgb(220_38_38/0.55)] ring-2 ring-white dark:bg-[#ef4444] dark:ring-[#212121]">
        {unread > 9 ? "9+" : unread}
      </motion.span>}</AnimatePresence>
    </button>

    <AnimatePresence>
      {open && <motion.div id={panelId} role="region" aria-label="Notifications"
        initial={{ opacity: 0, y: -6, scale: 0.97 }} animate={{ opacity: 1, y: 0, scale: 1 }}
        exit={{ opacity: 0, y: -4, scale: 0.98, transition: { duration: 0.12 } }} transition={{ duration: 0.18, ease: "easeOut" }}
        className="glass-solid absolute right-0 z-40 mt-2 w-[22rem] max-w-[calc(100vw-1.5rem)] origin-top-right overflow-hidden rounded-2xl">
        <div className="flex items-baseline justify-between gap-3 border-b border-slate-200/70 px-4 pb-3 pt-3.5 dark:border-white/10">
          <h2 className="text-sm font-semibold text-slate-900 dark:text-white">Notifications</h2>
          <span className="flex items-center gap-2.5">
            {list && <span className="text-xs text-slate-500 dark:text-slate-400">{fresh ? `${list.unread} since your last look` : "You're up to date"}</span>}
            <Link href="/staff/settings?tab=notifications" onClick={() => setOpen(false)} aria-label="Notification settings" title="Notification settings"
              className="grid size-7 place-items-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 dark:text-slate-400 dark:hover:bg-white/[0.06] dark:hover:text-white"><Settings aria-hidden className="size-3.5" /></Link>
          </span>
        </div>
        {status === "loading" && !list ? <div aria-busy className="space-y-1 py-1">{[0, 1, 2].map(i => <div key={i} className="flex items-center gap-3 px-4 py-3">
            <span className="size-8 shrink-0 animate-pulse rounded-full bg-slate-200/80 dark:bg-white/[0.07]" />
            <span className="flex-1 space-y-2"><span className="block h-3 w-3/5 animate-pulse rounded bg-slate-200/80 dark:bg-white/[0.07]" /><span className="block h-2.5 w-2/5 animate-pulse rounded bg-slate-200/60 dark:bg-white/[0.05]" /></span>
          </div>)}<span className="sr-only">Loading notifications</span></div>
          : !list ? <div role="alert" className="flex flex-col items-center px-6 py-8 text-center">
            <p className="text-sm font-medium text-slate-800 dark:text-slate-700">Notifications couldn&apos;t load</p>
            <p className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">The server didn&apos;t answer as expected. Try again in a moment.</p>
            <button type="button" onClick={() => void refresh()} disabled={status === "loading"}
              className="mt-3.5 rounded-full border border-slate-200 px-3.5 py-1.5 text-xs font-medium text-slate-700 transition hover:border-brand-300 hover:text-brand-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:opacity-60 dark:border-white/15 dark:text-slate-600 dark:hover:border-white/30 dark:hover:text-white">Try again</button>
          </div>
          : list.items.length === 0 ? <div className="flex flex-col items-center px-6 py-9 text-center">
            <span aria-hidden className="grid size-10 place-items-center rounded-full bg-slate-100 text-slate-400 dark:bg-white/[0.06] dark:text-slate-400"><Inbox className="size-[18px]" /></span>
            <p className="mt-3 text-sm font-medium text-slate-800 dark:text-slate-700">{allOff ? "Notifications are off" : "Nothing here yet"}</p>
            <p className="mt-1 text-xs leading-5 text-slate-500 dark:text-slate-400">{allOff ? "Turn them on again in Settings." : "Applications, interview reminders, feedback and decisions on your vacancies appear here."}</p>
          </div>
          : <ul className="max-h-[22rem] overflow-y-auto overscroll-contain py-1 [scrollbar-color:var(--color-brand-500)_transparent] [scrollbar-width:thin]">
            {list.items.map(item => { const Icon = item.kind === "application" ? null : KIND_ICON[item.kind]; return <li key={item.key}>
              <Link href={itemHref(item)} onClick={() => setOpen(false)}
                className={cn("flex items-start gap-3 px-4 py-3 transition-colors hover:bg-brand-500/[0.06] focus-visible:bg-brand-500/[0.06] focus-visible:outline-none dark:hover:bg-white/[0.05]",
                  item.new && "bg-brand-500/[0.04] dark:bg-white/[0.03]")}>
                {Icon ? <span aria-hidden className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-full bg-[#f0ebff] text-[#5532c9] dark:bg-[#a594ff]/15 dark:text-[#d6ceff]"><Icon className="size-4" /></span>
                  : <Avatar email={item.candidate} size="sm" className="mt-0.5" />}
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium text-slate-900 dark:text-white">{item.candidate}</span>
                  <span className="mt-0.5 line-clamp-2 text-xs text-slate-500 dark:text-slate-400">{item.text}</span>
                </span>
                <span className="flex shrink-0 flex-col items-end gap-1.5 pt-0.5">
                  <span className="text-[12px] tabular-nums text-slate-400 dark:text-slate-400">{item.kind === "interview" && item.starts_at ? startsIn(item.starts_at) : ago(item.created_at)}</span>
                  {item.new && <span className="size-2 rounded-full bg-brand-500" aria-label="New" />}
                </span>
              </Link>
            </li>; })}
          </ul>}
        {more > 0 && <p className="border-t border-slate-200/70 px-4 py-2.5 text-xs text-slate-500 dark:border-white/10 dark:text-slate-400">{more} more new {more === 1 ? "notification" : "notifications"} on your vacancies</p>}
      </motion.div>}
    </AnimatePresence>
  </div>;
}
