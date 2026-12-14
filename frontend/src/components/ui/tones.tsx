import type { ReactNode } from "react";

/**
 * Labels and chart colours for AI recommendation categories and human decisions. The colours feed
 * dashboard charts only; labels in tables use one neutral chip.
 */
type Tone = { label: string; color: string };

export const recommendationTones: Record<string, Tone> = {
  priority_review: { label: "Priority review", color: "#16a34a" },
  standard_review: { label: "Standard review", color: "#0ea5e9" },
  lower_match: { label: "Lower match", color: "#64748b" },
  requirement_check: { label: "Requirement check", color: "#f59e0b" },
  processing_issue: { label: "Processing issue", color: "#ef4444" },
};

export const decisionTones: Record<string, Tone> = {
  not_reviewed: { label: "Not reviewed", color: "#94a3b8" },
  shortlist: { label: "Shortlisted", color: "#10b981" },
  hold: { label: "On hold", color: "#f59e0b" },
  reject: { label: "Rejected", color: "#ef4444" },
};

export function humanise(value: string) {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** AI category and human decision labels share one neutral chip; colours stay for dashboard charts. */
export function TonePill({ tone, fallback, icon, title }: { tone: Tone | undefined; fallback: string; icon?: ReactNode; title?: string }) {
  return <span title={title} className="inline-flex h-7 items-center gap-1.5 whitespace-nowrap rounded-full bg-surface-solid pl-2.5 pr-3 text-xs font-semibold tracking-[0.01em] text-slate-700 shadow-[inset_0_0_0_1px_var(--color-slate-200),0_1px_2px_rgb(40_24_80/0.06)]">
    {icon ?? <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-slate-400" />}
    {tone?.label ?? fallback}
  </span>;
}
