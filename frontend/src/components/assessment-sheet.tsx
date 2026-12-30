"use client";
import { useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import { Citation } from "@/components/ui/evidence";
import { RevealIn, RevealScope, TypedText, revealPlan, type RevealSlot } from "@/components/ui/typing-reveal";
import { cn } from "@/components/ui/styles";

type Cite = { evidence_id: number; source_id: number; quote: string };
type Source = { source_id: number; location: string; text: string };
export type SheetStrength = { title?: string | null; explanation: string; citations: Cite[] };
export type SheetGap = { criterion_id: number; significance: string; explanation: string };

const eligibilityText: Record<string, { text: string; warn: boolean }> = {
  no_mandatory_checks: { text: "no mandatory checks", warn: false },
  met: { text: "eligibility met", warn: false },
  not_met: { text: "eligibility not met", warn: true },
  unknown: { text: "eligibility unknown", warn: true },
};
/** Older recommendations have no title: use the phrase the model bolded, else a plain label. */
function strengthTitle(strength: SheetStrength) {
  if (strength.title) return strength.title;
  const bold = strength.explanation.match(/\*\*([^*\n]+)\*\*/)?.[1]?.trim();
  return bold ? bold.charAt(0).toUpperCase() + bold.slice(1) : "Strength";
}
const row = "grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-4 gap-y-1.5 py-5 sm:grid-cols-[1.75rem_minmax(0,15rem)_minmax(0,1fr)] sm:gap-x-8";
const body = "col-start-2 text-sm leading-6 text-slate-600 sm:col-start-3 dark:text-slate-500";

/**
 * The AI recommendation as an assessment sheet: the category, a plain count line, the reasoning, then
 * one aligned row per gap (question mark, criterion name) and per strength (tick, short title).
 */
export function AssessmentSheet({ category, rationale, strengths, gaps, criterionNames, sources, eligibility, highlights, reveal = false, revealKey = 0 }: {
  category: string; rationale: string; strengths: SheetStrength[]; gaps: SheetGap[]; criterionNames: Record<number, string>;
  sources: Source[]; eligibility: string; highlights: string[];
  /** Just generated while staff watched: reveal the text in reading order (see ui/typing-reveal). */
  reveal?: boolean; revealKey?: string | number;
}) {
  const check = eligibilityText[eligibility] ?? { text: `eligibility ${eligibility.replaceAll("_", " ")}`, warn: true };
  // Reading order: category, rationale, each gap, then each strength's title and explanation.
  const plan = revealPlan([category, rationale, ...gaps.map(gap => gap.explanation),
    ...strengths.flatMap(strength => [strengthTitle(strength), strength.explanation])]);
  const gapSlot = (index: number) => plan[2 + index];
  const strengthSlots = (index: number): [RevealSlot, RevealSlot] => [plan[2 + gaps.length + index * 2], plan[3 + gaps.length + index * 2]];
  return <section aria-label="AI recommendation" className="rounded-2xl bg-white/80 p-6 shadow-[0_1px_3px_rgb(33_31_43/0.06)] ring-1 ring-slate-200/70 sm:p-8 dark:bg-white/[0.03] dark:ring-white/10"><RevealScope active={reveal} revealKey={revealKey}>
    <div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 border-b border-slate-200/70 pb-5 dark:border-white/10">
      <div><p className="text-sm text-slate-500 dark:text-slate-400">AI recommendation</p><h4 className="mt-1 text-2xl font-semibold tracking-tight text-slate-950 dark:text-white"><TypedText text={category} slot={plan[0]} /></h4></div>
      <p className="text-sm text-slate-500 dark:text-slate-500">
        <span className="font-semibold tabular-nums text-slate-900 dark:text-white">{strengths.length}</span> {strengths.length === 1 ? "strength" : "strengths"}
        <span aria-hidden className="mx-2.5 text-slate-300 dark:text-white/20">|</span>
        {gaps.length ? <><span className="font-semibold tabular-nums text-amber-700 dark:text-amber-300">{gaps.length}</span> {gaps.length === 1 ? "gap" : "gaps"}</> : "no gaps flagged"}
        <span aria-hidden className="mx-2.5 text-slate-300 dark:text-white/20">|</span>
        <span className={cn(check.warn && "font-medium text-amber-700 dark:text-amber-300")}>{check.text}</span>
      </p>
    </div>
    <p className="mt-5 max-w-3xl text-[16px] leading-7 text-slate-600 dark:text-slate-600"><TypedText text={rationale} slot={plan[1]} highlights={highlights} /></p>
    <dl className="mt-7 divide-y divide-slate-200/70 border-y border-slate-200/70 dark:divide-white/10 dark:border-white/10">
      {gaps.map((gap, gapIndex) => <RevealIn key={`gap-${gap.criterion_id}`} at={gapSlot(gapIndex)} className={row}>
        <dt className="row-span-2 sm:row-span-1"><span aria-hidden className="grid size-6 place-items-center rounded-full border-[1.5px] border-[#c2853a] text-[14px] font-semibold text-[#a86a22] dark:border-amber-300/60 dark:text-amber-300">?</span></dt>
        <dt className="min-w-0"><span className="block text-sm font-semibold text-slate-900 dark:text-white">{criterionNames[gap.criterion_id] ?? `Criterion ${gap.criterion_id}`}</span><span className="mt-0.5 block text-xs text-[#a86a22] dark:text-amber-300">{gap.significance === "significant" ? "Significant gap" : gap.significance === "moderate" ? "Moderate gap" : "Gap"}</span></dt>
        <dd className={body}><TypedText text={gap.explanation} slot={gapSlot(gapIndex)} highlights={highlights} /></dd>
      </RevealIn>)}
      {strengths.map((strength, index) => <StrengthRow key={index} strength={strength} sources={sources} highlights={highlights} slots={strengthSlots(index)} />)}
      {!gaps.length && !strengths.length && <div className="py-5 text-sm text-slate-500">No strengths or gaps were listed for this recommendation.</div>}
    </dl>
  </RevealScope></section>;
}

function StrengthRow({ strength, sources, highlights, slots }: { strength: SheetStrength; sources: Source[]; highlights: string[]; slots: [RevealSlot, RevealSlot] }) {
  const [open, setOpen] = useState(false);
  const count = strength.citations.length;
  return <RevealIn at={slots[0]} className={row}>
    <dt className="row-span-2 sm:row-span-1"><span aria-hidden className="grid size-6 place-items-center rounded-full bg-[#2f6b4f] text-white dark:bg-emerald-400/20 dark:text-emerald-300"><Check className="size-3.5" strokeWidth={3} /></span></dt>
    <dt className="min-w-0 text-sm font-semibold text-slate-900 dark:text-white"><TypedText text={strengthTitle(strength)} slot={slots[0]} /></dt>
    <dd className={body}>
      <TypedText text={strength.explanation} slot={slots[1]} highlights={highlights} />
      {count > 0 && <> <button type="button" aria-expanded={open} onClick={() => setOpen(value => !value)} className="ml-1 inline-flex items-center gap-0.5 whitespace-nowrap rounded text-xs font-medium text-brand-700 underline decoration-brand-700/25 underline-offset-4 hover:decoration-brand-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:text-[#cfc6ff] dark:decoration-[#cfc6ff]/30">
        {count} {count === 1 ? "source" : "sources"}<ChevronDown aria-hidden className={cn("size-3 transition-transform", open && "rotate-180")} />
      </button></>}
      {open && <div className="mt-3 space-y-2.5">{strength.citations.map((cite, n) => { const source = sources.find(item => item.source_id === cite.source_id); return <Citation key={n} evidenceId={cite.evidence_id} location={source?.location} quote={cite.quote} sourceText={source?.text} />; })}</div>}
    </dd>
  </RevealIn>;
}
