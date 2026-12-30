import { Clock3, Target, TimerOff } from "lucide-react";
import { useId } from "react";
import { cn } from "@/components/ui/styles";

export type IqBand = { first: number; last: number; points_each: number; correct: number; questions: number };
export type IqMark = { question: number; answered: boolean; correct: boolean };
export type IqOutcome = {
  method: string; iq: number; percentile: number; min: number; max: number; mean: number; standard_deviation: number;
  score: number; max_score: number; correct: number; answered: number; questions: number; bands: IqBand[];
  timed_out: boolean; duration_seconds: number;
};
export type SavedIq = { id: number; application_id: number; questionnaire_id: string; submitted_at: string; status: string; result: IqOutcome; marks?: IqMark[]; reused?: boolean };

export function ordinal(value: number) {
  // Decimals take the suffix of their last digit: 99.2nd, 0.1st, 99.9th.
  const digits = String(value).replace(".", ""), ones = Number(digits.at(-1)), tens = Number.isInteger(value) ? value % 100 : 0;
  return `${value}${tens >= 11 && tens <= 13 ? "th" : ones === 1 ? "st" : ones === 2 ? "nd" : ones === 3 ? "rd" : "th"}`;
}
export const clockText = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
export const shownPercentile = (value: number) => value >= 1 && value <= 99 ? Math.round(value) : value;

/** Normal curve over the reported scale, shaded below 85 and from 130, with the candidate's position. */
export function BellCurve({ value, compact = false }: { value: IqOutcome; compact?: boolean }) {
  const titleId = useId();
  const { min, max, mean, standard_deviation: sd } = value;
  // Compact keeps labels legible in narrow places such as the assistant panel.
  const W = compact ? 400 : 640, left = 24, right = W - 24, base = 176, top = 30;
  const x = (iq: number) => left + (iq - min) / (max - min) * (right - left);
  const y = (iq: number) => base - (base - top) * Math.exp(-0.5 * ((iq - mean) / sd) ** 2);
  const area = (from: number, to: number) => {
    const points = [];
    for (let iq = from; iq <= to; iq += 0.5) points.push(`${x(iq).toFixed(1)},${y(iq).toFixed(1)}`);
    return `M${x(from).toFixed(1)},${base} L${points.join(" L")} L${x(to).toFixed(1)},${base} Z`;
  };
  const outline = Array.from({ length: (max - min) * 2 + 1 }, (_, i) => min + i / 2).map((iq, i) => `${i ? "L" : "M"}${x(iq).toFixed(1)},${y(iq).toFixed(1)}`).join(" ");
  const you = Math.min(max, Math.max(min, value.iq)), anchor = you < min + 8 ? "start" : you > max - 8 ? "end" : "middle";
  const ticks = Array.from({ length: Math.round((max - min) / sd) + 1 }, (_, i) => min + i * sd);
  const gap = value.iq - mean;
  return <svg viewBox={`0 0 ${W} 232`} role="img" aria-labelledby={titleId} className="h-auto w-full overflow-visible">
    <title id={titleId}>{`Normal distribution from IQ ${min} to ${max}, average ${mean}. Your result, ${value.iq}, is marked on the curve, ${gap === 0 ? "at the average" : `${Math.abs(gap)} ${gap > 0 ? "above" : "below"} the average`}.`}</title>
    <path d={area(min, 85)} className="fill-rose-200/80 dark:fill-rose-400/25" />
    <path d={area(85, 130)} className="fill-brand-100 dark:fill-brand-400/20" />
    <path d={area(130, max)} className="fill-brand-500/80 dark:fill-brand-400/60" />
    <path d={outline} fill="none" strokeWidth={2} strokeLinejoin="round" className="stroke-brand-700 dark:stroke-brand-300" />
    <line x1={left} x2={right} y1={base} y2={base} strokeWidth={1} className="stroke-slate-300 dark:stroke-white/20" />
    <line x1={x(mean)} x2={x(mean)} y1={base} y2={top} strokeWidth={1.5} className="stroke-brand-600 dark:stroke-brand-300" />
    {Math.abs(you - 70) > 12 && <text x={x(70)} y={y(70) - 14} textAnchor="middle" className="fill-rose-700 text-[12px] font-medium dark:fill-rose-300">Below 85</text>}
    {Math.abs(you - 137.5) > 12 && <text x={x(137.5)} y={y(137.5) - 14} textAnchor="middle" className="fill-brand-700 text-[12px] font-medium dark:fill-brand-300">Top 2%</text>}
    {ticks.map(tick => <g key={tick}>
      <line x1={x(tick)} x2={x(tick)} y1={base} y2={base + 5} strokeWidth={1} className="stroke-slate-300 dark:stroke-white/25" />
      <text x={x(tick)} y={base + 20} textAnchor="middle" className="fill-slate-700 text-[13px] font-semibold tabular-nums dark:fill-slate-700">{tick}</text>
      <text x={x(tick)} y={base + 36} textAnchor="middle" className="fill-slate-400 text-[12px] tabular-nums">{tick === mean ? "mean" : `${tick > mean ? "+" : "−"}${Math.abs((tick - mean) / sd)}σ`}</text>
    </g>)}
    <line x1={x(you)} x2={x(you)} y1={base} y2={Math.min(y(you), base - 20) - 12} strokeWidth={2} className="stroke-red-600 dark:stroke-red-400" />
    <circle cx={x(you)} cy={Math.min(y(you), base - 20) - 12} r={5} strokeWidth={2.5} className="fill-red-600 stroke-white dark:fill-red-400 dark:stroke-slate-900" />
    <text x={x(you)} y={Math.min(y(you), base - 20) - 24} textAnchor={anchor} className="fill-red-600 text-[14px] font-semibold dark:fill-red-400">You · {value.iq}</text>
  </svg>;
}

export function IqResult({ value, staff = false }: { value: SavedIq; staff?: boolean }) {
  const result = value.result, percentile = shownPercentile(result.percentile);
  return <section aria-label="IQ test result" className="space-y-5">
    <div className="overflow-hidden rounded-[1.6rem] border border-brand-200/70 bg-white/80 shadow-[0_1px_2px_rgb(40_24_80/0.04),0_24px_48px_-34px_rgb(76_29_149/0.45)] dark:border-brand-400/20 dark:bg-white/[0.04]">
      <div className="grid gap-6 p-5 sm:p-7 md:grid-cols-[minmax(0,13rem)_1fr] md:items-center">
        <div>
          <p className="text-sm font-medium text-slate-500">{staff ? "Measured IQ" : "Your measured IQ"}</p>
          <p className="mt-1 text-7xl font-semibold leading-none tracking-tight text-brand-700 tabular-nums dark:text-[#ddd3ff]" style={{ fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' }}>{result.iq}</p>
          <p className="mt-3 text-sm leading-6 text-slate-600">{staff ? "This result is" : "Your IQ was measured at"} {staff ? "equivalent" : <><span className="font-semibold text-slate-900 dark:text-white">{result.iq}</span>, equivalent</>} to the <span className="font-semibold text-slate-900 dark:text-white">{ordinal(percentile)} percentile</span>, with a standard deviation of {result.standard_deviation}.</p>
        </div>
        <BellCurve value={result} />
      </div>
      <dl className="grid grid-cols-2 border-t border-brand-100/80 text-sm sm:grid-cols-3 dark:border-white/10">
        <div className="p-4 sm:px-7"><dt className="flex items-center gap-1.5 text-xs text-slate-500"><Target aria-hidden className="size-3.5" />Correct answers</dt><dd className="mt-1 font-semibold tabular-nums">{result.correct} <span className="font-normal text-slate-400">of {result.questions}</span></dd></div>
        <div className="border-l border-brand-100/80 p-4 sm:px-7 dark:border-white/10"><dt className="text-xs text-slate-500">Weighted points</dt><dd className="mt-1 font-semibold tabular-nums">{result.score} <span className="font-normal text-slate-400">of {result.max_score}</span></dd></div>
        <div className="col-span-2 border-t border-brand-100/80 p-4 sm:col-span-1 sm:border-l sm:border-t-0 sm:px-7 dark:border-white/10"><dt className="flex items-center gap-1.5 text-xs text-slate-500">{result.timed_out ? <TimerOff aria-hidden className="size-3.5" /> : <Clock3 aria-hidden className="size-3.5" />}Time used</dt><dd className="mt-1 font-semibold tabular-nums">{clockText(result.duration_seconds)}{result.timed_out && <span className="font-normal text-slate-500"> · time limit reached</span>}</dd></div>
      </dl>
    </div>
    <div>
      <h4 className="text-sm font-semibold">By difficulty</h4>
      <ul className="mt-3 grid gap-2.5 sm:grid-cols-2">{result.bands.map(band => <li key={band.first} className="rounded-xl bg-slate-50/70 px-4 py-3 ring-1 ring-inset ring-slate-200/60 dark:bg-white/[0.03] dark:ring-white/10">
        <div className="flex items-baseline justify-between gap-3 text-sm"><span>Questions {band.first}–{band.last} <span className="text-xs text-slate-500">· {band.points_each} {band.points_each === 1 ? "point" : "points"} each</span></span><span className="font-semibold tabular-nums">{band.correct}/{band.questions}</span></div>
        <div aria-hidden className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-200/70 dark:bg-white/10"><div className="h-full rounded-full bg-brand-500" style={{ width: `${band.correct / band.questions * 100}%` }} /></div>
      </li>)}</ul>
    </div>
    {staff && value.marks && <Marks marks={value.marks} />}
    <p className="text-xs leading-5 text-slate-500">{value.reused ? `Taken on ${value.submitted_at} for another application and reused here, as IQ results count for every role applied to within six months.` : `Submitted ${value.submitted_at}.`} Indicative result from a timed 35-puzzle test, scored on WeHire&apos;s provisional scale (0–80 weighted points mapped to IQ {result.min}–{result.max}). It is not a clinical assessment and does not affect screening points, ranking or recommendations.</p>
  </section>;
}

function Marks({ marks }: { marks: IqMark[] }) {
  const right = marks.filter(mark => mark.correct).length, skipped = marks.filter(mark => !mark.answered).length;
  return <div>
    <h4 className="text-sm font-semibold">Question by question</h4>
    <p className="mt-1 text-xs text-slate-500">{right} correct · {marks.length - right - skipped} incorrect · {skipped} unanswered</p>
    <ol className="mt-3 grid grid-cols-7 gap-1.5 sm:grid-cols-[repeat(18,minmax(0,1fr))]">{marks.map(mark => <li key={mark.question}
      title={`Question ${mark.question}: ${mark.correct ? "correct" : mark.answered ? "incorrect" : "unanswered"}`}
      className={cn("grid h-8 place-items-center rounded-lg text-xs font-semibold tabular-nums ring-1 ring-inset",
        mark.correct ? "bg-emerald-50 text-emerald-700 ring-emerald-200 dark:bg-emerald-500/10 dark:text-emerald-300 dark:ring-emerald-400/25"
          : mark.answered ? "bg-rose-50 text-rose-700 ring-rose-200 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-400/25"
            : "border border-dashed border-slate-300 text-slate-400 ring-transparent dark:border-white/20")}>
      <span className="sr-only">Question </span>{mark.question}<span className="sr-only">{mark.correct ? " correct" : mark.answered ? " incorrect" : " unanswered"}</span></li>)}</ol>
  </div>;
}
