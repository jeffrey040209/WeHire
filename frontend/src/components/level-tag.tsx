"use client";

import { useRef, useState } from "react";
import { Check, ChevronDown, GitCompareArrows, GraduationCap, Layers, RotateCcw } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/feedback";
import { ScreeningStepper, comparisonSteps, type ScreeningStep } from "@/components/screening-stepper";
import { buttonClass, cn } from "@/components/ui/styles";
import { scoreText } from "@/components/ui/tones";
import { adminRequest as request } from "@/lib/admin-api";
import { levelLabel } from "@/lib/vacancies";

/** Which level of a multi-level vacancy an application was scored against, and why. */
export type ScreeningLevel = {
  level: string; source: "experience" | "staff"; experience_years: number | null; range: string; levels: string[];
  ranges?: Record<string, string>;
  /** Years from jobs judged relevant to the vacancy; they placed the level. Missing or null on older screenings. */
  relevant_years?: number | null;
  /** Years in the role's field (checked against the minimum); missing on screenings before the field judgment. */
  field_years?: number | null;
  /** Dated internships counted inside experience_years. Missing on screenings saved before they were counted. */
  internships?: { title: string; employer: string; period: string; months: number }[];
  /** A staff change still being scored. */
  pending?: string;
  /** Neighbouring levels worth a side-by-side score: the candidate is within a year of their boundary. */
  compare?: string[];
  /** Scores at other levels for this resume: comparisons and earlier screenings. Only a staff level change makes one the result. */
  comparisons?: Comparison[];
};

type Comparison = { level: string; job_id: number; status: string; kind?: "screening" | "comparison"; final_total: string | null; earned_points: string | null; started_at?: string | null; steps?: ScreeningStep[] };

function comparisonIsActive(item?: Comparison) {
  return item?.status === "queued" || item?.status === "running";
}

export function experienceText(years: number | null) {
  return years == null ? "No dated jobs" : `${years} ${years === 1 ? "year" : "years"}`;
}

/** The current level opens a picker for the vacancy's approved scorecards. */
export function LevelTag({ applicationId, value, currentScore, disabled, onChanged }: {
  applicationId: number;
  value: ScreeningLevel;
  currentScore?: string | null;
  disabled?: boolean;
  onChanged: (level?: ScreeningLevel | null) => void;
}) {
  const [open, setOpen] = useState(false);
  const [selected, setSelected] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef<Record<string, string>>({});
  const shown = value.pending ?? value.level;
  const locked = disabled || busy || Boolean(value.pending);
  const compared = new Map((value.comparisons ?? []).map(item => [item.level, item]));
  const canChoose = (level: string) =>
    !locked && level !== shown && value.levels.includes(level) && !comparisonIsActive(compared.get(level));

  async function change(level: string) {
    if (!canChoose(level)) return;
    key.current[level] ??= crypto.randomUUID();
    setBusy(true); setError("");
    try {
      await request(`/staff/applications/${applicationId}/level`, "POST", { level }, { "Idempotency-Key": key.current[level] });
      delete key.current[level];
      setOpen(false);
      onChanged();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function compare(level: string) {
    if (!canChoose(level)) return;
    const target = `compare:${level}`;
    key.current[target] ??= crypto.randomUUID();
    setBusy(true); setError("");
    try {
      const review = await request<{ level: ScreeningLevel | null }>(
        `/staff/applications/${applicationId}/level-comparisons`, "POST", { level }, { "Idempotency-Key": key.current[target] },
      );
      delete key.current[target];
      onChanged(review.level);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  // Offered levels plus any already compared, in the vacancy's level order.
  const earlier = selected ? compared.get(selected) : undefined;
  const saved = earlier?.status === "succeeded" && earlier.final_total != null ? earlier : undefined;
  const target = selected ? levelLabel(selected) : "";
  const confirmLabel = saved?.kind === "screening" ? `Restore ${target} result` : saved ? `Use ${target} score` : `Score as ${target}`;
  const confirmMessage = saved?.kind === "screening"
    ? `This restores the earlier ${target} score, recommendation and quality check wherever the inputs still match. Any affected steps run again after changes.`
    : saved
      ? `This uses the ${target} comparison if the resume and scorecard still match. Otherwise, the resume is scored again. WeHire then runs the recommendation and quality check.`
      : `WeHire will score the resume against the ${target} scorecard, then run a new recommendation and quality check.`;
  const comparable = value.pending ? [] : value.levels.filter(level => level !== value.level && (compared.has(level) || value.compare?.includes(level)));
  const why = value.pending ? `Switching to ${levelLabel(value.pending)}…` : value.source === "staff" ? "Set by staff" : value.relevant_years != null && value.experience_years != null
    ? value.field_years != null
      ? `By specialist experience: ${value.relevant_years} of ${experienceText(value.field_years)} in field`
      : `By relevant experience: ${experienceText(value.relevant_years)} of ${experienceText(value.experience_years)}`
    : `By experience: ${experienceText(value.experience_years)}`;
  const running = (value.comparisons ?? []).filter(item => comparisonIsActive(item) && item.steps);
  return <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
    <button type="button" aria-haspopup="dialog" aria-expanded={open} aria-label={`Choose scorecard. Screening level: ${levelLabel(shown)}`}
      disabled={locked} onClick={() => { setError(""); setSelected(null); setOpen(true); }}
      className="inline-flex h-6 items-center gap-1.5 rounded-full bg-brand-50 px-2 text-xs font-medium text-brand-800 ring-1 ring-inset ring-brand-100 transition enabled:hover:ring-brand-300 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:bg-brand-500/15 dark:text-[#ddd3ff] dark:ring-brand-400/20">
      <Layers aria-hidden className="size-3" />{levelLabel(shown)}
      {busy ? <span className="grid [&_svg]:size-3"><Spinner /></span> : <ChevronDown aria-hidden className="size-3" />}
    </button>
    <span className="text-xs text-slate-500 dark:text-white/55">{why}</span>
    {/* With relevance judged, the review's "Experience counted" list shows internships and whether they counted. */}
    {!value.pending && value.source === "experience" && value.relevant_years == null && value.internships?.map((item, index) =>
      <span key={index} title={[item.title, item.employer].filter(Boolean).join(" · ")} className="inline-flex h-6 max-w-full items-center gap-1.5 rounded-full bg-slate-100 px-2.5 text-xs text-slate-600 ring-1 ring-inset ring-slate-200/80 dark:bg-white/[0.06] dark:text-white/70 dark:ring-white/10">
        <GraduationCap aria-hidden className="size-3 shrink-0" />
        <span className="font-medium">Includes internship</span>
        <span className="truncate tabular-nums">{item.period} · {item.months} {item.months === 1 ? "month" : "months"}{item.employer && ` at ${item.employer}`}</span>
      </span>)}
    {comparable.map(level => {
      const item = compared.get(level), score = item?.final_total ?? item?.earned_points;
      const chip = "inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-xs ring-1 ring-inset";
      if (item && comparisonIsActive(item))
        return <span key={level} role="status" className={cn(chip, "bg-white/70 text-slate-600 ring-slate-200 dark:bg-white/5 dark:text-white/70 dark:ring-white/10 [&_svg]:size-3")}>{item.status === "running" && <Spinner />}{item.status === "queued" ? `Queued for ${levelLabel(level)} comparison` : `Scoring as ${levelLabel(level)}…`}</span>;
      if (item?.status === "succeeded" && score != null)
        return <span key={level} title={`Not the current result: this application is scored as ${levelLabel(value.level)}. Switching to this level in the level menu reuses this score.`} className={cn(chip, "bg-white/70 text-slate-700 ring-slate-200 dark:bg-white/5 dark:text-white/80 dark:ring-white/10")}>
          <GitCompareArrows aria-hidden className="size-3 shrink-0 text-slate-400" />{levelLabel(level)} scorecard <span className="font-semibold tabular-nums">{Number(score).toLocaleString("en-GB", { maximumFractionDigits: 2 })}</span></span>;
      const failed = item?.status === "failed";
      return <button key={level} type="button" disabled={!canChoose(level)} onClick={() => void compare(level)}
        title={`Score this resume against the ${levelLabel(level)} scorecard too, keeping the ${levelLabel(value.level)} result`}
        className={cn(chip, "font-medium text-brand-700 ring-brand-200 transition hover:bg-brand-50 disabled:cursor-default disabled:opacity-60 dark:text-[#ddd3ff] dark:ring-brand-400/30 dark:hover:bg-brand-500/10")}>
        {failed ? <RotateCcw aria-hidden className="size-3" /> : <GitCompareArrows aria-hidden className="size-3" />}{failed ? `Comparison failed, retry ${levelLabel(level)}` : `Compare with ${levelLabel(level)}`}</button>;
    })}
    {running.map(item => <div key={item.job_id} className="@container basis-full pt-2">
      <ScreeningStepper startedAt={item.started_at} steps={item.steps!} offset={0} plan={comparisonSteps(levelLabel(item.level))} label={`${levelLabel(item.level)} comparison progress`} />
    </div>)}
    {!open && error && <span role="alert" className="basis-full text-xs text-rose-700 dark:text-rose-300">{error}</span>}
    <Dialog open={open} dismissible={!busy} onClose={() => setOpen(false)} title="Scorecard picker" icon={<Layers />}>
      <div className="grid gap-2 sm:grid-cols-2" role="group" aria-label="Available scorecards">
        {value.levels.map(level => {
          const current = level === value.level;
          const item = compared.get(level);
          const score = current ? currentScore : item?.status === "succeeded" ? item.final_total : null;
          const range = value.ranges?.[level] ?? (current ? value.range : "");
          const comparing = comparisonIsActive(item);
          const status = current ? "Current screening level" : comparing
            ? item?.status === "queued" ? "Comparison queued" : `Scoring as ${levelLabel(level)}…`
            : score != null ? item?.kind === "screening" ? "Earlier screening" : "Comparison" : "No score yet";
          const chosen = selected === level && !comparing;
          // Purple marks only the card being chosen; the current level stays neutral, so one card is purple at a time.
          const className = cn("flex min-w-0 flex-col gap-2 rounded-xl border px-3.5 py-3 text-left",
            chosen ? "border-brand-300 bg-brand-50/80 ring-2 ring-brand-400 dark:border-brand-400/40 dark:bg-brand-500/20 dark:ring-brand-300/60"
              : current ? "border-slate-200/80 bg-slate-50/80 dark:border-white/10 dark:bg-white/[0.04]"
                : "border-slate-200/80 bg-white/70 dark:border-white/10 dark:bg-white/5");
          const content = <>
            <span className="flex items-start justify-between gap-3">
              <span className="min-w-0"><span className="block text-sm font-semibold text-slate-900">{levelLabel(level)}</span>
                {range && <span className="mt-0.5 block text-xs text-slate-600 dark:text-white/65">{range}</span>}
              </span>
              {score != null && <span className="shrink-0 text-right tabular-nums"><span className="block text-sm font-semibold text-slate-900">{scoreText(Number(score))}</span><span className="text-xs text-slate-500">/ 100</span></span>}
            </span>
            <span className={cn("mt-auto inline-flex items-center gap-1.5 text-xs font-medium", chosen ? "text-brand-800 dark:text-[#ddd3ff]" : "text-slate-600 dark:text-white/70")}>
              {current && <Check aria-hidden className="size-3.5 text-slate-500 dark:text-white/60" />}
              {comparing && <span className="grid text-brand-600 [&_svg]:size-3.5"><Spinner /></span>}{status}</span>
          </>;
          return current ? <div key={level} className={className}>{content}</div>
            : <button key={level} type="button" aria-pressed={chosen} disabled={!canChoose(level)}
              onClick={() => { setError(""); setSelected(level); }}
              className={cn(className, "transition enabled:hover:border-brand-400 disabled:cursor-default disabled:opacity-70 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500")}>{content}</button>;
        })}
      </div>
      {selected && !comparisonIsActive(earlier) && <div className="mt-4 border-t border-slate-200/70 pt-4 dark:border-white/10">
        <p className="text-sm leading-6 text-slate-600 dark:text-white/70">{confirmMessage}</p>
        <div className="mt-3 flex flex-wrap justify-end gap-2">
          <button type="button" disabled={busy} onClick={() => { setSelected(null); setError(""); }} className={buttonClass({ variant: "secondary", size: "sm" })}>Cancel</button>
          <button type="button" disabled={!canChoose(selected)} onClick={() => void change(selected)} className={buttonClass({ size: "sm" })}>{busy && <Spinner />}{confirmLabel}</button>
        </div>
      </div>}
      {error && <p role="alert" className="mt-3 text-xs text-rose-700 dark:text-rose-300">{error}</p>}
    </Dialog>
  </div>;
}
