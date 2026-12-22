"use client";
import type { ReactNode } from "react";
import { ArrowLeft } from "lucide-react";
import { Badge } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { CandidatePhoto } from "@/components/ui/candidate-photo";
import { decisionTones, recommendationTones } from "@/components/ui/tones";
import { formatDate } from "@/lib/datetime";
import { levelLabel } from "@/lib/vacancies";
import type { ScoreCalculation, ScoreCriterion } from "@/components/rubric-score";

/** The parts of a review-queue item the comparison reads; everything is already loaded by the queue. */
export type CompareItem = {
  application_id: number; candidate_email: string; candidate_name?: string | null; is_external?: boolean; created_at: string;
  category: string | null; outdated: boolean; calculation: ScoreCalculation | null; level?: { level: string } | null;
  recommendation: { strengths: { title?: string | null; explanation: string }[]; gaps: { criterion_id: number; significance: string }[] } | null;
  experience?: { total_years: number | null; relevant_years: number | null; field_years?: number | null } | null;
  resume_checks?: { check: "experience" | "cgpa"; state: "met" | "not_met" | "unknown" }[];
  decisions: { outcome: string }[];
};

const nameOf = (i: CompareItem) => i.candidate_name || i.candidate_email;
const total = (i: CompareItem) => Number(i.calculation?.final_total ?? 0);
const num = (value: number) => String(Math.round(value * 100) / 100);
const pointsOf = (c?: ScoreCriterion) => Number(c?.points ?? 0);
const gapsOf = (i: CompareItem) => Object.fromEntries((i.recommendation?.gaps ?? [])
  .filter(g => g.significance === "significant" || g.significance === "moderate").map(g => [g.criterion_id, g.significance]));
const criterionOf = (i: CompareItem, id: number) => i.calculation?.criteria?.find(c => c.criterion_id === id);

/** Criteria and scorecard a comparison needs: only applications scored on the same scorecard compare. */
export function scorecardKey(i: CompareItem) {
  const ids = (i.calculation?.criteria ?? []).map(c => c.criterion_id).sort((a, b) => a - b);
  return i.calculation?.final_total == null || !ids.length ? null : `${i.level?.level ?? ""}:${ids.join(",")}`;
}

/** Plain sentences on what separates the top two and how far the third is behind, computed from the ratings. */
function separation(items: CompareItem[], criteria: ScoreCriterion[]) {
  const [a, b, c] = [...items].sort((x, y) => total(y) - total(x));
  const lines: ReactNode[] = [];
  const lead = Math.round((total(a) - total(b)) * 100) / 100;
  lines.push(lead === 0
    ? <><strong>{nameOf(a)}</strong> and <strong>{nameOf(b)}</strong> tie on <strong>{num(total(a))}</strong>.</>
    : <><strong>{nameOf(a)}</strong> leads <strong>{nameOf(b)}</strong> by <strong>{num(lead)} points</strong>.</>);
  const deltas = criteria.map(k => ({ name: k.name, ra: criterionOf(a, k.criterion_id)?.rating, rb: criterionOf(b, k.criterion_id)?.rating,
    diff: pointsOf(criterionOf(a, k.criterion_id)) - pointsOf(criterionOf(b, k.criterion_id)) })).filter(d => Math.abs(d.diff) >= 0.005);
  const wins = (who: CompareItem, sign: 1 | -1) => {
    const list = deltas.filter(d => d.diff * sign > 0).sort((x, y) => Math.abs(y.diff) - Math.abs(x.diff)).slice(0, 2);
    if (!list.length) return;
    lines.push(<><strong>{nameOf(who)}</strong> rates higher on {list.map((d, n) => <span key={d.name}>{n ? " and " : ""}{d.name} ({sign > 0 ? d.ra : d.rb} vs {sign > 0 ? d.rb : d.ra}, +{num(Math.abs(d.diff))} points)</span>)}.</>);
  };
  wins(a, 1); wins(b, -1);
  if (!deltas.length) lines.push(<>They have the same rating on every criterion, so the evidence and experience below decide it.</>);
  const ga = gapsOf(a), gb = gapsOf(b);
  const shared = criteria.filter(k => ga[k.criterion_id] && gb[k.criterion_id]).map(k => k.name);
  if (shared.length) lines.push(<>Both have a gap in {shared.join(" and ")}.</>);
  if (c) {
    const behind = Math.round((total(a) - total(c)) * 100) / 100;
    const worst = criteria.map(k => ({ name: k.name, rc: criterionOf(c, k.criterion_id)?.rating, ra: criterionOf(a, k.criterion_id)?.rating,
      diff: pointsOf(criterionOf(a, k.criterion_id)) - pointsOf(criterionOf(c, k.criterion_id)) })).sort((x, y) => y.diff - x.diff)[0];
    if (behind > 0) lines.push(<><strong>{nameOf(c)}</strong> is {num(behind)} points behind {nameOf(a)}{worst && worst.diff > 0 ? <>, mostly on {worst.name} (rated {worst.rc} vs {worst.ra})</> : null}.</>);
  }
  return lines;
}

function Experience({ item }: { item: CompareItem }) {
  const e = item.experience;
  if (!e) return <p className="text-sm text-slate-500 dark:text-white/50">Not counted</p>;
  if (e.field_years != null && e.relevant_years != null) {
    const field = Math.max(e.field_years, e.relevant_years);
    return <div>
      <p className="text-sm text-slate-600 dark:text-white/70"><strong className="text-[15px] font-semibold tabular-nums text-slate-900 dark:text-white">{e.relevant_years}</strong> specialist of <strong className="text-[15px] font-semibold tabular-nums text-slate-900 dark:text-white">{e.field_years}</strong> years in field</p>
      {field > 0 && <div aria-hidden className="mt-2 flex h-1.5 gap-[3px]">
        {e.relevant_years > 0 && <span className="rounded-full bg-brand-500 dark:bg-[#a594ff]" style={{ flexGrow: e.relevant_years, flexBasis: 0 }} />}
        {field - e.relevant_years > 0 && <span className="rounded-full bg-brand-200 dark:bg-[#a594ff]/30" style={{ flexGrow: field - e.relevant_years, flexBasis: 0 }} />}
      </div>}
    </div>;
  }
  return <div>
    <p className="text-sm text-slate-600 dark:text-white/70"><strong className="text-[15px] font-semibold tabular-nums text-slate-900 dark:text-white">{e.total_years ?? 0}</strong> years counted{e.relevant_years != null && <> · {e.relevant_years} relevant</>}</p>
    <p className="mt-1 text-xs leading-5 text-slate-500 dark:text-white/45">Older screening without the field and specialist split. Reassess matching to compare like for like.</p>
  </div>;
}

const checkName = { experience: "Minimum years", cgpa: "Minimum CGPA" } as const;
const checkState = { met: ["success", "Met"], not_met: ["warning", "Below minimum"], unknown: ["neutral", "Not stated"] } as const;

/**
 * Two or three applications scored on the same scorecard, side by side: total, each criterion's rating with the
 * best one highlighted, then experience, resume checks, strengths and gaps. Read-only; decisions stay on each review.
 */
export function CandidateCompare({ items, onBack, onOpen }: { items: CompareItem[]; onBack: () => void; onOpen: (id: number) => void }) {
  const criteria = [...(items[0]?.calculation?.criteria ?? [])].sort((a, b) => Number(b.weight) - Number(a.weight) || a.name.localeCompare(b.name));
  const top = Math.max(...items.map(total));
  const level = items[0]?.level?.level;
  const columns = { gridTemplateColumns: `minmax(11rem,14rem) repeat(${items.length}, minmax(0, 1fr))` };
  const row = "grid items-center gap-x-3 border-t border-slate-200/70 py-3 first:border-t-0 dark:border-white/[0.07]";
  const label = (title: string, hint?: string) => <div className="min-w-0 pr-2"><p className="text-sm font-medium text-slate-800 dark:text-white/90">{title}</p>{hint && <p className="mt-0.5 text-xs text-slate-500 dark:text-white/45">{hint}</p>}</div>;

  return <div className="mt-6 space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <div className="min-w-0">
        <h2 className="text-xl font-semibold tracking-tight">Compare candidates</h2>
        <p className="mt-1 text-sm text-slate-500 dark:text-white/55">{level ? `${levelLabel(level)} scorecard · ` : ""}Rubric points from resumes, not a hiring probability.</p>
      </div>
      <button type="button" onClick={onBack} className={buttonClass({ variant: "secondary", size: "sm" })}><ArrowLeft aria-hidden />Back to applications</button>
    </div>

    {/* Narrow screens scroll sideways; wide screens drop the scroll box so the candidate header can stay pinned. */}
    <div className="overflow-x-auto lg:overflow-visible">
      <div className="min-w-[46rem] space-y-4">
        {/* Who is compared: pinned while the rows scroll. */}
        <section aria-label="Compared candidates" className={cn(cardClass, "z-10 grid gap-x-3 p-4 sm:p-5 lg:sticky lg:top-24")} style={columns}>
          <p className="self-end pr-2 text-xs leading-5 text-slate-500 dark:text-white/45">Same scorecard, weights and 0–4 scale for everyone.</p>
          {items.map(i => {
            const tied = items.filter(o => total(o) === total(i)).length > 1;
            const tone = recommendationTones[i.category ?? ""], decision = decisionTones[i.decisions[0]?.outcome ?? "not_reviewed"];
            return <div key={i.application_id} className="min-w-0 border-l border-slate-200/70 pl-3 dark:border-white/10">
              <div className="flex min-w-0 items-center gap-2.5">
                <CandidatePhoto applicationId={i.application_id} email={nameOf(i)} size="md" />
                <div className="min-w-0"><p className="truncate text-sm font-semibold">{nameOf(i)}</p><p className="truncate text-xs text-slate-500 dark:text-white/45">Application {i.application_id} · {formatDate(i.created_at)}{i.is_external ? " · External" : ""}</p></div>
              </div>
              <p className="mt-3 flex items-baseline gap-1.5">
                <span className="text-3xl font-semibold tracking-tight tabular-nums">{num(total(i))}</span>
                <span className="text-sm text-slate-400 dark:text-white/40">/ 100</span>
                {tied && total(i) === top && <span className="ml-1 rounded-full bg-brand-50 px-2 py-px text-[11px] font-medium text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-[#a594ff]/15 dark:text-[#cfc6ff] dark:ring-[#a594ff]/25">Tied</span>}
              </p>
              <div className="mt-2 flex flex-wrap gap-1.5">
                <Badge tone={tone?.badge ?? "neutral"}>{tone?.label ?? "No recommendation"}</Badge>
                <Badge tone={decision?.badge ?? "neutral"} dot>{decision?.label ?? "Not reviewed"}</Badge>
              </div>
              <button type="button" onClick={() => onOpen(i.application_id)} className="mt-2.5 text-xs font-medium text-brand-600 hover:underline dark:text-[#cfc6ff]">Open review</button>
            </div>;
          })}
        </section>

        <section aria-label="What separates them" className={cn(cardClass, "p-4 sm:p-5")}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-[15px] font-semibold tracking-tight text-slate-900 dark:text-white">What separates them</h3>
            <span className="rounded-full bg-white/70 px-2.5 py-0.5 text-[11px] font-medium text-slate-500 ring-1 ring-inset ring-slate-200 dark:bg-white/5 dark:text-white/55 dark:ring-white/10">Worked out from the ratings</span>
          </div>
          <ul className="mt-3 space-y-1.5 border-t border-slate-200/70 pt-3 text-sm leading-6 text-slate-600 dark:border-white/[0.07] dark:text-white/70">{separation(items, criteria).map((line, n) => <li key={n} className="flex gap-2.5"><span aria-hidden className="mt-[0.6rem] size-1.5 shrink-0 rounded-full bg-brand-300 dark:bg-[#a594ff]/60" /><span className="min-w-0">{line}</span></li>)}</ul>
        </section>

        <section aria-label="Score per criterion" className={cn(cardClass, "p-4 sm:p-5")}>
          <h3 className="text-sm font-semibold">Score per criterion</h3>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-white/45">Sorted by weight. The highest rating in each row is highlighted; amber marks a gap named by the recommendation.</p>
          <div className="mt-3">
            {criteria.map(k => {
              const ratings = items.map(i => criterionOf(i, k.criterion_id)?.rating ?? null);
              const best = Math.max(...ratings.map(r => r ?? -1));
              const differs = new Set(ratings).size > 1;
              return <div key={k.criterion_id} className={row} style={columns}>
                {label(k.name, `Weight ${num(Number(k.weight))}%`)}
                {items.map((i, n) => {
                  const c = criterionOf(i, k.criterion_id), rating = ratings[n], gap = gapsOf(i)[k.criterion_id], win = differs && rating === best;
                  return <div key={i.application_id} className={cn("min-w-0 rounded-xl px-3 py-2", win && "bg-brand-50/80 ring-1 ring-inset ring-brand-100 dark:bg-[#a594ff]/10 dark:ring-[#a594ff]/20")}>
                    <p className="flex items-baseline justify-between gap-2 text-sm">
                      <span><strong className="font-semibold tabular-nums">{c?.points ?? "–"}</strong><span className="text-xs text-slate-400 dark:text-white/40"> / {num(Number(k.weight))}</span></span>
                      <span className="text-xs text-slate-500 dark:text-white/50">{win && <span className="font-semibold text-brand-700 dark:text-[#cfc6ff]">Highest · </span>}{rating == null ? "Not rated" : `Rated ${rating}`}</span>
                    </p>
                    <span aria-hidden className="relative mt-2 block h-1.5 rounded-full bg-slate-200/70 dark:bg-white/10">
                      {rating != null && <span className={cn("absolute inset-y-0 left-0 rounded-full bg-gradient-to-r", gap ? "from-amber-200 to-amber-400 dark:from-[#fbbf24]/40 dark:to-[#fbbf24]" : "from-brand-300 to-brand-600 dark:from-[#a594ff]/50 dark:to-[#a594ff]")} style={{ width: `${rating * 25}%` }} />}
                      {rating != null && <span className={cn("absolute top-1/2 size-3 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white dark:ring-[#26242d]", gap ? "bg-amber-500 dark:bg-[#fbbf24]" : "bg-brand-600 dark:bg-[#a594ff]")} style={{ left: `${rating * 25}%` }} />}
                    </span>
                    {gap && <span className="mt-2 inline-flex rounded-full bg-amber-50 px-2 py-px text-[11px] font-medium text-amber-800 ring-1 ring-inset ring-amber-200 dark:bg-[#fbbf24]/10 dark:text-[#fcd34d] dark:ring-[#fcd34d]/25">{gap === "significant" ? "Significant gap" : "Moderate gap"}</span>}
                  </div>;
                })}
              </div>;
            })}
            <div className={row} style={columns}>
              {label("Total", "Sum of points")}
              {items.map(i => <div key={i.application_id} className="flex items-baseline justify-between gap-2 px-3 text-sm">
                <strong className="text-base font-semibold tabular-nums">{num(total(i))}</strong>
                <span className="text-xs text-slate-500 dark:text-white/50">{total(i) === top ? (items.filter(o => total(o) === top).length > 1 ? "Tied for first" : "Highest") : `${num(top - total(i))} behind`}</span>
              </div>)}
            </div>
          </div>
        </section>

        <section aria-label="Experience and evidence" className={cn(cardClass, "p-4 sm:p-5")}>
          <h3 className="text-sm font-semibold">Experience and evidence</h3>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-white/45">Years are counted from jobs and internships, never projects. Strengths and gaps come from each AI recommendation.</p>
          <div className="mt-3">
            <div className={row} style={columns}>{label("Experience", "Field and specialist years")}{items.map(i => <div key={i.application_id} className="min-w-0 px-3"><Experience item={i} /></div>)}</div>
            <div className={row} style={columns}>{label("Resume checks", "Vacancy minimums")}{items.map(i => <div key={i.application_id} className="flex min-w-0 flex-wrap gap-1.5 px-3">
              {(i.resume_checks ?? []).length ? i.resume_checks!.map(c => <Badge key={c.check} tone={checkState[c.state][0]}>{checkName[c.check]}: {checkState[c.state][1]}</Badge>) : <span className="text-sm text-slate-500 dark:text-white/50">None set</span>}
            </div>)}</div>
            <div className={cn(row, "items-start")} style={columns}>{label("Strengths", "Top three")}{items.map(i => <div key={i.application_id} className="min-w-0 px-3">
              {i.recommendation?.strengths.length ? <ul className="list-disc space-y-1 pl-4 text-sm leading-5 text-slate-600 marker:text-brand-300 dark:text-white/70">{i.recommendation.strengths.slice(0, 3).map((s, n) => <li key={n}>{s.title || s.explanation}</li>)}</ul> : <span className="text-sm text-slate-500 dark:text-white/50">None listed</span>}
              {i.outdated && <Badge tone="warning" className="mt-2">Recommendation outdated</Badge>}
            </div>)}</div>
            <div className={cn(row, "items-start")} style={columns}>{label("Gaps", "Moderate or significant")}{items.map(i => {
              const gaps = gapsOf(i);
              const names = criteria.filter(k => gaps[k.criterion_id]);
              return <div key={i.application_id} className="flex min-w-0 flex-wrap gap-1.5 px-3">{names.length ? names.map(k => <span key={k.criterion_id} className="rounded-2xl bg-amber-50 px-2.5 py-0.5 text-xs font-medium leading-5 text-amber-800 ring-1 ring-inset ring-amber-200 dark:bg-[#fbbf24]/10 dark:text-[#fcd34d] dark:ring-[#fcd34d]/25">{k.name} · {gaps[k.criterion_id]}</span>) : <span className="text-sm text-slate-500 dark:text-white/50">No gaps named</span>}</div>;
            })}</div>
          </div>
        </section>
      </div>
    </div>
  </div>;
}
