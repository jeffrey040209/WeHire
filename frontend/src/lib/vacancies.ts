export type Rule = { name: string; requirement: string };
export type Anchor = { rating: number; description: string; points?: string };
export type Criterion = { name: string; description: string; weight: string; anchors: Anchor[] };
/** Human-editable role details only. Scorecards are not part of public write payloads. */
export type Brief = {
  title: string; jd: string; responsibilities: string; seniority: string; location: string;
  employment_type: string; work_mode: string;
  min_cgpa: number | null; min_experience_years: number | null;
  salary_min: number | null; salary_max: number | null; salary_currency: string; salary_period: string;
};
export type Configuration = Brief & {
  id: number; version: number; revision: number; status: "draft" | "approved";
  mandatory_rules: Rule[]; criteria: Criterion[]; missing_evidence_policy: string;
  weight_total: string; approval_errors: string[]; role_brief_errors: string[]; scorecard_errors: string[];
  scorecard_state: "awaiting_generation" | "needs_review" | "ready";
  scorecard_generation_available: boolean;
  generation_provenance?: { provider: string; model: string; assumptions?: string[]; proposal: { assumptions: string[]; unsupported_requirements: string[] }; source_revision: number; job_id: number } | null;
  approved_by: number | null; approved_at: string | null;
  created_at: string; updated_at: string; unknown_evidence: string; rating_to_points: string;
};
/** Advertised details for list cards: the approved version, else the draft (jd is a short preview). */
export type VacancyDetails = Pick<Brief, "seniority" | "location" | "employment_type" | "work_mode" | "min_cgpa"
  | "min_experience_years" | "salary_min" | "salary_max" | "salary_currency" | "salary_period" | "jd">;
export type Vacancy = {
  is_external?: boolean;
  /** Set by discard when the vacancy was never approved, so the vacancy itself was archived. */
  discarded?: boolean;
  id: number; title: string; status: "draft" | "approved" | "archived"; draft_id: number | null;
  approved_version_id: number | null; approved_version: number | null; versions?: Configuration[];
  details?: VacancyDetails | null;
};
export function editableBrief(version: Configuration): Brief {
  return {
    title: version.title, jd: version.jd, responsibilities: version.responsibilities,
    seniority: version.seniority, location: version.location, employment_type: version.employment_type,
    work_mode: version.work_mode ?? "", salary_min: version.salary_min ?? null, salary_max: version.salary_max ?? null,
    salary_currency: version.salary_currency || "MYR", salary_period: version.salary_period || "month",
    min_cgpa: version.min_cgpa ?? null, min_experience_years: version.min_experience_years ?? null,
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
