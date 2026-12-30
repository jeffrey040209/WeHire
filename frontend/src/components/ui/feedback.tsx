import { AlertCircle, CheckCircle2, Info, LoaderCircle, TriangleAlert } from "lucide-react";
import type { ComponentPropsWithoutRef, ReactNode } from "react";
import { cn } from "@/components/ui/styles";

export function Spinner({ className }: { className?: string }) {
  return <LoaderCircle aria-hidden data-spinner="" className={cn("size-4 motion-safe:animate-spin", className)} />;
}

export type BadgeTone = "neutral" | "brand" | "success" | "warning" | "danger" | "info";

const badgeTones: Record<BadgeTone, string> = {
  neutral: "bg-badge-neutral text-badge-neutral-ink",
  brand: "bg-badge-brand text-badge-brand-ink",
  success: "bg-badge-success text-badge-success-ink",
  warning: "bg-badge-warning text-badge-warning-ink",
  danger: "bg-badge-danger text-badge-danger-ink",
  info: "bg-badge-info text-badge-info-ink",
};

export const badgeDotClass = "before:size-[5px] before:shrink-0 before:rounded-full before:bg-current";

export function badgeClass(tone: BadgeTone, className?: string) {
  return cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium leading-4", badgeTones[tone], className);
}

export function Badge({ tone = "neutral", dot = true, children, className, ...props }: ComponentPropsWithoutRef<"span"> & { tone?: BadgeTone; dot?: boolean }) {
  return <span {...props} data-badge="" className={badgeClass(tone, cn(dot && badgeDotClass, className))}>{children}</span>;
}

const alertTones = {
  danger: { box: "border-red-200 bg-red-50 text-red-800", icon: AlertCircle },
  success: { box: "border-emerald-200 bg-emerald-50 text-emerald-800", icon: CheckCircle2 },
  warning: { box: "border-amber-200 bg-amber-50 text-amber-900", icon: TriangleAlert },
  info: { box: "border-slate-200 bg-slate-50 text-slate-700", icon: Info },
};

/** Inline message. Errors use role="alert"; everything else is a polite status. */
export function Alert({ tone = "danger", title, children, action, className }: { tone?: keyof typeof alertTones; title?: string; children: ReactNode; action?: ReactNode; className?: string }) {
  const { box, icon: Icon } = alertTones[tone];
  return <div role={tone === "danger" ? "alert" : "status"} className={cn("flex items-start gap-3 rounded-2xl border px-4 py-3 text-sm leading-6 backdrop-blur-md", box, className)}>
    <Icon aria-hidden className="mt-0.5 size-[18px] shrink-0" />
    <div className="min-w-0 flex-1">{title && <p className="font-semibold">{title}</p>}<div>{children}</div></div>
    {action}
  </div>;
}

export function Skeleton({ className }: { className?: string }) {
  return <span aria-hidden className={cn("skeleton block", className)} />;
}
