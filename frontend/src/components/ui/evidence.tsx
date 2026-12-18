"use client";
import { useId, useState, type ReactNode } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ChevronDown, ChevronRight, FileText, Quote } from "lucide-react";
import { cn } from "@/components/ui/styles";

/**
 * One cited quotation. The source label sits on its own line above the quote, and the
 * full source text stays behind a disclosure, so quotes never run into their references.
 */
export function Citation({ evidenceId, location, method, quote, sourceText, className }: {
  evidenceId?: number | null; location?: string | null; method?: string | null; quote: string; sourceText?: string | null; className?: string;
}) {
  return <figure className={cn("rounded-xl border border-slate-200/70 bg-white/70 p-3.5 dark:bg-white/[0.03]", className)}>
    <figcaption className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
      {evidenceId != null && <span className="inline-flex items-center gap-1 rounded-md bg-brand-50 px-1.5 py-0.5 font-medium text-brand-700 ring-1 ring-inset ring-brand-200/60"><Quote aria-hidden className="size-3" />Evidence {evidenceId}</span>}
      {location && <span className="inline-flex items-center gap-1 font-medium text-slate-500"><FileText aria-hidden className="size-3.5" />{location}</span>}
      {method && <span className="text-slate-400">{method}</span>}
    </figcaption>
    <blockquote className="mt-2.5 whitespace-pre-wrap break-words border-l-2 border-brand-300 pl-3 text-sm leading-6 text-slate-700">{quote}</blockquote>
    {sourceText && <SourceContext text={sourceText} />}
  </figure>;
}

export function SourceContext({ text, label = "View source context" }: { text: string; label?: string }) {
  return <details className="group mt-2.5">
    <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-md text-xs font-medium text-slate-500 transition-colors hover:text-brand-600 [&::-webkit-details-marker]:hidden">
      <ChevronRight aria-hidden className="size-3.5 transition-transform group-open:rotate-90" />{label}
    </summary>
    <pre className="mt-2 max-h-64 overflow-auto whitespace-pre-wrap break-words rounded-lg bg-slate-50 p-3 font-sans text-xs leading-6 text-slate-600">{text}</pre>
  </details>;
}

/** Small uppercase heading that separates the blocks of a review panel. */
export function SectionLabel({ icon, children, count, className }: { icon?: ReactNode; children: ReactNode; count?: number; className?: string }) {
  return <h4 className={cn("flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-500 [&_svg]:size-4 [&_svg]:text-brand-500", className)}>
    {icon}{children}{count != null && <span className="rounded-full bg-slate-100 px-1.5 py-px text-[0.76rem] tabular-nums text-slate-500">{count}</span>}
  </h4>;
}

/**
 * Collapsible list of cited quotes. Closed by default so long evidence never buries the
 * reasoning around it; the header keeps the count and a one-line preview of the first quote.
 * `compact` drops the section heading style for citations nested inside a card.
 */
export function CitedEvidence({ count, preview, children, label = "Cited evidence", compact = false, className }: {
  count: number; preview?: string; children: ReactNode; label?: string; compact?: boolean; className?: string;
}) {
  const [open, setOpen] = useState(false);
  const reduce = useReducedMotion();
  const id = useId();
  return <div className={className}>
    <button type="button" aria-expanded={open} aria-controls={id} onClick={() => setOpen(o => !o)}
      className={cn("group flex w-full min-w-0 items-center gap-2 rounded-lg text-left outline-none transition-colors focus-visible:ring-2 focus-visible:ring-brand-400",
        compact ? "py-1 text-xs font-medium text-slate-500 hover:text-brand-600" : "py-0.5 text-xs font-semibold uppercase tracking-wide text-slate-500 hover:text-slate-700")}>
      <Quote aria-hidden className={cn("shrink-0 text-brand-500", compact ? "size-3.5" : "size-4")} />
      <span className="shrink-0">{compact ? `${count} cited ${count === 1 ? "quote" : "quotes"}` : label}</span>
      {!compact && <span className="shrink-0 rounded-full bg-slate-100 px-1.5 py-px text-[0.76rem] tabular-nums text-slate-500">{count}</span>}
      <span className={cn("min-w-0 flex-1 truncate text-xs font-normal normal-case tracking-normal text-slate-400 transition-opacity", open && "opacity-0")}>{preview ? `“${preview}”` : ""}</span>
      <span className="ml-auto inline-flex shrink-0 items-center gap-1 text-xs font-medium normal-case tracking-normal text-slate-400 group-hover:text-brand-600">
        {open ? "Hide" : "Show"}<ChevronDown aria-hidden className={cn("size-4 transition-transform duration-300", open && "rotate-180")} />
      </span>
    </button>
    <AnimatePresence initial={false}>
      {open && <motion.div id={id} key="body" className="overflow-hidden"
        initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
        transition={{ duration: reduce ? 0 : 0.3, ease: [0.22, 1, 0.36, 1] }}>
        <div className="space-y-2.5 pt-3">{children}</div>
      </motion.div>}
    </AnimatePresence>
  </div>;
}
