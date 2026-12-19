"use client";
import { useEffect, useState, type ReactNode } from "react";
import { motion, useReducedMotion } from "motion/react";
import { BadgeCheck, Check, Gauge, Hourglass, PenLine, ScanSearch } from "lucide-react";
import { ScreeningWorker } from "@/components/screening-worker";
import { cn } from "@/components/ui/styles";

export type ScreeningStep = { stage: string; status: string; queued_at: string | null; started_at: string | null; completed_at: string | null };

/** The screening pipeline in order. "Queued" is the wait before the first worker picks it up. */
export const SCREENING_STEPS: { stage: string | null; label: string; detail: string; icon: ReactNode }[] = [
  { stage: null, label: "Queued", detail: "Waiting for a worker to pick it up", icon: <Hourglass /> },
  { stage: "resume.extract", label: "Extracting evidence", detail: "Reading the resume for experience, skills and education", icon: <ScanSearch /> },
  { stage: "resume.match", label: "Scoring", detail: "Rating each scorecard criterion against the evidence", icon: <Gauge /> },
  { stage: "resume.recommend", label: "Recommendation", detail: "Choosing a review category with cited strengths and gaps", icon: <PenLine /> },
  { stage: "resume.validate", label: "Quality check", detail: "Checking the ratings and recommendation against the evidence", icon: <BadgeCheck /> },
];

type Timed = { state: "done" | "active" | "todo"; from: number | null; to: number | null };
const time = (value: string | null | undefined) => (value ? Date.parse(value) : NaN);
const known = (value: number) => (Number.isFinite(value) ? value : null);

/** Per-step state and timing from the server's job timestamps. */
export function timeline(startedAt: string | null | undefined, steps: ScreeningStep[]): Timed[] {
  const jobs = new Map(steps.map(step => [step.stage, step]));
  const first = jobs.get("resume.extract");
  const firstStart = known(time(first?.started_at));
  const result: Timed[] = [{ state: firstStart != null ? "done" : "active", from: known(time(startedAt)), to: firstStart }];
  for (const { stage } of SCREENING_STEPS.slice(1)) {
    const job = jobs.get(stage!);
    if (!job) { result.push({ state: "todo", from: null, to: null }); continue; }
    // The first job's queue wait belongs to "Queued"; later steps count from when they were queued.
    const from = known(time(job.started_at)) ?? (stage === "resume.extract" ? null : known(time(job.queued_at)));
    if (from == null) { result.push({ state: "todo", from: null, to: null }); continue; }
    const to = job.status === "succeeded" ? known(time(job.completed_at)) : null;
    result.push({ state: to != null ? "done" : "active", from, to });
  }
  return result;
}

/** "0.4s", "12s", "1m 05s". Live counters keep one decimal under ten seconds so they visibly move. */
export function duration(ms: number) {
  const s = Math.max(0, ms) / 1000;
  if (s < 10) return `${s.toFixed(1)}s`;
  if (s < 60) return `${Math.floor(s)}s`;
  return `${Math.floor(s / 60)}m ${String(Math.floor(s % 60)).padStart(2, "0")}s`;
}

/** Server-aligned clock, so a wrong computer clock does not skew live counters. */
function useNow(offset: number, running: boolean) {
  const [now, setNow] = useState<number | null>(null);
  useEffect(() => {
    if (!running) return;
    const tick = () => setNow(Date.now() + offset);
    const first = setTimeout(tick, 0), id = setInterval(tick, 200);
    return () => { clearTimeout(first); clearInterval(id); };
  }, [offset, running]);
  return now;
}

export function ScreeningStepper({ startedAt, steps, offset }: { startedAt?: string | null; steps: ScreeningStep[]; offset: number }) {
  const states = timeline(startedAt, steps);
  const now = useNow(offset, states.some(step => step.state === "active"));
  const still = useReducedMotion();
  const running = states.findIndex(step => step.state === "active");
  const hasNext = running >= 0 && running < SCREENING_STEPS.length - 1;
  return <ol aria-label="Screening progress" className={cn("grid max-w-3xl grid-cols-5 pt-1", hasNext && "motion-safe:@xl:pt-5")}>
    {SCREENING_STEPS.map((step, i) => {
      const { state, from, to } = states[i];
      const shown = state === "done" && from != null && to != null ? duration(to - from)
        : state === "active" && from != null && now != null ? duration(now - from) : "";
      return <li key={step.label} aria-current={state === "active" ? "step" : undefined} className="relative flex flex-col items-center text-center">
        {i < SCREENING_STEPS.length - 1 && <span aria-hidden className="absolute left-1/2 top-[17px] h-0.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
          <motion.span className="block h-full bg-brand-500" initial={false} animate={{ width: state === "done" ? "100%" : "0%" }} transition={{ duration: still ? 0 : 0.6, ease: "easeInOut" }} />
        </span>}
        {i === running && hasNext && <ScreeningWorker />}
        <span className="relative grid size-9 place-items-center">
          {state === "active" && !still && <motion.span aria-hidden className="absolute inset-0 rounded-full bg-brand-400/35" animate={{ scale: [1, 1.55], opacity: [0.6, 0] }} transition={{ duration: 1.5, repeat: Infinity, ease: "easeOut" }} />}
          <span className={cn("relative grid size-9 place-items-center rounded-full ring-1 transition-colors duration-300 [&_svg]:size-4", hasNext && i === running + 1 && "motion-safe:@xl:sw-arrival",
            state === "done" ? "bg-brand-600 text-white ring-brand-600 dark:bg-brand-500 dark:ring-brand-500"
              : state === "active" ? "bg-white text-brand-600 ring-brand-300 dark:bg-[#2b2533] dark:text-[#c4b5fd] dark:ring-brand-400/50"
                : "bg-white text-slate-400 ring-slate-200 dark:bg-[#252229] dark:text-white/30 dark:ring-white/10")}>
            {state === "done" ? <Check aria-hidden /> : <span aria-hidden className="contents">{step.icon}</span>}
          </span>
        </span>
        <span aria-hidden className={cn("mt-1.5 hidden px-1 text-[11.5px] leading-4 @xl:block", state === "todo" ? "text-slate-400 dark:text-white/35" : "font-medium text-slate-700 dark:text-white/85")}>{step.label}</span>
        <span aria-hidden className={cn("mt-0.5 h-4 text-[11px] tabular-nums", state === "active" ? "text-brand-600 dark:text-[#c4b5fd]" : "text-slate-400 dark:text-white/40")}>{shown}</span>
        <span className="sr-only">{step.label}, {state === "done" ? `done${shown ? ` in ${shown}` : ""}` : state === "active" ? "in progress" : "pending"}</span>
      </li>;
    })}
  </ol>;
}
