"use client";
import { useEffect, useState, type ReactNode } from "react";
import { motion, useReducedMotion } from "motion/react";
import { BadgeCheck, Check, Gauge, Hourglass, PenLine, ScanSearch } from "lucide-react";
import { ScreeningWorker } from "@/components/screening-worker";
import { cn } from "@/components/ui/styles";

export type ScreeningStep = { stage: string; status: string; queued_at: string | null; started_at: string | null; completed_at: string | null; first_started_at?: string | null };
export type StepPlan = { stage: string | null; label: string; detail: string; icon: ReactNode }[];

/** The screening pipeline in order. "Queued" is the wait before the first worker picks it up. */
export const SCREENING_STEPS: StepPlan = [
  { stage: null, label: "Queued", detail: "Waiting for a worker to pick it up", icon: <Hourglass /> },
  { stage: "resume.extract", label: "Extracting evidence", detail: "Reading the resume for experience, skills and education", icon: <ScanSearch /> },
  { stage: "resume.match", label: "Scoring", detail: "Rating each scorecard criterion against the evidence", icon: <Gauge /> },
  { stage: "resume.recommend", label: "Recommendation", detail: "Choosing a review category with cited strengths and gaps", icon: <PenLine /> },
  { stage: "resume.validate", label: "Quality check", detail: "Checking the ratings and recommendation against the evidence", icon: <BadgeCheck /> },
];

type Timed = { state: "done" | "active" | "queued" | "todo"; from: number | null; to: number | null };
const time = (value: string | null | undefined) => (value ? Date.parse(value) : NaN);
const known = (value: number) => (Number.isFinite(value) ? value : null);

/** Side-by-side scoring against another level: one job, then its score appears next to the result. */
export function comparisonSteps(level: string): StepPlan {
  return [
    { stage: null, label: "Queued", detail: "Waiting for a worker to pick it up", icon: <Hourglass /> },
    { stage: "resume.compare", label: `Scoring as ${level}`, detail: `Rating each ${level} scorecard criterion against the evidence`, icon: <Gauge /> },
    { stage: null, label: "Score ready", detail: "Shown next to the current result", icon: <BadgeCheck /> },
  ];
}

/** The first step records the initial wait. Each job uses its own queue and execution timestamps. */
export function timeline(startedAt: string | null | undefined, steps: ScreeningStep[], plan: StepPlan = SCREENING_STEPS): Timed[] {
  const jobs = new Map(steps.map(step => [step.stage, step]));
  const firstStage = plan[1]?.stage;
  const first = firstStage ? jobs.get(firstStage) : undefined;
  const firstStart = known(time(first?.first_started_at ?? first?.started_at));
  const initialWait = known(time(startedAt ?? first?.queued_at));
  const firstClaimed = firstStart != null || first?.status === "running" || first?.status === "succeeded";
  const result: Timed[] = [{ state: firstClaimed ? "done" : "queued", from: initialWait, to: firstStart }];
  for (const { stage } of plan.slice(1)) {
    const job = stage ? jobs.get(stage) : undefined;
    if (job?.status === "queued" && (stage !== firstStage || firstStart != null)) {
      result.push({ state: "queued", from: known(time(job.queued_at)), to: null });
    } else if (job?.status === "running") {
      result.push({ state: "active", from: known(time(job.started_at)), to: null });
    } else if (job?.status === "succeeded") {
      result.push({ state: "done", from: known(time(job.started_at)), to: known(time(job.completed_at)) });
    } else {
      result.push({ state: "todo", from: null, to: null });
    }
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

export function ScreeningStepper({ startedAt, steps, offset, plan = SCREENING_STEPS, label = "Screening progress" }: { startedAt?: string | null; steps: ScreeningStep[]; offset: number; plan?: StepPlan; label?: string }) {
  const states = timeline(startedAt, steps, plan);
  const now = useNow(offset, states.some(step => step.state === "active" || step.state === "queued"));
  const still = useReducedMotion();
  const running = states.findIndex(step => step.state === "active");
  const hasNext = running >= 0 && running < plan.length - 1;
  return <ol aria-label={label} style={{ gridTemplateColumns: `repeat(${plan.length}, minmax(0, 1fr))` }} className={cn("grid pt-1", plan.length > 3 ? "max-w-3xl" : "max-w-md", hasNext && "motion-safe:@xl:pt-5")}>
    {plan.map((step, i) => {
      const { state, from, to } = states[i];
      const waiting = state === "queued";
      const inProgress = waiting || state === "active";
      const shown = state === "done" && from != null && to != null ? duration(to - from)
        : inProgress && from != null && now != null ? duration(now - from) : "";
      return <li key={step.label} aria-current={inProgress ? "step" : undefined} className="relative flex flex-col items-center text-center">
        {i < plan.length - 1 && <span aria-hidden className="absolute left-1/2 top-[17px] h-0.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-white/10">
          <motion.span className="block h-full bg-brand-500" initial={false} animate={{ width: state === "done" ? "100%" : "0%" }} transition={{ duration: still ? 0 : 0.6, ease: "easeInOut" }} />
        </span>}
        {i === running && hasNext && <ScreeningWorker />}
        <span className="relative grid size-9 place-items-center">
          {state === "active" && !still && <motion.span aria-hidden className="absolute inset-0 rounded-full bg-brand-400/35" animate={{ scale: [1, 1.55], opacity: [0.6, 0] }} transition={{ duration: 1.5, repeat: Infinity, ease: "easeOut" }} />}
          <span className={cn("relative grid size-9 place-items-center rounded-full ring-1 transition-colors duration-300 [&_svg]:size-4", hasNext && i === running + 1 && "motion-safe:@xl:sw-arrival",
            state === "done" ? "bg-brand-600 text-white ring-brand-600 dark:bg-brand-500 dark:ring-brand-500"
              : state === "active" ? "bg-white text-brand-600 ring-brand-300 dark:bg-[#2b2533] dark:text-[#c4b5fd] dark:ring-brand-400/50"
                : waiting ? "bg-amber-50 text-amber-700 ring-amber-200 dark:bg-amber-400/10 dark:text-amber-200 dark:ring-amber-400/30"
                  : "bg-white text-slate-400 ring-slate-200 dark:bg-[#252229] dark:text-slate-400 dark:ring-white/10")}>
            {state === "done" ? <Check aria-hidden /> : waiting ? <Hourglass aria-hidden /> : <span aria-hidden className="contents">{step.icon}</span>}
          </span>
        </span>
        <span aria-hidden className={cn("mt-1.5 hidden px-1 text-[11.5px] leading-4 @xl:block", state === "todo" ? "text-slate-400 dark:text-slate-400" : "font-medium text-slate-700 dark:text-slate-700")}>{step.label}</span>
        <span aria-hidden className={cn("mt-0.5 min-h-4 px-0.5 text-[11px] tabular-nums", waiting ? "text-amber-700 dark:text-amber-200" : state === "active" ? "text-brand-600 dark:text-[#c4b5fd]" : "text-slate-400 dark:text-slate-400")}>
          {waiting && i > 0 ? ["Waiting", shown].filter(Boolean).join(" · ") : shown}
        </span>
        <span className="sr-only">{step.label}, {state === "done" ? `done${shown ? ` in ${shown}` : ""}` : waiting ? `waiting for a worker${shown ? ` for ${shown}` : ""}` : state === "active" ? "in progress" : "pending"}</span>
      </li>;
    })}
  </ol>;
}
