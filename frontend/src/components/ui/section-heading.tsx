import type { ReactNode } from "react";
import { cn } from "@/components/ui/styles";

const tones = {
  neutral: "text-slate-500 dark:text-slate-400",
  success: "text-emerald-700",
  warning: "text-amber-700",
  danger: "text-red-700",
} as const;
export type HeadingTone = keyof typeof tones;

/** A review section title: plain text on the left, the section's state on the right, a thin line under. */
export function SectionHeading({ title, status, tone = "neutral", className }: { title: ReactNode; status?: ReactNode; tone?: HeadingTone; className?: string }) {
  return <div className={cn("flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-slate-200/80 pb-2.5 dark:border-white/10", className)}>
    <h3 className="text-lg font-semibold tracking-tight text-slate-950 sm:text-xl dark:text-white">{title}</h3>
    {status && <p className={cn("text-sm", tones[tone])}>{status}</p>}
  </div>;
}
