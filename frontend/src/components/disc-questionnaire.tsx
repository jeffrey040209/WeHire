"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ClipboardList, RefreshCw, ThumbsDown, ThumbsUp } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { useLeaveGuard } from "@/lib/use-leave-guard";
import { Alert, Spinner } from "@/components/ui/feedback";
import { Dialog } from "@/components/ui/dialog";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { DiscResponse, type DiscAnswer, type DiscGroup, type SavedDisc } from "@/components/disc-response";

type Definition={questionnaire_id:string;groups:DiscGroup[];response_format:{instruction:string}};
type View={application_id:number;questionnaire:Definition;can_submit:boolean;submission:SavedDisc|null};
type Choice={most_like?:number;least_like?:number};

export function DiscQuestionnaire({applicationId,onComplete,onPendingChange}:{applicationId:number;onComplete:()=>void;onPendingChange:(value:boolean)=>void}){
 const [data,setData]=useState<View|null>(null),[draft,setDraft]=useState<Record<number,Choice>>({});
 const [error,setError]=useState(""),[busy,setBusy]=useState(false),[attempted,setAttempted]=useState(false),[leaving,setLeaving]=useState(false);
 const mounted=useRef(false),key=useRef<string|null>(null),fingerprint=useRef("");
 const load=useCallback(async()=>{try{const value=await request<View>(`/applications/${applicationId}/disc-questionnaire`);if(mounted.current){setData(value);setError("");}}catch(e){if(mounted.current)setError((e as Error).message);}},[applicationId]);
 useEffect(()=>{mounted.current=true;const timer=setTimeout(()=>void load(),0);return()=>{mounted.current=false;clearTimeout(timer);};},[load]);
 const pending=!!data?.submission?.report_job&&["queued","running"].includes(data.submission.report_job.status);
 useEffect(()=>{if(!pending)return;const timer=setInterval(()=>void load(),2500);return()=>clearInterval(timer);},[pending,load]);
 const groups=data?.questionnaire.groups??[];
 const complete=(group:number)=>draft[group]?.most_like!==undefined&&draft[group]?.least_like!==undefined&&draft[group].most_like!==draft[group].least_like;
 const answered=groups.filter(group=>complete(group.group)).length;
 const dirty=!!data?.can_submit&&Object.keys(draft).length>0;
 useEffect(()=>{onPendingChange(dirty);return()=>onPendingChange(false);},[dirty,onPendingChange]);
 useLeaveGuard(dirty,()=>setLeaving(true));
 function select(group:number,side:"most_like"|"least_like",index:number){
  if(busy||!data?.can_submit)return;
  setError("");
  const opposite=side==="most_like"?"least_like":"most_like";
  setDraft(current=>({...current,[group]:{...current[group],[side]:index,...(current[group]?.[opposite]===index?{[opposite]:undefined}:{})}}));
 }
 async function submit(){
  if(!data?.can_submit||busy)return;
  setAttempted(true);
  const missing=groups.find(group=>!complete(group.group));
  if(missing){setError("Choose one most-like and one different least-like statement in every group.");document.getElementById(`disc-group-${missing.group}`)?.focus();return;}
  const answers:DiscAnswer[]=groups.map(({group})=>({group,most_like:draft[group].most_like!,least_like:draft[group].least_like!}));
  const payload={questionnaire_id:data.questionnaire.questionnaire_id,answers};
  const next=JSON.stringify(payload);if(fingerprint.current!==next){fingerprint.current=next;key.current=crypto.randomUUID();}
  setBusy(true);setError("");
  try{const value=await request<View>(`/applications/${applicationId}/disc-questionnaire/submissions`,"POST",payload,{"Idempotency-Key":key.current!});if(mounted.current){setData(value);setDraft({});key.current=null;onComplete();}}
  catch(e){if(mounted.current)setError((e as Error).message);}finally{if(mounted.current)setBusy(false);}
 }
 return <section aria-label="Built-in DISC questionnaire" className={cn(cardClass,"mt-6 p-5 sm:p-8")}>
  <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-widest text-brand-600">Complete here in WeHire</p><h2 className="mt-2 text-2xl font-semibold tracking-tight">DISC questionnaire</h2></div><ClipboardList aria-hidden className="size-7 text-brand-500"/></div>
  {error&&<Alert className="mt-4" action={!data?<button type="button" onClick={()=>void load()} className="underline">Retry</button>:undefined}>{error}</Alert>}
  {!data&&!error&&<p role="status" className="mt-5 flex items-center gap-2 text-sm"><Spinner/>Loading questionnaire…</p>}
  {data?.submission?<div className="mt-5"><DiscResponse value={data.submission} canRequest onRefresh={load}/></div>:data&&!data.can_submit?<p className="mt-5 text-sm leading-6 text-slate-600">DISC responses are closed for this application. Submitted questionnaire answers cannot be changed.</p>:data&&<>
   <p className="mt-4 text-sm leading-7 text-slate-600">There are 28 groups of four statements. In each group, choose <strong>one most like you</strong> with the green thumb and <strong>one different statement least like you</strong> with the red thumb. There are no right or wrong answers.</p>
   <p className="mt-2 text-sm leading-6 text-slate-500">Answer every group before submitting. Your answers will be final. Your report uses a <strong>custom WeHire scoring method</strong> and can include an AI reflection. It is not the original 123test scoring method.</p>
   <div role="status" aria-live="polite" className="mt-5 flex flex-wrap items-center justify-between gap-2 text-sm"><span className="font-semibold tabular-nums">{answered} / {groups.length} groups complete</span><span className="flex gap-4 text-xs text-slate-500"><span className="inline-flex items-center gap-1"><ThumbsUp aria-hidden className="size-4 text-emerald-600"/>Most like me</span><span className="inline-flex items-center gap-1"><ThumbsDown aria-hidden className="size-4 text-red-600"/>Least like me</span></span></div>
   <div role="progressbar" aria-label="Questionnaire completion" aria-valuemin={0} aria-valuemax={28} aria-valuenow={answered} className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-200/70"><div className="h-full rounded-full bg-brand-500 transition-[width] duration-300 motion-reduce:transition-none" style={{width:`${answered/28*100}%`}}/></div>
   <form className="mt-6" onSubmit={event=>{event.preventDefault();void submit();}}>
    <div className="grid items-start gap-4 xl:grid-cols-2">{groups.map(({group,statements})=><fieldset id={`disc-group-${group}`} tabIndex={-1} key={group} disabled={busy} className={cn("min-w-0 scroll-mt-24 rounded-2xl border bg-white/50 p-4 outline-none focus-visible:ring-4 focus-visible:ring-brand-100 sm:p-5",attempted&&!complete(group)?"border-red-300":"border-slate-200/80")}>
     <legend className="px-2 text-xs font-semibold uppercase tracking-wider text-slate-500">Group {group}</legend>
     <div className="space-y-2">{statements.map((statement,index)=>{const most=draft[group]?.most_like===index,least=draft[group]?.least_like===index;return <div key={index} className={cn("flex items-center gap-2 rounded-xl px-2 py-2 sm:gap-3",most?"bg-emerald-50/70":least?"bg-red-50/50":"")}>
      <button type="button" aria-label={`Most like me: group ${group}, statement ${index+1}`} aria-pressed={most} aria-describedby={`disc-statement-${group}-${index}`} onClick={()=>select(group,"most_like",index)} className={cn("grid size-10 shrink-0 place-items-center rounded-lg border transition duration-150 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-emerald-200 disabled:opacity-50",most?"border-emerald-500 bg-emerald-100 text-emerald-700":"border-slate-200 bg-white/80 text-slate-400 hover:border-emerald-400 hover:text-emerald-600")}><ThumbsUp aria-hidden className="size-5"/></button>
      <button type="button" aria-label={`Least like me: group ${group}, statement ${index+1}`} aria-pressed={least} aria-describedby={`disc-statement-${group}-${index}`} onClick={()=>select(group,"least_like",index)} className={cn("grid size-10 shrink-0 place-items-center rounded-lg border transition duration-150 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-red-200 disabled:opacity-50",least?"border-red-400 bg-red-100 text-red-700":"border-slate-200 bg-white/80 text-slate-400 hover:border-red-400 hover:text-red-600")}><ThumbsDown aria-hidden className="size-5"/></button>
      <span id={`disc-statement-${group}-${index}`} className={cn("min-w-0 text-sm leading-6",most?"font-semibold text-slate-900":least?"text-slate-500 line-through":"text-slate-700")}>{statement}</span>
     </div>;})}</div>
    </fieldset>)}</div>
    <div className="mt-6 flex flex-wrap items-center gap-3"><button type="submit" disabled={busy} className={buttonClass({size:"lg"})}>{busy?<Spinner/>:<ClipboardList aria-hidden/>}{busy?"Submitting…":"Submit all 28 groups"}</button><p className="text-xs text-slate-500">Custom scores appear immediately; AI commentary is prepared separately.</p></div>
   </form>
   <p className="mt-4 text-xs text-slate-400">Question wording supplied from 123test. This is a WeHire response record, not an official 123test report.</p>
  </>}
  <Dialog open={leaving} onClose={()=>setLeaving(false)} title="Your DISC answers are not submitted" size="sm" icon={<RefreshCw/>}><p className="text-sm leading-6 text-slate-600">Complete all 28 groups and submit to save your answers, or discard unsubmitted choices to leave. Reloading this page will lose unsubmitted choices.</p><button type="button" className={buttonClass({className:"mt-4"})} onClick={()=>setLeaving(false)}>Continue questionnaire</button><button type="button" className={buttonClass({variant:"ghost",className:"mt-2"})} onClick={()=>{setDraft({});setAttempted(false);setError("");setLeaving(false);}}>Discard unsubmitted choices</button></Dialog>
 </section>;
}
