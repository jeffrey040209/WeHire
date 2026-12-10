import type { CSSProperties, ReactNode } from "react";
import { Check, CircleDashed, Pause, X } from "lucide-react";

/**
 * One colour per AI recommendation category and human decision. Colours are mid-tone hues that read
 * on both themes; tints and text are derived with color-mix in globals.css (.tone-*), so dark mode follows.
 */
type Glyph = "check" | "pause" | "x" | "pending";
type Tone = { label: string; color: string; mix: string; shine?: boolean; glyph?: Glyph };

export const recommendationTones: Record<string, Tone> = {
  // Priority is the one category staff must not miss: a distinct green with a moving sheen (.tone-shine).
  priority_review: { label: "Priority review", color: "#16a34a", mix: "28%", shine: true },
  standard_review: { label: "Standard review", color: "#0ea5e9", mix: "26%" },
  lower_match: { label: "Lower match", color: "#64748b", mix: "22%" },
  requirement_check: { label: "Requirement check", color: "#f59e0b", mix: "27%" },
  processing_issue: { label: "Processing issue", color: "#ef4444", mix: "27%" },
};

export const decisionTones: Record<string, Tone> = {
  not_reviewed: { label: "Not reviewed", color: "#94a3b8", mix: "6%", glyph: "pending" },
  shortlist: { label: "Shortlisted", color: "#10b981", mix: "10%", glyph: "check" },
  hold: { label: "On hold", color: "#f59e0b", mix: "10%", glyph: "pause" },
  reject: { label: "Rejected", color: "#ef4444", mix: "10%", glyph: "x" },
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

const mixed = (pct: number, base = "transparent") => `color-mix(in oklab, var(--tone) ${pct}%, ${base})`;

/** AI category: a filled jewel chip with a glowing status dot. */
const filledChip: CSSProperties = {
  backgroundColor: mixed(15, "var(--color-surface-solid)"),
  color: mixed(78, "var(--color-slate-900)"),
  boxShadow: `inset 0 0 0 1px ${mixed(32)}, inset 0 1px 0 rgb(255 255 255 / 0.45), 0 1px 2px ${mixed(18)}, 0 6px 14px -8px ${mixed(55)}`,
};
/** Human decision: a crisp surface chip with a small solid icon disc, so it reads apart from the AI chip. */
const outlineChip: CSSProperties = {
  backgroundColor: "var(--color-surface-solid)",
  color: mixed(80, "var(--color-slate-900)"),
  boxShadow: `inset 0 0 0 1px ${mixed(34)}, 0 1px 2px rgb(40 24 80 / 0.06), 0 6px 14px -10px ${mixed(50)}`,
};
const glyphs: Record<Exclude<Glyph, "pending">, typeof Check> = { check: Check, pause: Pause, x: X };

function Mark({ glyph }: { glyph?: Glyph }) {
  if (!glyph) return <span aria-hidden className="size-[7px] shrink-0 rounded-full bg-(--tone)" style={{ boxShadow: `0 0 0 3px ${mixed(22)}, 0 0 8px ${mixed(70)}` }} />;
  if (glyph === "pending") return <CircleDashed aria-hidden className="size-3.5 shrink-0" strokeWidth={2.4} />;
  const Icon = glyphs[glyph];
  return <span aria-hidden className="grid size-4 shrink-0 place-items-center rounded-full text-white" style={{ background: `linear-gradient(160deg, ${mixed(80, "white")}, var(--tone))`, boxShadow: `0 1px 3px ${mixed(45)}` }}><Icon className="size-2.5" strokeWidth={3.2} /></span>;
}

export function TonePill({ tone, fallback, icon, title }: { tone: Tone | undefined; fallback: string; icon?: ReactNode; title?: string }) {
  return <span title={title} style={{ ...toneStyle(tone), ...(tone?.glyph ? outlineChip : filledChip) }} className={`tone-pill${tone?.shine ? " tone-shine" : ""} inline-flex h-7 items-center gap-1.5 whitespace-nowrap rounded-full ${tone?.glyph ? "pl-1.5" : "pl-2.5"} pr-3 text-xs font-semibold tracking-[0.01em]`}>
    {icon ?? <Mark glyph={tone?.glyph} />}
    {tone?.label ?? fallback}
  </span>;
}
