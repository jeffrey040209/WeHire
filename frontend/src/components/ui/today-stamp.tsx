"use client";
import { useSyncExternalStore } from "react";
import { cn } from "@/components/ui/styles";

// Re-checked each minute so the stamp turns over at midnight. Server render has no date (no hydration mismatch).
const subscribe = (notify: () => void) => { const timer = setInterval(notify, 60_000); return () => clearInterval(timer); };
const today = () => new Date().toDateString();

/** Today's date for the top bar: a large day number with the weekday and month beside it. */
export function TodayStamp({ className }: { className?: string }) {
  const key = useSyncExternalStore(subscribe, today, () => null);
  if (!key) return null;
  const date = new Date(key);
  const iso = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  return <time dateTime={iso} className={cn("flex items-center gap-2 text-slate-900", className)}>
    <span className="text-[1.65rem] font-semibold leading-none tracking-tight tabular-nums">{date.getDate()}</span>
    <span className="text-[12px] leading-[1.15] text-slate-500">
      <span className="block font-medium text-slate-700">{date.toLocaleDateString("en-GB", { weekday: "short" })}</span>
      {date.toLocaleDateString("en-GB", { month: "long" })}
    </span>
  </time>;
}
