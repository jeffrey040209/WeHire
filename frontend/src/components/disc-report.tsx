"use client";

import { useRef, useState } from "react";
import { BriefcaseBusiness } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { buttonClass } from "@/components/ui/styles";

export type Factor="D"|"I"|"S"|"C";
export type DiscScores={method_id:string;custom_method:true;validated:false;balanced:boolean;rank_groups:Factor[][];interpretation:string;factors:{factor:Factor;name:string;most:number;least:number;opportunities:number;net:number;percentage:string}[]};
export type DiscCommentary={overview:string;work_preferences:string[];career_exploration:{theme:string;factors:Factor[];activities:string[];example_roles:string[];illustrative_only:true}[];reflection_questions:string[];self_reflection_only:true};
export type DiscReportValue={application_id:number;scores:DiscScores;commentary:DiscCommentary|null;commentary_available:boolean;report_job:{id:number;status:string;failure_reason:string|null}|null};
const COLORS:Record<Factor,string>={D:"#ef4444",I:"#f59e0b",S:"#10b981",C:"#0ea5e9"};

function Pie({scores}:{scores:DiscScores}){
 return <svg viewBox="0 0 240 240" role="img" aria-label={`DISC preference distribution: ${scores.factors.map(item=>`${item.name} ${item.percentage} percent`).join(", ")}`} className="mx-auto w-full max-w-72 drop-shadow-[0_12px_18px_rgba(28,23,29,0.08)]">
  {scores.factors.map((item,index)=>{const start=-Math.PI/2+scores.factors.slice(0,index).reduce((total,factor)=>total+Number(factor.percentage),0)/100*Math.PI*2;const share=Number(item.percentage),angle=share/100*Math.PI*2,end=start+angle,x1=120+104*Math.cos(start),y1=120+104*Math.sin(start),x2=120+104*Math.cos(end),y2=120+104*Math.sin(end);const path=`M120 120 L${x1} ${y1} A104 104 0 ${angle>Math.PI?1:0} 1 ${x2} ${y2} Z`;
   return share<=0?null:share>=100?<circle key={item.factor} cx="120" cy="120" r="104" fill={COLORS[item.factor]}><title>{item.name}: {item.percentage}%</title></circle>:<path key={item.factor} d={path} fill={COLORS[item.factor]} stroke="white" strokeWidth="2" className="origin-center transition-opacity hover:opacity-85 motion-reduce:transition-none"><title>{item.name}: {item.percentage}%</title></path>;
  })}
 </svg>;
}

export function DiscReport({value,canRequest=false,onRefresh}:{value:DiscReportValue;canRequest?:boolean;onRefresh?:()=>Promise<void>}){
 const [busy,setBusy]=useState(false),[error,setError]=useState("");const key=useRef<string|null>(null);
 const {scores,commentary,report_job:job}=value;
 const pending=!!job&&["queued","running"].includes(job.status);
 async function generate(){if(busy||pending)return;setBusy(true);setError("");key.current??=crypto.randomUUID();try{await request(`/applications/${value.application_id}/disc-questionnaire/report-jobs`,"POST",{}, {"Idempotency-Key":key.current});key.current=null;await onRefresh?.();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <div className="space-y-6">
  <div className="grid items-center gap-6 rounded-2xl border border-slate-200/80 bg-white/60 p-4 sm:p-6 lg:grid-cols-[minmax(180px,0.8fr)_1fr]">
   <Pie scores={scores}/>
   <div><div className="flex flex-wrap items-center gap-2"><h3 className="text-xl font-semibold tracking-tight">Your DISC preference profile</h3><Badge>Custom WeHire method</Badge></div><p className="mt-2 text-sm leading-6 text-slate-500">Relative shares from your questionnaire choices. These are not population percentiles or measures of ability.</p>
    <dl className="mt-5 grid gap-3 sm:grid-cols-2">{scores.factors.map(item=><div key={item.factor} className="rounded-xl border border-slate-200/70 bg-white/60 p-3"><dt className="flex items-center gap-2 text-sm text-slate-600"><span aria-hidden className="size-2.5 rounded-full" style={{backgroundColor:COLORS[item.factor]}}/>{item.name}</dt><dd className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{item.percentage}<span className="ml-0.5 text-base text-slate-400">%</span></dd></div>)}</dl>
    <p className="mt-4 text-sm leading-6 text-slate-600">{scores.balanced?"Your responses show a balanced pattern across all four factors.":`Relative factor order: ${scores.rank_groups.map(group=>group.join(" = ")).join(" > ")}. Equal factors remain tied.`}</p>
   </div>
  </div>
  <details className="rounded-xl border border-slate-200/80 p-4"><summary className="cursor-pointer text-sm font-medium">How your scores are calculated</summary><div className="mt-3 space-y-3 text-sm leading-6 text-slate-600"><p>Each statement has a fixed, assumption-based D/I/S/C mapping. A most-like selection adds one; a least-like selection subtracts one. We adjust for the number of statements mapped to each factor.</p><p className="rounded-lg bg-slate-50 p-3 font-mono text-xs">Weight = (1 + (most − least) / mapped statements) / 2<br/>Share = weight / total of four weights × 100</p><p>Percentages use deterministic rounding to total exactly 100.00%. This is an unvalidated custom method, not the original 123test scoring key.</p><div className="overflow-x-auto"><table className="w-full text-left text-xs"><caption className="sr-only">Auditable DISC selection counts</caption><thead><tr>{["Factor","Most","Least","Mapped statements"].map(label=><th key={label} className="px-2 py-2 font-medium">{label}</th>)}</tr></thead><tbody>{scores.factors.map(item=><tr key={item.factor}><th scope="row" className="px-2 py-1.5 font-medium">{item.factor}</th><td className="px-2">{item.most}</td><td className="px-2">{item.least}</td><td className="px-2">{item.opportunities}</td></tr>)}</tbody></table></div></div></details>
  {commentary?<>
   <section className="rounded-2xl border border-brand-100 bg-brand-50/40 p-5"><h3 className="text-lg font-semibold">Your DISC personality type</h3><p className="mt-3 whitespace-pre-wrap text-sm leading-7 text-slate-700"><EmphasizedText text={commentary.overview} highlights={scores.factors.map(item=>item.name)}/></p></section>
   <section><h3 className="flex items-center gap-2 text-lg font-semibold"><BriefcaseBusiness aria-hidden className="size-5 text-brand-600"/>DISC work activities and typical jobs</h3><p className="mt-2 text-sm leading-6 text-slate-500">Role examples to explore based on different aspects of your leading DISC factors.</p><div className="mt-5 space-y-5">{commentary.career_exploration.map((group,index)=><article key={index} className="rounded-2xl border border-slate-200/80 bg-white/60 p-5 sm:p-6"><h4 className="text-lg font-semibold leading-7"><EmphasizedText text={group.theme}/></h4><ul className="mt-4 list-disc space-y-2 pl-5 text-sm leading-6 text-slate-700">{group.example_roles.map((role,n)=><li key={n}><EmphasizedText text={role}/></li>)}</ul></article>)}</div></section>
  </>:<section className="rounded-xl border border-slate-200/70 p-4"><h4 className="font-medium">Your DISC personality type</h4>{pending?<p role="status" className="mt-3 flex items-center gap-2 text-sm text-slate-500"><Spinner/>Preparing your commentary. Your calculated scores are already available.</p>:<><p className="mt-2 text-sm leading-6 text-slate-500">{value.commentary_available?"Generate your DISC personality type interpretation with activities and role examples using your saved scores.":"AI commentary is currently unavailable. Your custom scores and answers remain available."}</p>{canRequest&&value.commentary_available&&<button type="button" disabled={busy} onClick={()=>void generate()} className={buttonClass({variant:"secondary",className:"mt-3"})}>{busy?<Spinner/>:null}{job?.status==="failed"?"Retry AI commentary":"Generate AI commentary"}</button>}</>}{job?.failure_reason&&<Alert className="mt-3" tone="warning">{job.failure_reason} Your scores have not changed.</Alert>}</section>}
  {error&&<Alert>{error}</Alert>}
 </div>;
}
