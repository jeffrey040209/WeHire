"use client";

import { useRef, useState } from "react";
import { adminRequest as request } from "@/lib/admin-api";
import { Alert, Spinner } from "@/components/ui/feedback";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { buttonClass } from "@/components/ui/styles";
import { DiscRoleFit, type RoleFitValue } from "@/components/disc-role-fit";

export type Factor="D"|"I"|"S"|"C";
type LevelPoint={factor:Factor;name:string;raw:number;position:string;level:number};
type Graphs={most:LevelPoint[];least:LevelPoint[];difference:LevelPoint[]};
export type DiscScores={method_id:string;custom_method:true;validated:false;balanced:boolean;rank_groups:Factor[][];interpretation:string;method?:"classic";graphs?:Graphs;counts?:{most:Record<Factor|"N",number>;least:Record<Factor|"N",number>};high_factors?:Factor[];factors:{factor:Factor;name:string;most:number;least:number;opportunities?:number;net:number;percentage?:string;level?:number;position?:string}[]};
export type DiscCommentary={overview:string;work_preferences?:string[];reflection_questions?:string[];self_reflection_only:true};
export type DiscReportValue={application_id:number;scores:DiscScores;commentary:DiscCommentary|null;commentary_available:boolean;report_job:{id:number;status:string;failure_reason:string|null}|null;role_fit?:RoleFitValue|null};
export const COLORS:Record<Factor,string>={D:"#ef4444",I:"#f59e0b",S:"#10b981",C:"#0ea5e9"};

export function Pie({scores}:{scores:DiscScores}){
 return <svg viewBox="0 0 240 240" role="img" aria-label={`DISC preference distribution: ${scores.factors.map(item=>`${item.name} ${item.percentage} percent`).join(", ")}`} className="mx-auto w-full max-w-72 drop-shadow-[0_12px_18px_rgba(28,23,29,0.08)]">
  {scores.factors.map((item,index)=>{const start=-Math.PI/2+scores.factors.slice(0,index).reduce((total,factor)=>total+Number(factor.percentage),0)/100*Math.PI*2;const share=Number(item.percentage),angle=share/100*Math.PI*2,end=start+angle,x1=120+104*Math.cos(start),y1=120+104*Math.sin(start),x2=120+104*Math.cos(end),y2=120+104*Math.sin(end);const path=`M120 120 L${x1} ${y1} A104 104 0 ${angle>Math.PI?1:0} 1 ${x2} ${y2} Z`;
   return share<=0?null:share>=100?<circle key={item.factor} cx="120" cy="120" r="104" fill={COLORS[item.factor]}><title>{item.name}: {item.percentage}%</title></circle>:<path key={item.factor} d={path} fill={COLORS[item.factor]} stroke="white" strokeWidth="2" className="origin-center transition-opacity hover:opacity-85 motion-reduce:transition-none"><title>{item.name}: {item.percentage}%</title></path>;
  })}
 </svg>;
}

const signed=(value:number)=>value>0?`+${value}`:`${value}`;
export const standing=(level:number)=>level>4?"Above midline":level===4?"Midline":"Below midline";

export function LevelGraph({title,caption,graph,difference=false,large=false}:{title:string;caption:string;graph:LevelPoint[];difference?:boolean;large?:boolean}){
 const W=240,H=large?300:210,left=10,right=24,top=12,bottom=28,pw=W-left-right,ph=H-top-bottom;
 const y=(position:number)=>top+(7-position)/7*ph,x=(index:number)=>left+pw*(index+0.5)/4;
 const points=graph.map((item,index)=>[x(index),y(Number(item.position))] as const);
 return <figure className="min-w-0">
  <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${title}: ${graph.map(item=>`${item.name} level ${item.level} of 7`).join(", ")}`} className={large?"mx-auto w-full max-w-80":"mx-auto w-full max-w-64"}>
   <rect x={left} y={y(4)} width={pw} height={y(3)-y(4)} className="fill-brand-100/70"/>
   {[1,2,3,4,5,6].map(band=><line key={band} x1={left} x2={left+pw} y1={y(band)} y2={y(band)} strokeWidth="1" className="stroke-slate-200"/>)}
   <rect x={left} y={top} width={pw} height={ph} fill="none" strokeWidth="1" className="stroke-slate-200"/>
   {[1,2,3,4,5,6,7].map(band=><text key={band} x={W-right+9} y={(y(band)+y(band-1))/2} dominantBaseline="middle" className="fill-slate-400 text-[11px] tabular-nums">{band}</text>)}
   <polyline points={points.map(point=>point.join(",")).join(" ")} fill="none" strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" className="stroke-brand-500"/>
   {graph.map((item,index)=><g key={item.factor}>
    <circle cx={points[index][0]} cy={points[index][1]} r="6" fill={COLORS[item.factor]} stroke="white" strokeWidth="2" className="pointer-events-none"/>
    <circle cx={points[index][0]} cy={points[index][1]} r="14" fill="transparent"><title>{`${item.name}: level ${item.level} of 7, ${standing(item.level).toLowerCase()} (${difference?`most minus least ${signed(item.raw)}`:`${item.raw} choices`})`}</title></circle>
    <text x={x(index)} y={H-9} textAnchor="middle" className="fill-slate-600 text-[13px] font-semibold">{item.factor}</text>
   </g>)}
  </svg>
  <figcaption className="mt-1 text-center"><span className="block text-sm font-medium text-slate-700">{title}</span><span className="block text-xs leading-5 text-slate-500">{caption}</span></figcaption>
 </figure>;
}

function ClassicProfile({scores,graphs}:{scores:DiscScores;graphs:Graphs}){
 const high=(scores.high_factors??[]).map(factor=>graphs.difference.find(item=>item.factor===factor)?.name).filter(Boolean);
 return <>
  <div className="grid items-center gap-6 rounded-2xl border border-slate-200/80 bg-white/60 p-4 sm:p-6 lg:grid-cols-[minmax(200px,0.8fr)_1fr]">
   <LevelGraph large difference title="Overall profile" caption="Most minus least choices" graph={graphs.difference}/>
   <div><h3 className="text-xl font-semibold tracking-tight">Your DISC profile</h3><p className="mt-2 text-sm leading-6 text-slate-500">Each factor sits on a level from 1 to 7. The shaded band is level 4, the midline; factors above it are your stronger tendencies. Levels are not percentiles or measures of ability.</p>
    <dl className="mt-5 grid gap-3 sm:grid-cols-2">{graphs.difference.map(item=><div key={item.factor} className="rounded-xl border border-slate-200/70 bg-white/60 p-3"><dt className="flex items-center gap-2 text-sm text-slate-600"><span aria-hidden className="size-2.5 rounded-full" style={{backgroundColor:COLORS[item.factor]}}/>{item.name}</dt><dd className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">Level {item.level}<span className="ml-2 text-xs font-normal text-slate-500">{standing(item.level)}</span></dd></div>)}</dl>
    <p className="mt-4 text-sm leading-6 text-slate-600">{high.length?`Above the midline: ${high.join(", ")}.`:"No factor is above the midline, so your responses show an even pattern."} {scores.balanced?"All four factors are level.":`Factor order: ${scores.rank_groups.map(group=>group.join(" = ")).join(" > ")}.`}</p>
   </div>
  </div>
  <div className="grid gap-6 rounded-2xl border border-slate-200/80 bg-white/60 p-4 sm:grid-cols-2 sm:p-6">
   <LevelGraph title="Most like me" caption="How you tend to act day to day" graph={graphs.most}/>
   <LevelGraph title="Least like me" caption="Lower points mean you turned down more of that factor's statements" graph={graphs.least}/>
  </div>
  <details className="rounded-xl border border-slate-200/80 p-4"><summary className="cursor-pointer text-sm font-medium">How your scores are calculated</summary><div className="mt-3 space-y-3 text-sm leading-6 text-slate-600"><p>Every statement has a fixed factor for a most-like choice and another for a least-like choice. Some choices count in only one column (N). Your choices are counted for each factor, and the overall profile uses most minus least.</p><p>Each count is then converted to a level from 1 to 7 with a separate norm table for every factor, because people pick some factors&apos; statements more often than others. The norms are provisional, and this is an unvalidated WeHire method.</p><div className="overflow-x-auto"><table className="w-full text-left text-xs"><caption className="sr-only">Auditable DISC selection counts and levels</caption><thead><tr>{["Factor","Most","Least","Most − least","Level"].map(label=><th key={label} className="px-2 py-2 font-medium">{label}</th>)}</tr></thead><tbody>{graphs.difference.map(item=><tr key={item.factor}><th scope="row" className="px-2 py-1.5 font-medium">{item.factor}</th><td className="px-2">{scores.counts?.most[item.factor]}</td><td className="px-2">{scores.counts?.least[item.factor]}</td><td className="px-2">{signed(item.raw)}</td><td className="px-2">{item.level}</td></tr>)}<tr><th scope="row" className="px-2 py-1.5 font-medium">N</th><td className="px-2">{scores.counts?.most.N}</td><td className="px-2">{scores.counts?.least.N}</td><td className="px-2 text-slate-400">Not scored</td><td/></tr></tbody></table></div></div></details>
 </>;
}

/** The written DISC profile: leading factors, a heading and the summary set beside a bar in those factors' colours. */
function ProfileSummary({scores,label,title,text,note}:{scores:DiscScores;label:string;title:string;text:string;note?:string}){
 const lead=scores.balanced?[]:(scores.high_factors?.length?scores.high_factors:scores.rank_groups[0]??[]);
 const leading=lead.map(factor=>scores.factors.find(item=>item.factor===factor)).filter(item=>!!item);
 const bar=leading.length>1?`linear-gradient(to bottom, ${leading.map(item=>COLORS[item.factor]).join(", ")})`:leading.length?COLORS[leading[0].factor]:"var(--color-brand-500)";
 return <section aria-label={label} className="relative overflow-hidden rounded-2xl border border-slate-200/80 bg-white/70 p-5 shadow-[0_1px_2px_rgb(15_23_42/0.04)] sm:p-6 dark:border-white/10 dark:bg-white/5">
  <span aria-hidden className="pointer-events-none absolute -right-16 -top-20 size-56 rounded-full bg-brand-400/10 blur-3xl dark:bg-brand-400/15"/>
  <div className="relative flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
   {leading.map(item=><span key={item.factor} className="inline-flex items-center gap-1.5 rounded-full bg-white px-2.5 py-0.5 text-xs font-medium text-slate-700 ring-1 ring-inset ring-slate-200 dark:bg-white/10 dark:text-white/85 dark:ring-white/15"><span aria-hidden className="size-1.5 rounded-full" style={{backgroundColor:COLORS[item.factor]}}/>{item.name}</span>)}
   {scores.balanced&&<span className="inline-flex items-center rounded-full bg-white px-2.5 py-0.5 text-xs font-medium text-slate-700 ring-1 ring-inset ring-slate-200 dark:bg-white/10 dark:text-white/85 dark:ring-white/15">Balanced profile</span>}
   <span className="text-sm font-medium text-slate-500 dark:text-white/60">{label}</span>
  </div>
  <h3 className="relative mt-2 text-2xl font-bold tracking-tight text-slate-950 dark:text-white">{title}</h3>
  <div className="relative mt-4 flex gap-4">
   <span aria-hidden className="w-1 shrink-0 rounded-full opacity-80" style={{background:bar}}/>
   <p className="max-w-3xl whitespace-pre-wrap text-[16px] leading-7 text-slate-700 dark:text-white/80"><EmphasizedText text={text} highlights={scores.factors.map(item=>item.name)}/></p>
  </div>
  {note&&<p className="relative mt-4 text-xs text-slate-500 dark:text-white/50">{note}</p>}
 </section>;
}

/** staff: shows the recruiter profile and role fit (staff only); canRequestFit lets assigned staff start it. */
export function DiscReport({value,canRequest=false,staff=false,canRequestFit=false,onRefresh}:{value:DiscReportValue;canRequest?:boolean;staff?:boolean;canRequestFit?:boolean;onRefresh?:()=>Promise<void>}){
 const [busy,setBusy]=useState(false),[error,setError]=useState("");const key=useRef<string|null>(null);
 const {scores,commentary,report_job:job}=value;
 const pending=!!job&&["queued","running"].includes(job.status);
 async function generate(){if(busy||pending)return;setBusy(true);setError("");key.current??=crypto.randomUUID();try{await request(`/applications/${value.application_id}/disc-questionnaire/report-jobs`,"POST",{}, {"Idempotency-Key":key.current});key.current=null;await onRefresh?.();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <div className="space-y-6">
  {scores.graphs?<ClassicProfile scores={scores} graphs={scores.graphs}/>:<>
  <div className="grid items-center gap-6 rounded-2xl border border-slate-200/80 bg-white/60 p-4 sm:p-6 lg:grid-cols-[minmax(180px,0.8fr)_1fr]">
   <Pie scores={scores}/>
   <div><div className="flex flex-wrap items-center gap-2"><h3 className="text-xl font-semibold tracking-tight">Your DISC preference profile</h3></div><p className="mt-2 text-sm leading-6 text-slate-500">Relative shares from your questionnaire choices. These are not population percentiles or measures of ability.</p>
    <dl className="mt-5 grid gap-3 sm:grid-cols-2">{scores.factors.map(item=><div key={item.factor} className="rounded-xl border border-slate-200/70 bg-white/60 p-3"><dt className="flex items-center gap-2 text-sm text-slate-600"><span aria-hidden className="size-2.5 rounded-full" style={{backgroundColor:COLORS[item.factor]}}/>{item.name}</dt><dd className="mt-1 text-2xl font-semibold tabular-nums text-slate-900">{item.percentage}<span className="ml-0.5 text-base text-slate-400">%</span></dd></div>)}</dl>
    <p className="mt-4 text-sm leading-6 text-slate-600">{scores.balanced?"Your responses show a balanced pattern across all four factors.":`Relative factor order: ${scores.rank_groups.map(group=>group.join(" = ")).join(" > ")}. Equal factors remain tied.`}</p>
   </div>
  </div>
  <details className="rounded-xl border border-slate-200/80 p-4"><summary className="cursor-pointer text-sm font-medium">How your scores are calculated</summary><div className="mt-3 space-y-3 text-sm leading-6 text-slate-600"><p>Each statement has a fixed, assumption-based D/I/S/C mapping. A most-like selection adds one; a least-like selection subtracts one. We adjust for the number of statements mapped to each factor.</p><p className="rounded-lg bg-slate-50 p-3 font-mono text-xs">Weight = (1 + (most − least) / mapped statements) / 2<br/>Share = weight / total of four weights × 100</p><p>Percentages use deterministic rounding to total exactly 100.00%. This is an unvalidated WeHire method, not the original 123test scoring key.</p><div className="overflow-x-auto"><table className="w-full text-left text-xs"><caption className="sr-only">Auditable DISC selection counts</caption><thead><tr>{["Factor","Most","Least","Mapped statements"].map(label=><th key={label} className="px-2 py-2 font-medium">{label}</th>)}</tr></thead><tbody>{scores.factors.map(item=><tr key={item.factor}><th scope="row" className="px-2 py-1.5 font-medium">{item.factor}</th><td className="px-2">{item.most}</td><td className="px-2">{item.least}</td><td className="px-2">{item.opportunities}</td></tr>)}</tbody></table></div></div></details>
  </>}
  {staff?<>
   {(value.role_fit?.fit?.profile??commentary?.overview)&&<ProfileSummary scores={scores} label="Personality profile" title="How they like to work" text={value.role_fit?.fit?.profile??commentary!.overview} note={value.role_fit?.fit?undefined:"Written for the candidate. A recruiter summary appears with the role fit."}/>}
   {value.role_fit&&<DiscRoleFit applicationId={value.application_id} value={value.role_fit} canRequest={canRequestFit} onRefresh={onRefresh}/>}
  </>:commentary?<ProfileSummary scores={scores} label="Your DISC personality type" title="How you like to work" text={commentary.overview}/>
  :<section className="rounded-xl border border-slate-200/70 p-4"><h4 className="font-medium">Your DISC personality type</h4>{pending?<p role="status" className="mt-3 flex items-center gap-2 text-sm text-slate-500"><Spinner/>Preparing your commentary. Your calculated scores are already available.</p>:<><p className="mt-2 text-sm leading-6 text-slate-500">{value.commentary_available?"Generate your DISC personality type interpretation using your saved scores.":"AI commentary is currently unavailable. Your scores and answers remain available."}</p>{canRequest&&value.commentary_available&&<button type="button" disabled={busy} onClick={()=>void generate()} className={buttonClass({variant:"secondary",className:"mt-3"})}>{busy?<Spinner/>:null}{job?.status==="failed"?"Retry AI commentary":"Generate AI commentary"}</button>}</>}{job?.failure_reason&&<Alert className="mt-3" tone="warning">{job.failure_reason} Your scores have not changed.</Alert>}</section>}
  {error&&<Alert>{error}</Alert>}
 </div>;
}
