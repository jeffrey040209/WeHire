import { adminRequest as request } from "@/lib/admin-api";

/** An HR / culture competency with what it means and a suggested behavioural question. */
export type Competency = { key?: string; name: string; description: string; question: string };
/** A competency staff can pick when adding one. */
export type LibraryCompetency = { name: string; description: string; question: string };

/** The HR / culture competencies of a vacancy. */
export type CompetencySet = {
  competencies: Competency[];
  /** "new" until the first save. */
  status: "new" | "draft" | "approved";
  revision: number;
  approved_at: string | null;
  approved_by: string | null;
  updated_at: string | null;
};

export type CompetenciesView = {
  competency_set: CompetencySet;
  /** levels: the levels with their own interview questions, most junior first; empty for a one-level role. */
  role: { title: string; levels: string[]; seniority: string };
  role_approved: boolean;
  can_edit: boolean;
  library: LibraryCompetency[];
};

export type CompetencyDefaultsView = { competencies: Competency[]; built_in: boolean; library: LibraryCompetency[] };

export type CompetenciesEdit = { revision: number; competencies: Competency[] };

const base = (vacancyId: number) => `/staff/vacancies/${vacancyId}/interview-competencies`;

export const competencyApi = {
  get: (vacancyId: number) => request<CompetenciesView>(base(vacancyId)),
  save: (vacancyId: number, body: CompetenciesEdit) => request<CompetenciesView>(base(vacancyId), "PUT", body),
  approve: (vacancyId: number, revision: number) => request<CompetenciesView>(`${base(vacancyId)}/approve`, "POST", { revision }),
  defaults: () => request<CompetencyDefaultsView>("/admin/interview-competencies"),
  saveDefaults: (competencies: Competency[]) => request<CompetencyDefaultsView>("/admin/interview-competencies", "PUT", { competencies }),
};
