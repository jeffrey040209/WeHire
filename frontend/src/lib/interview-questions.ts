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

/** How hard a level's coding question is; until staff choose, the level sets it (junior easy, senior medium, lead hard). */
export type CodingDifficulty = "easy" | "medium" | "hard";
export const CODING_DIFFICULTIES: Record<CodingDifficulty, { label: string; hint: string }> = {
  easy: { label: "Easy", hint: "About 10 minutes: one function, one basic technique" },
  medium: { label: "Medium", hint: "About 15–20 minutes: combines two ideas and handles edge cases" },
  hard: { label: "Hard", hint: "About 25–30 minutes: needs a deliberate algorithm; complexity is discussed" },
};

/** The questions of one level ("" on a one-level role), with the language of its coding question ("" lets the AI choose)
 * and its difficulty. */
export type QuestionBank = { level: string; questions: BankQuestion[]; revision: number; coding_language: string; coding_difficulty: CodingDifficulty; job: BankJob };

export type QuestionBankView = { levels: string[]; banks: QuestionBank[]; can_write: boolean; role_approved: boolean; can_edit: boolean };

export const QUESTION_TYPES: Record<QuestionType, string> = { concept: "Concept", scenario: "Scenario", debugging: "Debugging", experience: "Past work", coding: "Coding" };
export const ANSWER_LEVELS = ["Weak", "Partial", "Good", "Excellent"];
export const MAX_QUESTIONS = 40;
export const MAX_WRITE = 30;
/** Questions one AI call writes; a bigger write runs in batches of this size, about a minute each. */
export const BATCH = 8;

const base = (vacancyId: number) => `/staff/vacancies/${vacancyId}/interview-questions`;
const key = () => typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;

export const questionApi = {
  get: (vacancyId: number) => request<QuestionBankView>(base(vacancyId)),
  save: (vacancyId: number, body: { level: string; revision: number; questions: BankQuestion[]; coding_language?: string }) =>
    request<QuestionBankView>(base(vacancyId), "PUT", body),
  write: (vacancyId: number, level: string, count: number, coding: boolean, codingLanguage: string, codingDifficulty: CodingDifficulty) =>
    request<QuestionBankView>(`${base(vacancyId)}/write`, "POST", { level, count, coding, coding_language: codingLanguage, coding_difficulty: codingDifficulty }, { "Idempotency-Key": key() }),
};
