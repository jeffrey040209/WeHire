import type { ReactNode } from "react";
import { Badge } from "@/components/ui/feedback";

/**
 * Labels, chart colours and table badge tones for AI recommendation categories and human decisions.
 * Badge tones match the review queue so the same label reads the same everywhere.
 */
type BadgeTone = "neutral" | "brand" | "success" | "warning" | "danger" | "info";
type Tone = { label: string; color: string; badge: BadgeTone };

export const recommendationTones: Record<string, Tone> = {
  priority_review: { label: "Priority review", color: "#16a34a", badge: "brand" },
  standard_review: { label: "Standard review", color: "#0ea5e9", badge: "info" },
  lower_match: { label: "Lower match", color: "#64748b", badge: "neutral" },
  requirement_check: { label: "Requirement check", color: "#f59e0b", badge: "warning" },
  screening_in_progress: { label: "Screening in progress", color: "#8b5cf6", badge: "brand" },
  processing_issue: { label: "Processing issue", color: "#ef4444", badge: "danger" },
};

export const decisionTones: Record<string, Tone> = {
  not_reviewed: { label: "Not reviewed", color: "#94a3b8", badge: "neutral" },
  shortlist: { label: "Shortlisted", color: "#10b981", badge: "success" },
  hold: { label: "On hold", color: "#f59e0b", badge: "warning" },
  reject: { label: "Rejected", color: "#ef4444", badge: "danger" },
};

export function humanise(value: string) {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Coloured label in the review-queue style; `dot` marks human decisions. */
export function TonePill({ tone, fallback, icon, title, dot = false }: { tone: Tone | undefined; fallback: string; icon?: ReactNode; title?: string; dot?: boolean }) {
  return <span title={title} className="inline-flex"><Badge tone={tone?.badge ?? "neutral"} dot={dot && !icon}>{icon}{tone?.label ?? fallback}</Badge></span>;
}
