import type { CSSProperties, ReactNode } from "react";

/**
 * One colour per AI recommendation category and human decision. Colours are mid-tone hues that read
 * on both themes; tints and text are derived with color-mix in globals.css (.tone-*), so dark mode follows.
 */
type Tone = { label: string; color: string; mix: string; shine?: boolean };

export const recommendationTones: Record<string, Tone> = {
  // Priority is the one category staff must not miss: a distinct green with a moving sheen (.tone-shine).
  priority_review: { label: "Priority review", color: "#16a34a", mix: "28%", shine: true },
  standard_review: { label: "Standard review", color: "#0ea5e9", mix: "26%" },
  lower_match: { label: "Lower match", color: "#64748b", mix: "22%" },
  requirement_check: { label: "Requirement check", color: "#f59e0b", mix: "27%" },
  processing_issue: { label: "Processing issue", color: "#ef4444", mix: "27%" },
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
  return <span title={title} style={toneStyle(tone)} className={`tone-pill${tone?.shine ? " tone-shine" : ""} inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-0.5 text-xs font-medium ring-1 ring-inset`}>
    {icon ?? <span aria-hidden className="size-1.5 rounded-full bg-current" />}
    {tone?.label ?? fallback}
  </span>;
}
