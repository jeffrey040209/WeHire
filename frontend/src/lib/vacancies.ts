export type Rule = { name: string; requirement: string };
export type Anchor = { rating: number; description: string; points?: string };
/** Multi-level vacancies: the level whose scorecard the criterion belongs to ("" for one level). */
export type Criterion = { name: string; description: string; weight: string; anchors: Anchor[]; level?: string };

/** Company grades, most junior first. There is no mid level. */
export const LEVELS = ["intern", "junior", "senior", "lead", "manager"] as const;
export type Level = (typeof LEVELS)[number];
/** One level of a multi-level vacancy: years from min_years up to (not including) max_years, plus optional pay. */
export type LevelBand = { level: Level; min_years: number; max_years: number | null; salary_min: number | null; salary_max: number | null };
export const levelLabel = (level: string) => level ? level[0].toUpperCase() + level.slice(1) : "";
/** A multi-level vacancy's interview questions grouped by level, most junior first; one unnamed group for a
 * single-level vacancy or a set drafted before questions carried a level. */
export function questionsByLevel<T extends { level?: string }>(questions: T[]) {
  const levels = LEVELS.filter(level => questions.some(question => question.level === level));
  return levels.length ? levels.map(level => ({ level: level as string, questions: questions.filter(question => question.level === level) }))
    : [{ level: "", questions }];
}
/** "Under 3 years", "3 to under 7 years" or "3 years and above". */
export function levelRange(band: Pick<LevelBand, "min_years" | "max_years">) {
  const { min_years: low, max_years: high } = band;
  if (high == null) return `${low} years and above`;
  return low === 0 ? `Under ${high} years` : `${low} to under ${high} years`;
}
/** "Junior / Senior" for a multi-level vacancy, else its one seniority. */
export function levelsTitle(value: { levels?: LevelBand[] | null; seniority?: string }) {
  return value.levels?.length ? value.levels.map(band => levelLabel(band.level)).join(" / ") : levelLabel(value.seniority ?? "");
}
/** Same rules as the backend: levels in grade order that join up with no gaps. */
export function levelErrors(levels: LevelBand[]) {
  if (!levels.length) return [];
  if (levels.length === 1) return ["Pick at least two levels, or one level only"];
  const errors: string[] = [];
  levels.forEach((band, index) => {
    const next = levels[index + 1];
    if (next && band.max_years == null) errors.push(`Fill in where ${levelLabel(band.level)} ends.`);
    else if (band.max_years != null && band.max_years <= band.min_years) errors.push(`${levelLabel(band.level)} must end above ${band.min_years} years.`);
    if (band.salary_min != null && band.salary_max != null && band.salary_min > band.salary_max) errors.push(`${levelLabel(band.level)} minimum pay cannot exceed its maximum.`);
  });
  return errors;
}

/** Years figures written in a drafted description ("3 years", "2+ years", "1-3 years"). */
function writtenYears(text: string) {
  const found = new Set<number>();
  for (const match of text.matchAll(/(\d+(?:\.\d+)?)\s*(?:-|–|to)\s*(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b/gi)) { found.add(Number(match[1])); found.add(Number(match[2])); }
  for (const match of text.matchAll(/(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)\b/gi)) found.add(Number(match[1]));
  return [...found].sort((a, b) => a - b);
}

/** Free check of a draft against the role brief: do the years it states match the levels or minimum years?
 *  Null when neither side names a figure. */
export function draftYears(brief: Pick<Brief, "levels" | "min_experience_years">, text: string) {
  const multi = brief.levels.length > 1;
  const expected = [...new Set(multi
    ? brief.levels.flatMap(band => [band.min_years, band.max_years]).filter((n): n is number => n != null && n > 0)
    : brief.min_experience_years ? [brief.min_experience_years] : [])].sort((a, b) => a - b);
  const found = writtenYears(text);
  if (!expected.length && !found.length) return null;
  const ranges = multi ? brief.levels.map(band => `${levelLabel(band.level)}: ${levelRange(band).toLowerCase()}`).join("; ")
    : expected.length ? `at least ${expected[0]} ${expected[0] === 1 ? "year" : "years"}` : "no minimum years";
  return { ok: found.length === expected.length && found.every((n, i) => n === expected[i]), found, ranges };
}

export const DEFAULT_INTERVIEW_QUESTION_COUNT = 3;
/** Interview questions per level; matches the backend MAX_INTERVIEW_QUESTIONS. */
export const MAX_INTERVIEW_QUESTIONS = 8;

/** One step of the 0-4 rating scale; half steps are a fixed rule, not separately written anchors. */
export type ScaleStep = Anchor & { half: boolean };

/** Shown under a rating guide: what every x.5 rating means. */
export const HALF_STEP_RULE = "Half points (0.5 to 3.5): fully meets the level below, with cited evidence for part of the level above.";

/** "Meets level 3, with some evidence of level 4" for 3.5. */
export function halfStepText(rating: number) {
  const low = Math.floor(rating);
  return `Meets level ${low}, with some evidence of level ${low + 1}`;
}

/** Points for a rating: weight × rating ÷ 4, rounded half-up to two decimals, as the backend scores it. */
export function ratingPoints(weight: string | number, rating: number) {
  return (Math.round(Number(weight) * rating * 25 + 1e-9) / 100).toFixed(2);
}

/** The full 0-4 scale in half steps: each approved anchor, with the fixed half-step rule between them. */
export function ratingScale(anchors: Anchor[], weight?: string): ScaleStep[] {
  const sorted = [...anchors].sort((a, b) => a.rating - b.rating);
  return sorted.flatMap((anchor, index): ScaleStep[] => {
    const next = sorted[index + 1];
    const step: ScaleStep = { ...anchor, half: false };
    if (!next || next.rating !== anchor.rating + 1) return [step];
    const rating = anchor.rating + 0.5;
    return [step, { rating, description: halfStepText(rating), half: true, points: weight && anchor.points ? ratingPoints(weight, rating) : undefined }];
  });
}
/** Human-editable role details only. Scorecards are not part of public write payloads. */
export type Brief = {
  title: string; jd: string; responsibilities: string; seniority: string; location: string;
  employment_type: string; work_mode: string;
  min_cgpa: number | null; min_experience_years: number | null;
  salary_min: number | null; salary_max: number | null; salary_currency: string; salary_period: string;
  /** Two or more levels under one title (e.g. Junior / Senior); empty for one level. */
  levels: LevelBand[]; posted_title: string; ad_url: string;
};
export type Configuration = Brief & {
  id: number; version: number; revision: number; status: "draft" | "approved";
  mandatory_rules: Rule[]; criteria: Criterion[]; missing_evidence_policy: string;
  weight_total: string; level_weight_totals?: Record<string, string>; approval_errors: string[]; role_brief_errors: string[]; scorecard_errors: string[];
  scorecard_state: "awaiting_generation" | "needs_review" | "ready";
  scorecard_generation_available: boolean;
  generation_provenance?: { provider: string; model: string; assumptions?: string[]; proposal: { assumptions: string[]; unsupported_requirements: string[] }; source_revision: number; job_id: number } | null;
  approved_by: number | null; approved_at: string | null;
  created_at: string; updated_at: string; unknown_evidence: string; rating_to_points: string;
};
/** Advertised details for list cards: the approved version, else the draft (jd is a short preview). */
export type VacancyDetails = Pick<Brief, "seniority" | "location" | "employment_type" | "work_mode" | "min_cgpa"
  | "min_experience_years" | "salary_min" | "salary_max" | "salary_currency" | "salary_period" | "jd"> & { levels?: LevelBand[]; posted_title?: string };
export type Vacancy = {
  is_external?: boolean;
  /** Set by discard when the vacancy was never approved, so the vacancy itself was archived. */
  discarded?: boolean;
  id: number; title: string; status: "draft" | "approved" | "archived"; draft_id: number | null;
  approved_version_id: number | null; approved_version: number | null; versions?: Configuration[];
  details?: VacancyDetails | null;
  /** Active applications not yet rejected (not reviewed, on hold or shortlisted); full view only. */
  open_applications?: number;
  intake_closed_at?: string | null;
  /** Whether internal/external can still be switched (nothing has come in yet) and what the switch does; full view only. */
  type_change?: { allowed: boolean; reason: string | null; new_version: boolean; removes_rules: boolean };
};
export function editableBrief(version: Configuration): Brief {
  return {
    title: version.title, jd: version.jd, responsibilities: version.responsibilities,
    seniority: version.seniority, location: version.location, employment_type: version.employment_type,
    work_mode: version.work_mode ?? "", salary_min: version.salary_min ?? null, salary_max: version.salary_max ?? null,
    salary_currency: version.salary_currency || "MYR", salary_period: version.salary_period || "month",
    min_cgpa: version.min_cgpa ?? null, min_experience_years: version.min_experience_years ?? null,
    levels: version.levels ?? [], posted_title: version.posted_title ?? "", ad_url: version.ad_url ?? "",
  };
}
export const WORK_MODES = [["on_site", "On-site"], ["hybrid", "Hybrid"], ["remote", "Remote"]] as const;
export const SALARY_CURRENCIES = ["MYR", "SGD", "USD", "EUR", "GBP", "AUD", "IDR", "THB", "PHP", "VND", "INR", "CNY", "HKD", "JPY"];
/** "3.00 / 4.00" and "2+ years"; empty when not set. */
export function formatCgpa(value: number | null | undefined) {
  return value == null ? "" : `${value.toFixed(2)} / 4.00`;
}
export function formatExperience(value: number | null | undefined) {
  return value == null ? "" : value === 0 ? "No minimum" : `${value}+ year${value === 1 ? "" : "s"}`;
}
export function workModeLabel(value: string) {
  return WORK_MODES.find(([key]) => key === value)?.[1] ?? "";
}
/** "MYR 4,000 – 6,000 / month"; empty when no salary was given. */
export function formatSalary(value: { salary_min: number | null; salary_max: number | null; salary_currency: string; salary_period: string }) {
  const { salary_min: min, salary_max: max } = value;
  if (min == null && max == null) return "";
  const n = (x: number) => x.toLocaleString("en-US");
  const amount = min != null && max != null ? (min === max ? n(min) : `${n(min)} – ${n(max)}`) : min != null ? `From ${n(min)}` : `Up to ${n(max as number)}`;
  return `${value.salary_currency} ${amount} / ${value.salary_period === "year" ? "year" : "month"}`;
}
