"use client";
import "./flip-clock.css";
import { useState, useSyncExternalStore } from "react";
import { cn } from "@/components/ui/styles";

// Ticks on each new second (aligned to the clock, so it doesn't drift). Server render has no time (no hydration mismatch).
const subscribe = (notify: () => void) => {
  let timer = 0;
  const next = () => { timer = window.setTimeout(() => { notify(); next(); }, 1000 - (Date.now() % 1000) + 5); };
  next();
  return () => window.clearTimeout(timer);
};
const pad = (n: number) => String(n).padStart(2, "0");
const now = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; };

/** One split-flap digit: on change, the old top half folds down and the new bottom half lands. */
function FlipDigit({ value }: { value: string }) {
  const [shown, setShown] = useState(value);
  const [previous, setPrevious] = useState(value);
  if (value !== shown) { setPrevious(shown); setShown(value); }
  return <span className="flip-digit">
    <span className="flip-half flip-top"><span>{shown}</span></span>
    <span className="flip-half flip-bottom"><span>{previous}</span></span>
    {previous !== shown && <>
      <span key={`top-${shown}`} className="flip-half flip-top flip-fold-top"><span>{previous}</span></span>
      <span key={`bottom-${shown}`} className="flip-half flip-bottom flip-fold-bottom"><span>{shown}</span></span>
    </>}
  </span>;
}

const Pair = ({ value }: { value: string }) => <span className="flex gap-[3px]"><FlipDigit value={value[0]} /><FlipDigit value={value[1]} /></span>;
const Colon = () => <span className="px-[3px] pb-0.5 text-sm font-semibold text-slate-400 dark:text-slate-400">:</span>;

/** Today's date for the top bar (a large day number with weekday and month), then a split-flap clock with seconds. */
export function TodayStamp({ className, clock = "wide" }: { className?: string;
  /** "wide": the flip clock from 1400px; "always": the flip clock at every width; "plain": the time as text ("11:38 PM"). */
  clock?: "wide" | "always" | "plain" }) {
  const stamp = useSyncExternalStore(subscribe, now, () => null);
  if (!stamp) return null;
  const [day, time] = stamp.split("T");
  const date = new Date(`${day}T00:00:00`);
  const [h24, minutes, seconds] = time.split(":");
  const hour = Number(h24);
  const hours = pad(hour % 12 || 12), meridiem = hour < 12 ? "AM" : "PM";
  return <div className={cn("flex items-center gap-4 text-slate-900", className)}>
    <time dateTime={day} className="flex items-center gap-2">
      <span className="text-[1.65rem] font-semibold leading-none tracking-tight tabular-nums">{date.getDate()}</span>
      <span className="text-[12px] leading-[1.15] text-slate-500">
        <span className="block font-medium text-slate-700">{date.toLocaleDateString("en-GB", { weekday: "short" })}</span>
        {date.toLocaleDateString("en-GB", { month: "long" })}
      </span>
    </time>
    {clock === "plain" ? <>
      <span aria-hidden className="h-7 w-px bg-slate-200 dark:bg-white/10" />
      <time dateTime={time.slice(0, 5)} className="text-[1.05rem] font-semibold tracking-tight tabular-nums">{Number(hours)}:{minutes} {meridiem}</time>
    </> : <>
    {/* The clock needs ~200px more, so it joins the date only on wider screens, where the centred tabs leave room. */}
    <span aria-hidden className={cn("h-7 w-px bg-slate-200 dark:bg-white/10", clock === "wide" && "hidden min-[1400px]:block")} />
    <time dateTime={time} className={cn("items-center", clock === "wide" ? "hidden min-[1400px]:flex" : "flex")}>
      <span className="sr-only">{Number(hours)}:{minutes} {meridiem}</span>
      <span aria-hidden className="flex items-center">
        <Pair value={hours} /><Colon /><Pair value={minutes} /><Colon /><Pair value={seconds} />
        <span className="ml-1.5 text-[11px] font-semibold text-slate-500">{meridiem}</span>
      </span>
    </time>
    </>}
  </div>;
}
