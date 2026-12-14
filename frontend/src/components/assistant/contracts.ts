"use client";
// Shared presentation contracts; replies now come from the authenticated backend.
export type Reference = { id: string; label: string; url: string };
export type Attachment = {
  type: "attachment"; id: string; application_id: number; vacancy_id: number;
  record_id: number; submission_id: number | null; kind: "resume" | "disc" | "iq";
  version: number; label: string; filename: string; media_type: string; size_bytes: number; url: string;
};
export type ActionTool = "record_decision" | "reassess_matching" | "draft_interview_questions"
  | "revise_vacancy_draft" | "start_salary_research" | "find_potential_candidates";
/** A prepared action. Nothing runs until the staff member confirms the card. */
export type AssistantAction = {
  id: number; tool: ActionTool; title: string; subject: string;
  details: { label: string; value: string }[]; note: string; url: string;
  defaults: Record<string, string | number | null>;
  options: { revisable?: boolean };
  status: "proposed" | "confirmed" | "dismissed" | "expired";
  result: (Record<string, unknown> & { edits?: Record<string, unknown> }) | null;
  created_at: string;
};
export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  status: "done" | "streaming" | "stopped";
  references?: Reference[];
  attachments?: Attachment[];
  actions?: AssistantAction[];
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
