"use client";
// Shared presentation contracts; replies now come from the authenticated backend.
export type Reference = { id: string; label: string; url: string };
export type Attachment = {
  type: "attachment"; id: string; application_id: number; vacancy_id: number;
  record_id: number; submission_id: number | null; kind: "resume" | "disc" | "iq";
  version: number; label: string; filename: string; media_type: string; size_bytes: number; url: string;
};
/** A built-in DISC/IQ result drawn as a chart under the answer; scores load from the staff endpoint. */
export type ResultChart = { type: "result"; id: string; application_id: number; vacancy_id: number; kind: "disc" | "iq"; label: string };
export type ActionTool = "record_decision" | "reassess_matching" | "draft_interview_questions"
  | "revise_vacancy_draft" | "start_salary_research" | "find_potential_candidates";
/** A prepared action. Nothing runs until the staff member confirms the card. */
export type AssistantAction = {
  id: number; tool: ActionTool; title: string; subject: string;
  details: { label: string; value: string }[]; note: string;
  /** Null for a market salary card: it is not linked to a vacancy, so there is nothing to open. */
  url: string | null;
  defaults: Record<string, string | number | null>;
  options: { revisable?: boolean };
  status: "proposed" | "confirmed" | "dismissed" | "expired";
  result: (Record<string, unknown> & { edits?: Record<string, unknown> }) | null;
  created_at: string;
  /** Live state of the job a confirmed card started; absent for cards that start no job. */
  progress?: ActionProgress | null;
};
export type SalaryOutcome = {
  status: "proposal" | "insufficient_evidence" | null; minimum: number | null; maximum: number | null;
  currency: string | null; period: "month" | "year" | null; sources: number; summary: string | null; as_of: string | null;
  /** Set when the AI range was rejected (e.g. it cited a source it excluded); evidence is still saved. */
  issue?: string | null; required?: number | null;
  /** Market research for a role title, not a vacancy: shown for reference only. */
  market?: boolean;
  /** The public sources the range was computed from, each with the band it gave. */
  evidence?: { title: string; url: string; site: string; minimum: string | null; maximum: string | null }[];
};
export type ActionProgress = {
  status: "queued" | "running" | "succeeded" | "failed" | "cancelled" | string;
  failure_reason: string | null;
  salary?: SalaryOutcome;
  questions?: { question: string; topic: string }[];
  vacancy?: { title: string; about: string; responsibilities: string[]; requirements: string[]; responsibility_count: number; requirement_count: number };
  recommendation?: { category: string | null; rationale: string; strengths: number; gaps: number };
  matching?: { status: string | null; final_total: string | null; earned_points: string | null; assessed_weight: string | null; criteria: number };
  candidates?: { evaluated: number; total: number; counts: Record<string, number>; top: { application_id: number; category: string | null; score: string | null }[] };
};
export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  status: "done" | "streaming" | "stopped";
  references?: Reference[];
  attachments?: Attachment[];
  results?: ResultChart[];
  actions?: AssistantAction[];
  /** A user message whose answer staff stopped. */
  stopped?: boolean;
  /** Client only: an answer that just arrived from a finished job (ms timestamp), revealed word by word. */
  arrivedAt?: number;
  /** When the message was saved, "YYYY-MM-DD HH:MM:SS" in the workspace's local time. */
  at?: string;
};
export type ChatPhase = "idle" | "typing" | "streaming";
export const MAX_PROMPT = 2000;
export const SUGGESTIONS = [
  {
    id: "summary",
    title: "Summarise an application",
    hint: "Resume and screening evidence",
    prompt: "Help me select an application to summarise.",
  },
  {
    id: "screening",
    title: "Explain a screening result",
    hint: "Evidence behind the category",
    prompt: "Help me select a screening result to explain.",
  },
  {
    id: "pending",
    title: "What's pending my review?",
    hint: "Review and decide in chat",
    prompt: "What's pending my review?",
  },
  {
    id: "workload",
    title: "Recruitment workload",
    hint: "Real records, scoped to you",
    prompt: "Show my recruitment workload for the last 30 days.",
  },
] as const;
