"use client";
import { useEffect, useState } from "react";
import { cn } from "@/components/ui/styles";

/** The time now, refreshed every 30 seconds so countdowns and the in-progress state keep up. */
export function useNow(every = 30_000) {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => { const timer = window.setInterval(() => setNow(new Date()), every); return () => window.clearInterval(timer); }, [every]);
  return now;
}

/** Seconds remaining and the elapsed share of the scheduled slot. */
export type Live = { remainingSeconds: number; share: number; short: boolean };

/** The interview is under way at `now` (between its start and its end), or null. */
export function liveAt(startsAt: string, seconds: number, now: Date, cancelled = false): Live | null {
  const start = Date.parse(startsAt), end = start + seconds * 1000, t = now.getTime();
  if (cancelled || Number.isNaN(start) || t < start || t >= end) return null;
  return { remainingSeconds: Math.ceil((end - t) / 1000), share: (t - start) / (end - start), short: seconds < 60 };
}

function leftLabel(live: Live) {
  if (live.short) return `${live.remainingSeconds} sec left`;
  const minutes = Math.ceil(live.remainingSeconds / 60);
  return minutes <= 1 ? "ending now" : `${minutes} min left`;
}

/** "In progress · 18 min left" with a pulsing dot. "light" is for purple backgrounds such as the Home spotlight. */
export function LiveBadge({ live, tone = "solid", className }: { live: Live; tone?: "solid" | "light"; className?: string }) {
  return <span data-badge="" className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium leading-5 tabular-nums",
    tone === "solid" ? "bg-[#4c2fb8] text-white dark:bg-[#b3a4ff] dark:text-[#17122b]" : "bg-white text-[#2a1870]", className)}>
    <span aria-hidden className="relative flex size-2 shrink-0">
      <span className="absolute inset-0 rounded-full bg-[#ff5c7a] opacity-75 motion-safe:animate-ping" />
      <span className="relative size-2 rounded-full bg-[#ff5c7a] dark:bg-[#e0244a]" />
    </span>
    In progress<span className="font-semibold opacity-80">· {leftLabel(live)}</span>
  </span>;
}

/** A thin bar for how much of the interview's time has gone. */
export function LiveBar({ live, className }: { live: Live; className?: string }) {
  return <span role="progressbar" aria-label="Time gone" aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(live.share * 100)}
    className={cn("block h-1 overflow-hidden rounded-full bg-[#e3dbfb] dark:bg-white/10", className)}>
    <span className="block h-full rounded-full bg-[#6d4ee0] transition-[width] duration-1000 dark:bg-[#b3a4ff]" style={{ width: `${Math.round(live.share * 100)}%` }} />
  </span>;
}
