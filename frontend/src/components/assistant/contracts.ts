"use client";
// Shared presentation contracts; replies now come from the authenticated backend.
export type Reference = { id: string; label: string; url: string };
export type ChatMessage = {
  id: string;
  role: "user" | "assistant";
  text: string;
  status: "done" | "streaming" | "stopped";
  references?: Reference[];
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
    hint: "Current staff workload",
    prompt: "What's pending my review?",
  },
  {
    id: "workload",
    title: "Recruitment workload",
    hint: "Real records, scoped to you",
    prompt: "Show my recruitment workload for the last 30 days.",
  },
] as const;
