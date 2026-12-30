import { Badge, type BadgeTone } from "@/components/ui/feedback";
import { cn } from "@/components/ui/styles";

/**
 * Labels, chart colours and table badge tones for AI recommendation categories and human decisions.
 * Badge tones match the review queue so the same label reads the same everywhere.
 */
type Tone = { label: string; color: string; badge: BadgeTone };

export const recommendationTones: Record<string, Tone> = {
  priority_review: { label: "Priority review", color: "#16a34a", badge: "brand" },
  standard_review: { label: "Standard review", color: "#0ea5e9", badge: "info" },
  lower_match: { label: "Lower match", color: "#64748b", badge: "neutral" },
  requirement_check: { label: "Requirement check", color: "#f59e0b", badge: "warning" },
  screening_in_progress: { label: "Screening in progress", color: "#8b5cf6", badge: "brand" },
  processing_issue: { label: "Processing issue", color: "#ef4444", badge: "danger" },
};

/** Text colour per AI recommendation, matching each category's badge tone; work still running blinks softly. */
export const recommendationText: Record<string, string> = {
  priority_review: "text-brand-600 dark:text-[#c4b5fd]",
  standard_review: "text-sky-700 dark:text-sky-300",
  lower_match: "text-slate-500",
  requirement_check: "text-orange-600 dark:text-orange-300",
  screening_in_progress: "soft-blink text-yellow-600 dark:text-yellow-300",
  processing_issue: "text-red-600 dark:text-red-300",
};

export const decisionTones: Record<string, Tone> = {
  not_reviewed: { label: "Not reviewed", color: "#94a3b8", badge: "neutral" },
  shortlist: { label: "Shortlisted", color: "#10b981", badge: "success" },
  hold: { label: "On hold", color: "#f59e0b", badge: "warning" },
  reject: { label: "Rejected", color: "#ef4444", badge: "danger" },
};

/** Score pill used in the admin Applications table and External screening: 80+ green, under 40 red.
 *  Pass complete=false for partial scores, which stay neutral while they are still counting up. */
// Score pills keep their own colours and weight, apart from the shared label tokens.
const SCORE_TONES = {
  neutral: "bg-[#e2dde9] text-[#211a26] dark:bg-[#3a393f] dark:text-[#f8f3fa]",
  success: "bg-[#d6f3e7] text-[#0c3024] dark:bg-[#154536] dark:text-[#e5fff3]",
  danger: "bg-[#ffe1e7] text-[#4e1324] dark:bg-[#54252c] dark:text-[#ffeef2]",
};
export function scorePillClass(value: number, complete = true) {
  const tone = !complete ? "neutral" : value >= 80 ? "success" : value < 40 ? "danger" : "neutral";
  return cn("inline-flex min-w-12 items-center justify-center gap-1.5 whitespace-nowrap rounded-full px-2 py-1 text-[0.95rem] font-bold leading-4 tabular-nums", SCORE_TONES[tone]);
}
export const scoreText = (value: number) => value.toLocaleString("en-GB", { maximumFractionDigits: 2 });

export function humanise(value: string) {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** Coloured label for recommendations and decisions. */
export function TonePill({ tone, fallback, title, dot = true }: { tone: Tone | undefined; fallback: string; title?: string; dot?: boolean }) {
  return <Badge tone={tone?.badge ?? "neutral"} title={title} dot={dot}>{tone?.label ?? fallback}</Badge>;
}
