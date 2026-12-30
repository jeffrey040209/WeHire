import { Badge } from "@/components/ui/feedback";
import { cn } from "@/components/ui/styles";

/** Quiet reference to a record number: a small-caps "ID" label and the number, instead of "#12". */
export function RecordId({ value, className }: { value: number | string; className?: string }) {
  return <Badge dot={false} className={cn("items-baseline gap-1", className)}>
    <span className="text-[0.65rem] font-semibold uppercase tracking-[0.12em]">ID</span>
    <span className="font-semibold tabular-nums">{value}</span>
  </Badge>;
}
