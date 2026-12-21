"use client";

import { useRef, useState } from "react";
import { ChevronDown, GraduationCap, Layers } from "lucide-react";
import { useConfirm } from "@/components/ui/dialog";
import { Spinner } from "@/components/ui/feedback";
import { cn } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import { levelLabel } from "@/lib/vacancies";

/** Which level of a multi-level vacancy an application was scored against, and why. */
export type ScreeningLevel = {
  level: string; source: "experience" | "staff"; experience_years: number | null; range: string; levels: string[];
  /** Years from jobs judged relevant to the vacancy; they placed the level. Missing or null on older screenings. */
  relevant_years?: number | null;
  /** Dated internships counted inside experience_years. Missing on screenings saved before they were counted. */
  internships?: { title: string; employer: string; period: string; months: number }[];
  /** A staff change still being scored. */
  pending?: string;
};

export function experienceText(years: number | null) {
  return years == null ? "No dated jobs" : `${years} ${years === 1 ? "year" : "years"}`;
}

/** Level pill with a staff override: choosing another level scores the resume again against that scorecard. */
export function LevelTag({ applicationId, value, disabled, onChanged }: { applicationId: number; value: ScreeningLevel; disabled?: boolean; onChanged: () => void }) {
  const [confirm, dialog] = useConfirm();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef<Record<string, string>>({});
  const shown = value.pending ?? value.level;
  async function change(level: string) {
    if (level === shown) return;
    if (!await confirm({ title: `Score as ${levelLabel(level)}?`, message: `The resume is scored again against the ${levelLabel(level)} scorecard, then a new recommendation and quality check run. This level stays until staff change it again.`, confirmLabel: `Score as ${levelLabel(level)}` })) return;
    key.current[level] ??= crypto.randomUUID();
    setBusy(true); setError("");
    try {
      await request(`/staff/applications/${applicationId}/level`, "POST", { level }, { "Idempotency-Key": key.current[level] });
      delete key.current[level];
      onChanged();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const why = value.pending ? `Rescoring as ${levelLabel(value.pending)}…` : value.source === "staff" ? "Set by staff" : value.relevant_years != null && value.experience_years != null
    ? `By relevant experience: ${experienceText(value.relevant_years)} of ${experienceText(value.experience_years)}`
    : `By experience: ${experienceText(value.experience_years)}`;
  return <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
    <label className={cn("relative inline-flex h-6 items-center gap-1 rounded-full bg-brand-50 pl-2 pr-6 text-xs font-medium text-brand-800 ring-1 ring-inset ring-brand-100 dark:bg-brand-500/15 dark:text-[#ddd3ff] dark:ring-brand-400/20",
      !disabled && !busy && "hover:ring-brand-300")}>
      <Layers aria-hidden className="size-3" />
      <span className="sr-only">Level for application {applicationId}</span>
      <select value={shown} disabled={disabled || busy || Boolean(value.pending)} onChange={e => void change(e.target.value)}
        style={{ appearance: "none", background: "none", border: 0, padding: 0, height: "auto", minHeight: 0, boxShadow: "none" }}
        className="cursor-pointer text-xs font-medium text-inherit outline-none disabled:cursor-default">
        {value.levels.map(level => <option key={level} value={level}>{levelLabel(level)}</option>)}
      </select>
      {busy ? <span className="absolute right-1.5 grid [&_svg]:size-3"><Spinner /></span> : <ChevronDown aria-hidden className="pointer-events-none absolute right-2 size-3" />}
    </label>
    <span className="text-xs text-slate-500 dark:text-white/55">{why}</span>
    {/* With relevance judged, the review's "Experience counted" list shows internships and whether they counted. */}
    {!value.pending && value.source === "experience" && value.relevant_years == null && value.internships?.map((item, index) =>
      <span key={index} title={[item.title, item.employer].filter(Boolean).join(" · ")} className="inline-flex h-6 max-w-full items-center gap-1.5 rounded-full bg-slate-100 px-2.5 text-xs text-slate-600 ring-1 ring-inset ring-slate-200/80 dark:bg-white/[0.06] dark:text-white/70 dark:ring-white/10">
        <GraduationCap aria-hidden className="size-3 shrink-0" />
        <span className="font-medium">Includes internship</span>
        <span className="truncate tabular-nums">{item.period} · {item.months} {item.months === 1 ? "month" : "months"}{item.employer && ` at ${item.employer}`}</span>
      </span>)}
    {error && <span role="alert" className="basis-full text-xs text-rose-700 dark:text-rose-300">{error}</span>}
    {dialog}
  </span>;
}
