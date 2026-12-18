import { cn } from "@/components/ui/styles";

/** Quiet reference to a record number: a small-caps "ID" label and the number, instead of "#12". */
export function RecordId({ value, className }: { value: number | string; className?: string }) {
  return <span className={cn("inline-flex items-baseline gap-1 whitespace-nowrap rounded-md bg-white/70 px-1.5 py-px text-xs text-slate-800 ring-1 ring-inset ring-slate-300/70 dark:bg-white/5", className)}>
    <span className="text-[0.65rem] font-semibold uppercase tracking-[0.12em] text-slate-500">ID</span>
    <span className="font-semibold tabular-nums">{value}</span>
  </span>;
}
