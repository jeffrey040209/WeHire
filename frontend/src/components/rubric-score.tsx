"use client";
import { useRef, useState, type ReactNode } from "react";
import { ChevronDown, TriangleAlert } from "lucide-react";
import { halfStepText, levelLabel } from "@/lib/vacancies";
import { cn } from "@/components/ui/styles";

export type ScoreCriterion = {
  criterion_id: number; name: string; description?: string; weight: string; state: string;
  rating: number | null; points: string | null; anchors?: { rating: number; description: string }[];
};
export type ScoreCalculation = {
  earned_points: string; final_total: string | null; assessed_weight: string; unresolved_weight: string; criteria?: ScoreCriterion[];
};

const DETAIL_OPEN_KEY = "wehire:scoring-detail-open";
const gapPill: Record<string, { label: string; className: string }> = {
  significant: { label: "Significant gap", className: "bg-amber-50 text-amber-800 ring-amber-200 dark:bg-amber-400/10 dark:ring-amber-300/25" },
  moderate: { label: "Moderate gap", className: "bg-amber-50/70 text-amber-800 ring-amber-200/80 dark:bg-amber-400/10 dark:ring-amber-300/20" },
};
/** "30.00" reads as "30"; "26.25" stays as it is. */
const plain = (value: string) => String(Number(value));
/** The approved meaning of a rating, shown on hover. Half steps use the fixed rule, never generated text. */
function meaning(c: ScoreCriterion) {
  if (c.rating === null) return "Not rated";
  const anchor = c.anchors?.find(a => a.rating === c.rating);
  if (anchor) return `Rating ${c.rating}: ${anchor.description}`;
  return Number.isInteger(c.rating) ? `Rating ${c.rating} of 4` : `Rating ${c.rating}: ${halfStepText(c.rating)}`;
}

/**
 * The resume score at the top of a review: the total, where its points came from, one track per
 * criterion, and the full scoring detail (children) one click away. Clicking a criterion opens its detail.
 */
/** level: the scorecard a multi-level vacancy scored against, so points are never compared across levels. */
export function RubricScore({ calculation, gaps, level, children }: { calculation: ScoreCalculation | null; gaps: Record<number, string>; level?: string; children: ReactNode }) {
  const [open, setOpen] = useState(() => { try { return localStorage.getItem(DETAIL_OPEN_KEY) === "1"; } catch { return false; } });
  const detail = useRef<HTMLDivElement>(null);
  function show(next: boolean) { setOpen(next); try { localStorage.setItem(DETAIL_OPEN_KEY, next ? "1" : "0"); } catch { /* storage unavailable */ } }
  function openCriterion(id: number) {
    show(true);
    // The detail stays mounted while hidden, so its criterion cards exist once it is shown.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      const target = document.getElementById(`criterion-${id}`) ?? detail.current;
      if (!target) return;
      target.scrollIntoView({ behavior: "smooth", block: "start" });
      if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches)
        target.animate([{ boxShadow: "0 0 0 3px rgb(139 92 246 / 0.45)" }, { boxShadow: "0 0 0 3px rgb(139 92 246 / 0)" }], { duration: 1800, delay: 350, easing: "ease-out" });
    }));
  }
  const criteria = [...(calculation?.criteria ?? [])].sort((a, b) => Number(b.weight) - Number(a.weight));
  const partial = !!calculation && calculation.final_total === null;
  const warm = (id: number) => ["significant", "moderate"].includes(gaps[id] ?? "");
  const gapCount = criteria.filter(c => warm(c.criterion_id)).length;

  return <section aria-label="Rubric score" className="relative overflow-hidden rounded-2xl border border-brand-100/80 bg-gradient-to-br from-white/90 via-white/70 to-brand-50/60 p-5 shadow-[0_1px_2px_rgb(15_23_42/0.04),0_18px_40px_-24px_rgb(91_76_196/0.35)] sm:p-6 dark:border-white/10 dark:from-white/[0.06] dark:via-white/[0.04] dark:to-brand-500/[0.07]">
    <span aria-hidden className="pointer-events-none absolute -right-20 -top-24 size-64 rounded-full bg-brand-400/10 blur-3xl dark:bg-brand-400/15" />
    <div className="relative flex flex-wrap items-end justify-between gap-4">
      <div>
        <p className="text-sm font-medium text-slate-500 dark:text-white/60">{!calculation ? "Rubric score" : partial ? "Partial earned points" : "Final rubric points"}{calculation && level && <span className="text-slate-400 dark:text-white/45"> · {levelLabel(level)} scorecard</span>}</p>
        {calculation ? <p className="mt-1.5 flex items-baseline gap-1.5">
          <span className="text-[2.75rem] font-semibold leading-none tracking-tight tabular-nums text-slate-950 dark:text-white">{calculation.final_total ?? calculation.earned_points}</span>
          <span className="text-lg font-medium text-slate-400 dark:text-white/40">/ 100</span>
        </p> : <p className="mt-1.5 text-sm text-slate-600 dark:text-white/70">No score yet. It appears here once resume matching finishes.</p>}
      </div>
      {criteria.length > 0 && <div className="flex flex-wrap gap-1.5 text-xs">
        <span className="rounded-full bg-white/80 px-2.5 py-1 font-medium text-slate-600 ring-1 ring-inset ring-slate-200 dark:bg-white/5 dark:text-white/70 dark:ring-white/10">{criteria.length} criteria</span>
        {gapCount > 0 && <span className="inline-flex items-center gap-1.5 rounded-full bg-white/80 px-2.5 py-1 font-medium text-slate-600 ring-1 ring-inset ring-slate-200 dark:bg-white/5 dark:text-white/70 dark:ring-white/10"><span aria-hidden className="size-1.5 rounded-full bg-amber-400" />{gapCount} with gaps</span>}
      </div>}
    </div>

    {criteria.length > 0 && <>
      {/* Where the points came from: one piece per criterion, sized by its weight and filled by what it earned. */}
      <div aria-hidden className="relative mt-5 flex h-2 gap-[3px]">
        {criteria.map((c, i) => <span key={c.criterion_id} title={`${c.name}: ${c.points ?? "not rated"} of ${plain(c.weight)}`} className="relative overflow-hidden rounded-full bg-brand-100/80 dark:bg-white/10" style={{ flexGrow: Number(c.weight), flexBasis: 0 }}>
          <span className={cn("score-fill absolute inset-y-0 left-0 rounded-full", warm(c.criterion_id) ? "bg-amber-400" : "bg-brand-500 dark:bg-brand-400")} style={{ width: `${(c.rating ?? 0) * 25}%`, animationDelay: `${100 + i * 50}ms` }} />
        </span>)}
      </div>
      <p className="relative mt-2.5 text-xs text-slate-500 dark:text-white/50">Rubric points from the resume, not a hiring probability.</p>
    </>}
    {partial && <p className="relative mt-3 flex items-start gap-2 rounded-xl bg-amber-50/80 px-3 py-2 text-xs leading-5 text-amber-900 ring-1 ring-inset ring-amber-200/70 dark:bg-amber-400/10 dark:ring-amber-300/20"><TriangleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />{plain(calculation.unresolved_weight)}% of the weight is not rated in this older result, so there is no final score. Reassess matching to rate every criterion.</p>}

    {criteria.length > 0 && <div className="@container relative mt-5">
      <div aria-hidden className="hidden grid-cols-[minmax(0,15rem)_minmax(0,1fr)_6.5rem] gap-x-6 px-3 pb-1 text-[12px] font-medium text-slate-400 @xl:grid dark:text-white/40">
        <span>Criterion</span>
        <span className="relative h-4">{[0, 1, 2, 3, 4].map(step => <span key={step} className="absolute -translate-x-1/2 tabular-nums" style={{ left: `${step * 25}%` }}>{step}</span>)}</span>
        <span className="text-right">Points</span>
      </div>
      <ol className="divide-y divide-slate-200/60 dark:divide-white/[0.07]">{criteria.map((c, i) => {
        const gap = gaps[c.criterion_id], pill = gap ? gapPill[gap] : undefined, rated = c.rating !== null, amber = warm(c.criterion_id);
        const delay = { animationDelay: `${150 + i * 60}ms` };
        return <li key={c.criterion_id}><button type="button" onClick={() => openCriterion(c.criterion_id)} title={meaning(c)} aria-controls="scoring-detail"
          className="group grid w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-2.5 rounded-xl px-3 py-3 text-left transition-colors hover:bg-white/80 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 @xl:grid-cols-[minmax(0,15rem)_minmax(0,1fr)_6.5rem] dark:hover:bg-white/[0.05]">
          <span className="min-w-0">
            <span className="block text-sm font-medium leading-5 text-slate-800 transition-colors group-hover:text-brand-700 dark:text-white/90 dark:group-hover:text-[#cfc6ff]">{c.name}</span>
            <span className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-slate-500 dark:text-white/50">Weight {plain(c.weight)}%{pill && <span className={cn("rounded-full px-2 py-px font-medium ring-1 ring-inset", pill.className)}>{pill.label}</span>}</span>
          </span>
          <span className="relative order-last col-span-2 block h-6 @xl:order-none @xl:col-span-1">
            <span className={cn("absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full", rated ? "bg-slate-200/70 dark:bg-white/10" : "border border-dashed border-slate-300 dark:border-white/20")} />
            {rated && <span className={cn("score-fill absolute left-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-gradient-to-r", amber ? "from-amber-200 to-amber-400" : "from-brand-300 to-brand-600 dark:from-brand-400/60 dark:to-brand-400")} style={{ width: `${c.rating! * 25}%`, ...delay }} />}
            {[0, 1, 2, 3, 4].map(step => <span key={step} aria-hidden className="absolute top-[calc(50%+7px)] size-[3px] -translate-x-1/2 rounded-full bg-slate-300 dark:bg-white/20" style={{ left: `${step * 25}%` }} />)}
            {rated && <span className={cn("score-dot absolute top-1/2 size-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-[3px] ring-white transition-transform group-hover:scale-110 dark:ring-white/15", amber ? "bg-amber-500 shadow-[0_2px_8px_rgb(217_119_6/0.35)]" : "bg-brand-600 shadow-[0_2px_8px_rgb(91_76_196/0.4)] dark:bg-brand-400")} style={{ left: `${c.rating! * 25}%`, ...delay }} />}
          </span>
          <span className="text-right">
            <span className="block whitespace-nowrap text-sm"><span className="font-semibold tabular-nums text-slate-900 dark:text-white">{c.points ?? "–"}</span><span className="text-xs text-slate-400 dark:text-white/40"> / {plain(c.weight)}</span></span>
            <span className="block text-xs text-slate-500 dark:text-white/50">{rated ? `Rated ${c.rating} / 4` : "Not rated"}</span>
          </span>
        </button></li>;
      })}</ol>
    </div>}

    <div className={cn("relative border-t border-slate-200/70 pt-2 dark:border-white/10", criteria.length ? "mt-3" : "mt-5")}>
      <h4><button type="button" aria-expanded={open} aria-controls="scoring-detail" onClick={() => show(!open)} className="group flex w-full items-center gap-3 rounded-xl px-3 py-3 text-left transition-colors hover:bg-white/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 dark:hover:bg-white/[0.05]">
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-semibold text-slate-900 dark:text-white">How each criterion was scored</span>
          <span className="mt-0.5 block text-xs text-slate-500 dark:text-white/50">Explanations, resume quotes, rating anchors and reassessment</span>
        </span>
        <span className="shrink-0 text-xs font-medium text-slate-500 dark:text-white/55">{open ? "Hide" : "Show"}</span>
        <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-slate-400 transition-transform duration-200", open && "rotate-180 text-brand-500")} />
      </button></h4>
      <div id="scoring-detail" ref={detail} hidden={!open} className="scroll-mt-24 px-1 pb-1 pt-3">{children}</div>
    </div>
  </section>;
}
