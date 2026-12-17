import { DiscReport, type DiscReportValue } from "@/components/disc-report";
import { ThumbsDown, ThumbsUp } from "lucide-react";
import { Badge } from "@/components/ui/feedback";

export type DiscGroup = { group: number; statements: string[] };
export type DiscAnswer = { group: number; most_like: number; least_like: number };
export type SavedDisc = DiscReportValue & { id: number; questionnaire_id: string; submitted_at: string; groups: DiscGroup[]; answers: DiscAnswer[]; status: string; scoring_status: string; reused?: boolean };

export function DiscResponse({value,canRequest=false,staff=false,canRequestFit=false,onRefresh}:{value:SavedDisc;canRequest?:boolean;staff?:boolean;canRequestFit?:boolean;onRefresh?:()=>Promise<void>}) {
  return <section aria-label="Saved DISC questionnaire" className="space-y-4">
    <div className="flex flex-wrap items-center gap-2"><h3 className="font-semibold">WeHire DISC questionnaire</h3><Badge>Submitted · 28 of 28 groups</Badge>{value.reused&&<Badge tone="brand">Reused</Badge>}</div>
    <p className="text-xs text-slate-500">{value.reused?`Taken on ${value.submitted_at} for another application and reused here, as DISC results count for every role applied to within six months.`:`Submitted ${value.submitted_at} · Your answers are final.`} DISC responses are separate from job matching and hiring recommendations.</p>
    <DiscReport value={value} canRequest={canRequest} staff={staff} canRequestFit={canRequestFit} onRefresh={onRefresh}/>
    <details className="rounded-xl border border-slate-200/80 p-4"><summary className="cursor-pointer font-medium">View submitted answers</summary><ol className="mt-4 grid gap-3 sm:grid-cols-2">{value.groups.map(group=>{
      const answer=value.answers.find(item=>item.group===group.group);
      if(!answer)return null;
      return <li key={group.group} className="rounded-xl bg-slate-50/70 p-4"><p className="mb-2 text-xs font-semibold text-slate-500">Group {group.group}</p>
        <p className="flex gap-2 text-sm leading-6"><ThumbsUp aria-hidden className="mt-1 size-4 shrink-0 text-emerald-600"/><span><span className="font-medium">Most like me:</span> {group.statements[answer.most_like]}</span></p>
        <p className="mt-2 flex gap-2 text-sm leading-6"><ThumbsDown aria-hidden className="mt-1 size-4 shrink-0 text-red-600"/><span><span className="font-medium">Least like me:</span> {group.statements[answer.least_like]}</span></p>
      </li>;
    })}</ol></details>
  </section>;
}
