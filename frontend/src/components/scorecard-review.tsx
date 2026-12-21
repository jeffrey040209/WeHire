"use client";

import { useId, useState, type CSSProperties } from "react";
import { ChevronDown, ClipboardCheck, LockKeyhole } from "lucide-react";
import { Alert } from "@/components/ui/feedback";
import { cn } from "@/components/ui/styles";
import { HALF_STEP_RULE, levelLabel, levelRange, ratingScale, type Configuration } from "@/lib/vacancies";

const serif = { fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' } as const;

/** One hue, stepped from deep to light, so each criterion keeps a stable swatch across the strip and the list. */
function shade(index: number, count: number) {
  const strength = count <= 1 ? 100 : Math.round(100 - (index / (count - 1)) * 62);
  return `color-mix(in oklab, var(--color-brand-600) ${strength}%, var(--color-brand-100))`;
}

/** Applied draft or approved scorecard, separate from unapplied AI proposals. Shared by the studio and the admin overview. */
export function ScorecardReview({ version, dirty = false }: { version?: Configuration; dirty?: boolean }) {
  const headingId = useId();
  const [focus, setFocus] = useState<number | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const rules = version?.mandatory_rules ?? [];
  // Multi-level vacancies have one scorecard per level; show one level at a time.
  const levels = version?.levels?.length ? version.levels : [];
  const level = levels.find(band => band.level === picked)?.level ?? levels[0]?.level ?? "";
  const everything = version?.criteria ?? [];
  const criteria = levels.length ? everything.filter(c => c.level === level) : everything;
  const hasScorecard = Boolean(everything.length || rules.length);
  const provenance = version?.generation_provenance;
  const unsupported = provenance?.proposal.unsupported_requirements ?? [];
  const total = Number(levels.length ? version?.level_weight_totals?.[level] ?? 0 : version?.weight_total ?? 0);
  const approved = version?.status === "approved";

  return <section className="space-y-8" aria-labelledby={headingId}>
    <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-3">
      <div className="min-w-0">
        <p className="text-[12px] font-semibold uppercase tracking-[0.18em] text-slate-500">Scorecard</p>
        <h2 id={headingId} className="mt-1.5 text-2xl font-semibold text-slate-900">Saved scorecard</h2>
        <p className="mt-1.5 max-w-xl text-sm leading-6 text-slate-500">{levels.length ? "Each level has its own criteria and weights. A resume is scored against the level its years of experience fall in." : "How applications to this version are screened. AI proposals that were not applied are kept separately."}</p>
      </div>
      {hasScorecard && <span className={cn("inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium",
        approved ? "border-emerald-200 text-emerald-700 dark:border-emerald-400/25 dark:text-emerald-300" : "border-slate-200 text-slate-600")}>
        {approved ? <><LockKeyhole aria-hidden className="size-3" />Approved · read-only</> : "Draft"}
      </span>}
    </header>

    {!hasScorecard && <div className="rounded-2xl border border-dashed border-slate-300 px-6 py-10 text-center">
      <ClipboardCheck aria-hidden strokeWidth={1.5} className="mx-auto size-7 text-slate-400" />
      <p className="mt-3 text-sm font-medium text-slate-800">No scorecard applied yet</p>
      <p className="mx-auto mt-1 max-w-sm text-sm leading-6 text-slate-500">Generate a proposal from the saved brief, review it, then choose “Apply proposal to draft”.</p>
    </div>}
    {dirty && hasScorecard && <Alert tone="warning">This scorecard reflects the saved brief. Save changed role details before reviewing; changed context requires a new scorecard.</Alert>}

    {hasScorecard && version && <>
      {levels.length > 0 && <div role="tablist" aria-label="Scorecard level" className="inline-flex flex-wrap rounded-full bg-slate-100 p-1 ring-1 ring-slate-200/70 dark:bg-white/5 dark:ring-white/10">
        {levels.map(band => <button key={band.level} type="button" role="tab" aria-selected={level === band.level} onClick={() => { setPicked(band.level); setFocus(null); }}
          className={cn("h-9 rounded-full px-4 text-sm font-medium transition", level === band.level ? "bg-[#1c171d] text-white shadow dark:bg-white dark:text-[#1c171d]" : "text-slate-600 hover:text-slate-900 dark:text-white/65 dark:hover:text-white")}>
          {levelLabel(band.level)} scorecard<span className="sr-only">, {levelRange(band)}</span></button>)}
      </div>}
      <dl className="grid grid-cols-3 divide-x divide-slate-200/80 border-y border-slate-200/80">
        {([["Mandatory rules", String(rules.length)], ["Criteria", String(criteria.length)], ["Weight allocated", `${total}%`]] as const).map(([label, value]) =>
          <div key={label} className="px-4 py-4 first:pl-0 sm:px-6 sm:first:pl-0">
            <dt className="text-xs text-slate-500">{label}</dt>
            <dd style={serif} className="mt-1 text-[1.9rem] leading-none tracking-tight text-slate-900">{value}</dd>
          </div>)}
      </dl>

      <section aria-label="Mandatory rules">
        <div className="flex items-baseline justify-between gap-3">
          <h3 className="text-sm font-semibold text-slate-900">Mandatory rules</h3>
          <span className="text-xs tabular-nums text-slate-500">{rules.length} {rules.length === 1 ? "rule" : "rules"}</span>
        </div>
        {rules.length ? <ol className="mt-3 border-t border-slate-200/80">
          {rules.map((r, i) => <li key={i} className="grid grid-cols-[1.75rem_minmax(0,1fr)] gap-x-3 border-b border-slate-200/80 px-1 py-3.5">
            <span className="pt-0.5 text-xs tabular-nums text-slate-400">{String(i + 1).padStart(2, "0")}</span>
            <div className="min-w-0"><p className="break-words text-[16px] font-medium text-slate-900">{r.name}</p><p className="mt-0.5 break-words text-sm leading-6 text-slate-500">{r.requirement}</p></div>
          </li>)}
        </ol> : <p className="mt-2 text-sm text-slate-500">No mandatory rules saved.</p>}
      </section>

      {criteria.length > 0 && <section aria-label="Weighted criteria">
        <div className="flex items-baseline justify-between gap-3">
          <h3 className="text-sm font-semibold text-slate-900">Weighted criteria</h3>
          <span className="text-xs tabular-nums text-slate-500">{total}% of the score</span>
        </div>
        {/* Weight distribution: one segment per criterion; hovering a segment or a row highlights its pair. */}
        <div aria-hidden className="mt-3 flex h-2.5 gap-[2px] overflow-hidden rounded-full" onMouseLeave={() => setFocus(null)}>
          {criteria.map((c, i) => <span key={i} title={`${c.name} · ${Number(c.weight)}%`} onMouseEnter={() => setFocus(i)}
            className="h-full transition-opacity duration-200 first:rounded-l-full last:rounded-r-full"
            style={{ flexGrow: Math.max(Number(c.weight) || 0, 0.5), flexBasis: 0, background: shade(i, criteria.length), opacity: focus === null || focus === i ? 1 : 0.3 }} />)}
          {total < 100 && <span className="h-full rounded-r-full bg-slate-200" style={{ flexGrow: 100 - total, flexBasis: 0 }} />}
        </div>

        <ol className="mt-5 border-t border-slate-200/80">
          {criteria.map((c, i) => <li key={i} className="border-b border-slate-200/80" onMouseEnter={() => setFocus(i)} onMouseLeave={() => setFocus(null)}>
            <details className="group">
              <summary className={cn("grid cursor-pointer list-none grid-cols-[1.75rem_minmax(0,1fr)_auto_1rem] items-center gap-x-3 rounded-lg px-1 py-3.5 transition-colors [&::-webkit-details-marker]:hidden",
                focus === i && "bg-slate-50/80 dark:bg-white/[0.03]")}>
                <span className="text-xs tabular-nums text-slate-400">{String(i + 1).padStart(2, "0")}</span>
                <span className="flex min-w-0 items-center gap-2.5">
                  <span aria-hidden className="size-2.5 shrink-0 rounded-[3px]" style={{ background: shade(i, criteria.length) } as CSSProperties} />
                  <span className="break-words text-[16px] font-medium text-slate-900">{c.name}</span>
                </span>
                <span className="text-right tabular-nums"><span className="text-base font-semibold text-slate-900">{Number(c.weight)}</span><span className="ml-0.5 text-xs text-slate-400">%</span></span>
                <ChevronDown aria-hidden className="size-4 text-slate-400 transition-transform duration-200 group-open:rotate-180" />
              </summary>
              <div className="pb-5 pl-[2.6rem] pr-1">
                <p className="break-words text-sm leading-6 text-slate-600">{c.description}</p>
                {c.anchors.length > 0 && <><ol aria-label={`Rating guide for ${c.name}`} className="mt-4 space-y-1.5">
                  {ratingScale(c.anchors, c.weight).map(a => (
                    <li key={a.rating} className={cn("flex items-start gap-3 rounded-xl px-3.5 py-3", a.half ? "bg-slate-50/40 dark:bg-white/[0.015]" : "bg-slate-50/80 dark:bg-white/[0.03]")}>
                      <span aria-label={`Rating ${a.rating}`} className={cn("grid size-6 shrink-0 place-items-center rounded-full bg-surface text-xs font-semibold tabular-nums ring-1 ring-inset ring-slate-200", a.half ? "text-slate-500" : "text-slate-700")}>{a.rating}</span>
                      <p className={cn("min-w-0 flex-1 break-words pt-0.5 text-sm leading-6", a.half ? "text-slate-500" : "text-slate-600")}>{a.description}</p>
                      {a.points && <span className="shrink-0 pt-0.5 text-xs leading-6 tabular-nums text-slate-400">{Number(a.points)} pts</span>}
                    </li>
                  ))}
                </ol><p className="mt-3 text-xs leading-5 text-slate-500">{HALF_STEP_RULE}</p></>}
              </div>
            </details>
          </li>)}
        </ol>
      </section>}

      <footer className="space-y-3 text-xs leading-5 text-slate-500">
        <p><span className="font-medium text-slate-700">How points work.</span> Each criterion is rated 0–4 in half steps. Points = weight × rating ÷ 4, rounded half-up to two decimals per criterion, then added up. Missing evidence stays unknown instead of scoring zero. DISC is assessed separately.</p>
        {provenance && <div>
          <p>Drafted with AI from the saved role brief.</p>
          {unsupported.length > 0 && <details className="group mt-1.5">
            <summary className="inline-flex cursor-pointer list-none items-center gap-1 font-medium text-amber-700 hover:text-amber-800 dark:text-amber-300 [&::-webkit-details-marker]:hidden">
              {unsupported.length} {unsupported.length === 1 ? "requirement" : "requirements"} not enforced, because the role brief doesn’t state them
              <ChevronDown aria-hidden className="size-3.5 transition-transform group-open:rotate-180" />
            </summary>
            <ul className="mt-2.5 space-y-1.5 border-l-2 border-amber-200 pl-3.5 text-[14px] leading-5 text-slate-600 dark:border-amber-400/30">{unsupported.map((note, n) => <li key={n}>{note}</li>)}</ul>
          </details>}
        </div>}
      </footer>
    </>}
  </section>;
}
