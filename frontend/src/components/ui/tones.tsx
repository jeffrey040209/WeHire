import type { CSSProperties, ReactNode } from "react";

/**
 * One colour per AI recommendation category and human decision. Colours are mid-tone hues that read
 * on both themes; tints and text are derived with color-mix in globals.css (.tone-*), so dark mode follows.
 */
type Tone = { label: string; color: string; mix: string };

export const recommendationTones: Record<string, Tone> = {
  priority_review: { label: "Priority review", color: "#8b5cf6", mix: "10%" },
  standard_review: { label: "Standard review", color: "#0ea5e9", mix: "9%" },
  lower_match: { label: "Lower match", color: "#64748b", mix: "7%" },
  requirement_check: { label: "Requirement check", color: "#f59e0b", mix: "11%" },
  processing_issue: { label: "Processing issue", color: "#ef4444", mix: "13%" },
};

export const decisionTones: Record<string, Tone> = {
  not_reviewed: { label: "Not reviewed", color: "#94a3b8", mix: "6%" },
  shortlist: { label: "Shortlisted", color: "#10b981", mix: "10%" },
  hold: { label: "On hold", color: "#f59e0b", mix: "10%" },
  reject: { label: "Rejected", color: "#ef4444", mix: "10%" },
};

const neutral: Tone = { label: "", color: "#94a3b8", mix: "0%" };

/** CSS variables consumed by the .tone-* classes; unknown values (e.g. "all") get a neutral grey. */
export function toneStyle(tone: Tone | undefined): CSSProperties {
  const { color, mix } = tone ?? neutral;
  return { "--tone": color, "--tone-mix": mix } as CSSProperties;
}

export function humanise(value: string) {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function TonePill({ tone, fallback, icon, title }: { tone: Tone | undefined; fallback: string; icon?: ReactNode; title?: string }) {
  return <span title={title} style={toneStyle(tone)} className="tone-pill inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset">
    {icon ?? <span aria-hidden className="size-1.5 rounded-full bg-current" />}
    {tone?.label ?? fallback}
  </span>;
}
