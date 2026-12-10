import type { ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { cardClass, cn } from "@/components/ui/styles";

/** Shared header for vacancy detail tabs: eyebrow, title in the page's sans face, muted body and an optional aside. */
export function PanelHeader({ eyebrow, title, body, aside }: { eyebrow: string; title: string; body: ReactNode; aside?: ReactNode }) {
  return <header className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200/70 pb-5">
    <div className="min-w-0 max-w-2xl">
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600">{eyebrow}</p>
      <h2 className="mt-2 text-2xl font-semibold tracking-tight">{title}</h2>
      <div className="mt-2 text-sm leading-6 text-slate-500">{body}</div>
    </div>
    {aside}
  </header>;
}

/** Card-level empty state used when a tab has nothing to show yet. */
export function EmptyPanel({ icon: Icon, title, body, className }: { icon: LucideIcon; title: string; body: ReactNode; className?: string }) {
  return <div className={cn(cardClass, "px-6 py-14 text-center", className)}>
    <span aria-hidden className="mx-auto grid size-12 place-items-center rounded-2xl bg-slate-100 text-slate-500 dark:bg-white/5"><Icon className="size-5" /></span>
    <p className="mt-4 font-semibold">{title}</p>
    <div className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-slate-500">{body}</div>
  </div>;
}
