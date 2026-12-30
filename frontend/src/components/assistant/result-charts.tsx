"use client";

import { useEffect, useState } from "react";
import { adminRequest as request } from "@/lib/admin-api";
import { COLORS, LevelGraph, Pie, standing } from "@/components/disc-report";
import type { SavedDisc } from "@/components/disc-response";
import { BellCurve, clockText, ordinal, shownPercentile, type SavedIq } from "@/components/iq-result";
import type { ResultChart } from "./contracts";

type Results = { builtin_disc?: SavedDisc | null; builtin_iq?: SavedIq | null };
type Load = { data?: Results; error?: string };

const valid = (chart: ResultChart) => ["disc", "iq"].includes(chart.kind)
  && [chart.application_id, chart.vacancy_id].every(n => Number.isSafeInteger(n) && n > 0)
  && chart.id === `result:${chart.kind}:${chart.application_id}`;

/** One read of the access-checked staff endpoint per application, shared by its DISC and IQ charts. */
function useResults(ids: number[]) {
  const key = ids.join(",");
  const [loads, setLoads] = useState<Record<number, Load>>({});
  useEffect(() => {
    let alive = true;
    for (const id of key.split(",").filter(Boolean).map(Number)) {
      request<Results>(`/staff/applications/${id}/assessments`)
        .then(data => alive && setLoads(current => ({ ...current, [id]: { data } })))
        .catch((e: Error) => alive && setLoads(current => ({ ...current, [id]: { error: e.message } })));
    }
    return () => { alive = false; };
  }, [key]);
  return loads;
}

function Frame({ chart, title, children }: { chart: ResultChart; title: string; children: React.ReactNode }) {
  return <li className="overflow-hidden rounded-2xl border border-brand-200/60 bg-white/85 shadow-[0_1px_2px_rgb(40_24_80/0.04),0_18px_36px_-30px_rgb(76_29_149/0.45)] dark:border-brand-400/20 dark:bg-white/[0.04]">
    <div className="flex items-center gap-3 border-b border-brand-100/80 px-4 py-2.5 dark:border-white/10">
      <p className="min-w-0 flex-1 truncate text-[14px] font-semibold text-slate-900 dark:text-white">{title}<span className="ml-2 font-normal text-slate-500">Application {chart.application_id}</span></p>
      <a href={`/staff/resumes?vacancy_id=${chart.vacancy_id}&application_id=${chart.application_id}`} aria-label={`Open application ${chart.application_id}`} className="shrink-0 rounded-full px-2.5 py-1 text-xs font-medium text-brand-700 hover:bg-brand-50 dark:text-brand-300 dark:hover:bg-white/10">Open</a>
    </div>
    <div className="@container p-4">{children}</div>
  </li>;
}

function Disc({ value }: { value: SavedDisc }) {
  const { scores } = value, graph = scores.graphs?.difference;
  return <>
    {graph ? <div className="grid items-center gap-4 @lg:grid-cols-[minmax(0,14rem)_1fr]">
      <LevelGraph difference title="Overall profile" caption="Most minus least choices" graph={graph} />
      <ul className="space-y-1.5">{graph.map(item => <li key={item.factor} className="flex items-center gap-2.5 rounded-lg bg-slate-50/80 px-3 py-2 text-sm dark:bg-white/[0.04]">
        <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: COLORS[item.factor] }} />
        <span className="min-w-0 flex-1 truncate text-slate-700 dark:text-slate-600">{item.name}</span>
        <span className="font-semibold tabular-nums text-slate-900 dark:text-white">Level {item.level}</span>
        <span className="shrink-0 text-xs text-slate-500">{standing(item.level)}</span>
      </li>)}</ul>
    </div> : <div className="grid items-center gap-4 @lg:grid-cols-[minmax(0,12rem)_1fr]">
      <Pie scores={scores} />
      <ul className="space-y-1.5">{scores.factors.map(item => <li key={item.factor} className="flex items-center gap-2.5 rounded-lg bg-slate-50/80 px-3 py-2 text-sm dark:bg-white/[0.04]">
        <span aria-hidden className="size-2.5 shrink-0 rounded-full" style={{ backgroundColor: COLORS[item.factor] }} />
        <span className="min-w-0 flex-1 truncate text-slate-700 dark:text-slate-600">{item.name}</span>
        <span className="font-semibold tabular-nums text-slate-900 dark:text-white">{item.percentage}%</span>
      </li>)}</ul>
    </div>}
    <p className="mt-3 text-xs leading-5 text-slate-500">{value.reused ? "Reused from the candidate's other application. " : ""}Self-report on provisional norms; level 4 is the midline. Not evidence of job suitability.</p>
  </>;
}

function Iq({ value }: { value: SavedIq }) {
  const result = value.result;
  return <>
    <div className="flex items-end gap-4">
      <p className="text-5xl font-semibold leading-none tracking-tight text-brand-700 tabular-nums dark:text-[#ddd3ff]" style={{ fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' }}>{result.iq}</p>
      <p className="pb-0.5 text-sm leading-5 text-slate-600 dark:text-slate-500"><span className="font-semibold text-slate-900 dark:text-white">{ordinal(shownPercentile(result.percentile))} percentile</span><br />{result.correct} of {result.questions} correct · {result.score}/{result.max_score} points · {clockText(result.duration_seconds)}</p>
    </div>
    <div className="mt-3"><BellCurve compact value={result} /></div>
    <p className="mt-1 text-xs leading-5 text-slate-500">{value.reused ? "Reused from the candidate's other application. " : ""}Indicative result on WeHire&apos;s provisional scale (mean {result.mean}, SD {result.standard_deviation}). Not evidence of job suitability.</p>
  </>;
}

export function ResultCharts({ results }: { results: ResultChart[] }) {
  const charts = results.filter(valid);
  const loads = useResults([...new Set(charts.map(chart => chart.application_id))]);
  if (!charts.length) return null;
  return <ul aria-label="Assessment results" className="mt-4 grid max-w-[36rem] grid-cols-1 gap-3">
    {charts.map(chart => {
      const load = loads[chart.application_id], value = chart.kind === "disc" ? load?.data?.builtin_disc : load?.data?.builtin_iq;
      return <Frame key={chart.id} chart={chart} title={chart.kind === "disc" ? "DISC profile" : "IQ result"}>
        {load?.error ? <p role="alert" className="text-sm text-red-700 dark:text-red-300">{load.error}</p>
          : !load ? <div aria-label="Loading result" className="h-48 animate-pulse rounded-xl bg-slate-100 dark:bg-white/5" />
          : !value ? <p className="text-sm text-slate-500">This result is no longer available.</p>
          : chart.kind === "disc" ? <Disc value={value as SavedDisc} /> : <Iq value={value as SavedIq} />}
      </Frame>;
    })}
  </ul>;
}
