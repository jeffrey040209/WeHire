import { adminRequest as request } from "@/lib/admin-api";

/** The AI job writing a level's questions, if any. */
export type BankJob = { id: number; status: string; failure_reason: string | null } | null;
export const jobRunning = (job: BankJob) => job?.status === "queued" || job?.status === "running";

export type QuestionType = "concept" | "scenario" | "debugging" | "experience" | "coding";

/** One technical question; skill labels what it tests; solution is a coding question's code (answer then says why it
 * works); answer_levels is empty or four texts, for ratings 1 to 4. */
export type BankQuestion = {
  key?: string;
  skill: string;
  type: QuestionType;
  question: string;
  answer: string;
  solution?: string;
  key_points: string[];
  answer_levels: string[];
  red_flags: string[];
  follow_ups: string[];
  source: "ai" | "staff";
};

/** The questions of one level ("" on a one-level role), with the language of its coding question ("" lets the AI choose). */
export type QuestionBank = { level: string; questions: BankQuestion[]; revision: number; coding_language: string; job: BankJob };

export type QuestionBankView = { levels: string[]; banks: QuestionBank[]; can_write: boolean; role_approved: boolean; can_edit: boolean };

export const QUESTION_TYPES: Record<QuestionType, string> = { concept: "Concept", scenario: "Scenario", debugging: "Debugging", experience: "Past work", coding: "Coding" };
export const ANSWER_LEVELS = ["Weak", "Partial", "Good", "Excellent"];
export const MAX_QUESTIONS = 20;
export const MAX_WRITE = 8;

const base = (vacancyId: number) => `/staff/vacancies/${vacancyId}/interview-questions`;
const key = () => typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;

export const questionApi = {
  get: (vacancyId: number) => request<QuestionBankView>(base(vacancyId)),
  save: (vacancyId: number, body: { level: string; revision: number; questions: BankQuestion[]; coding_language?: string }) =>
    request<QuestionBankView>(base(vacancyId), "PUT", body),
  write: (vacancyId: number, level: string, count: number, coding: boolean, codingLanguage: string) =>
    request<QuestionBankView>(`${base(vacancyId)}/write`, "POST", { level, count, coding, coding_language: codingLanguage }, { "Idempotency-Key": key() }),
};
