import type { CSSProperties, ReactNode } from "react";

/**
 * One colour per AI recommendation category. Decision colours feed dashboard charts only; decision
 * labels in tables share one neutral style. Tints are derived with color-mix, so dark mode follows.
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

const neutral: Tone = { label: "", color: "#94a3b8" };

/** The --tone variable consumed by toned selects and chips; unknown values (e.g. "all") get a neutral grey. */
export function toneStyle(tone: Tone | undefined): CSSProperties {
  return { "--tone": (tone ?? neutral).color } as CSSProperties;
}

export function humanise(value: string) {
  const text = value.replaceAll("_", " ");
  return text.charAt(0).toUpperCase() + text.slice(1);
}

const mixed = (pct: number, base = "transparent") => `color-mix(in oklab, var(--tone) ${pct}%, ${base})`;

/** AI category: a tinted chip with a status dot. */
const filledChip: CSSProperties = {
  backgroundColor: mixed(15, "var(--color-surface-solid)"),
  color: mixed(78, "var(--color-slate-900)"),
  boxShadow: `inset 0 0 0 1px ${mixed(32)}, inset 0 1px 0 rgb(255 255 255 / 0.45), 0 1px 2px ${mixed(18)}, 0 6px 14px -8px ${mixed(55)}`,
};
/** Neutral chip (human decisions): one consistent style whatever the value. */
const plainChip: CSSProperties = {
  backgroundColor: "var(--color-surface-solid)",
  color: "var(--color-slate-700)",
  boxShadow: "inset 0 0 0 1px var(--color-slate-200), 0 1px 2px rgb(40 24 80 / 0.06)",
};

export function TonePill({ tone, fallback, icon, title, plain = false }: { tone: Tone | undefined; fallback: string; icon?: ReactNode; title?: string; plain?: boolean }) {
  return <span title={title} style={plain ? plainChip : { ...toneStyle(tone), ...filledChip }} className="inline-flex h-7 items-center gap-1.5 whitespace-nowrap rounded-full pl-2.5 pr-3 text-xs font-semibold tracking-[0.01em]">
    {icon ?? (plain
      ? <span aria-hidden className="size-1.5 shrink-0 rounded-full bg-slate-400" />
      : <span aria-hidden className="size-[7px] shrink-0 rounded-full bg-(--tone)" style={{ boxShadow: `0 0 0 3px ${mixed(22)}` }} />)}
    {tone?.label ?? fallback}
  </span>;
}
