import type { ReactNode } from "react";
import { ChevronRight, FileText, Quote } from "lucide-react";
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
      {evidenceId != null && <span className="inline-flex items-center gap-1 rounded-md bg-brand-50 px-1.5 py-0.5 font-medium text-brand-700 ring-1 ring-inset ring-brand-200/60"><Quote aria-hidden className="size-3" />Evidence #{evidenceId}</span>}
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
    {icon}{children}{count != null && <span className="rounded-full bg-slate-100 px-1.5 py-px text-[0.7rem] tabular-nums text-slate-500">{count}</span>}
  </h4>;
}
