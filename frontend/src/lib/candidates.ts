import { adminRequest as request } from "@/lib/admin-api";

export type CandidateRow = {
  /** person: who the row is, as talent-pool matches name people ("email:<address>" or "app:<upload id>"). */
  id: number; person: string; name: string; email: string | null; phone: string | null;
  headline: { title: string | null; employer: string | null; current: boolean } | null;
  /** Years in the field of years_for (the shown resume's vacancy); null until that screening judged them. */
  field_years: number | null; years_for: string; education: { institution: string | null; qualification: string | null } | null;
  skills: string[]; vacancies: string[]; applications: number; last_screened: string | null; read: boolean;
  recommendation?: string | null; decision?: string | null; score?: number | null;
};

export type CandidateJob = {
  title: string | null; employer: string | null; start: string | null; end: string | null; current: boolean;
  type: string | null; months: number | null; description: string | null;
};
export type CandidateStudy = { institution: string | null; qualification: string | null; field: string | null; start: string | null; end: string | null; grade: string | null; level: number };
export type CandidateLink = { kind: "linkedin" | "github" | "website"; url: string };
export type CandidateApplication = {
  application_id: number; vacancy_id: number; vacancy: string; archived: boolean; level: string | null; uploaded: string | null;
  field_years: number | null; specialist_years: number | null;
  recommendation?: string | null; decision?: string | null; score?: number | null;
};

export type CandidateProfile = {
  id: number; name: string; email: string | null; phone: string | null;
  headline: CandidateRow["headline"]; field_years: number | null; years_for: string; total_years: number | null; read: boolean;
  resume: { file_name: string; uploaded: string | null } | null;
  /** Newest application on a live vacancy; null when all the person's vacancies are archived (read-only). */
  review: { application_id: number; vacancy_id: number } | null;
  jobs: CandidateJob[]; education: CandidateStudy[]; skills: string[];
  projects: { name: string | null; description: string | null; technologies: string[] }[];
  links: CandidateLink[]; applications: CandidateApplication[];
};

/** staff: people on the user's assigned vacancies. admin: everyone, for Administration. */
export type CandidateScope = "staff" | "admin";

export const candidateApi = {
  list: (scope: CandidateScope = "staff") => request<{ items: CandidateRow[]; limited: boolean }>(`/${scope}/candidates`),
  get: (id: number, scope: CandidateScope = "staff") => request<CandidateProfile>(`/${scope}/candidates/${id}`),
};

export const profileHref = (id: number, scope: CandidateScope = "staff") => `/${scope}/candidates/${id}`;
export const listHref = (scope: CandidateScope = "staff") => scope === "admin" ? "/admin?section=candidates" : "/staff/candidates";

/** "2026-12-12 10:00:00" -> "12/12/2026". */
export const shortDate = (value: string | null) => value ? value.slice(0, 10).split("-").reverse().join("/") : "";

/** 4 -> "4 mo", 14 -> "1 yr 2 mo". */
export function duration(months: number | null) {
  if (!months) return "";
  const years = Math.floor(months / 12), rest = months % 12;
  return [years ? `${years} yr` : "", rest ? `${rest} mo` : ""].filter(Boolean).join(" ");
}

/** "CGPA 3.86/4.00" -> { value: "3.86", scale: "4.00" }; "3.5 out of 4" works too. Null when no number is written. */
export function gradeParts(grade: string | null) {
  const match = grade?.match(/(\d+(?:\.\d+)?)\s*(?:\/|out of)\s*(\d+(?:\.\d+)?)/i) ?? grade?.match(/(\d+(?:\.\d+)?)/);
  return match ? { value: match[1], scale: match[2] ?? null } : null;
}

/** The grade as written, with "Grade" in front only when it does not already name itself ("CGPA 3.86/4.00"). */
export const gradeLabel = (grade: string) => /gpa|grade|class|honou?r|distinction|merit|pass/i.test(grade) ? grade : `Grade ${grade}`;

export const yearsText = (years: number | null) => years == null ? "–" : `${Math.round(years * 10) / 10}`;

export const reviewHref = (a: { vacancy_id: number; application_id: number }) => `/staff/resumes?vacancy_id=${a.vacancy_id}&application_id=${a.application_id}`;
