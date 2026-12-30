"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Check, ClipboardList, RefreshCw, ThumbsDown, ThumbsUp } from "lucide-react";
import { adminRequest } from "@/lib/admin-api";
import { useLeaveGuard } from "@/lib/use-leave-guard";
import { Alert, Spinner } from "@/components/ui/feedback";
import { Dialog } from "@/components/ui/dialog";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { DiscResponse, type DiscAnswer, type DiscGroup, type SavedDisc } from "@/components/disc-response";

type Definition={questionnaire_id:string;groups:DiscGroup[];response_format:{instruction:string}};
type Choice={most_like?:number;least_like?:number};
type DraftAnswer={group:number}&Choice;
type Draft={answers:DraftAnswer[];saved_at:string|null};
type View={application_id:number;questionnaire:Definition;can_submit:boolean;submission:SavedDisc|null;draft?:Draft|null};

/** Stable JSON of the groups with at least one choice, so unchanged answers are never re-saved. */
function serialize(draft:Record<number,Choice>){
 return JSON.stringify(Object.entries(draft).map(([group,choice])=>({group:Number(group),...(choice.most_like!==undefined?{most_like:choice.most_like}:{}),...(choice.least_like!==undefined?{least_like:choice.least_like}:{})}))
  .filter(item=>"most_like" in item||"least_like" in item).sort((a,b)=>a.group-b.group));
}
function restore(answers:DraftAnswer[]){
 return Object.fromEntries(answers.map(({group,...choice})=>[group,choice])) as Record<number,Choice>;
}

export function DiscQuestionnaire({applicationId,onComplete,onPendingChange,inviteRequest}:{applicationId?:number;inviteRequest?:typeof adminRequest;onComplete:()=>void;onPendingChange:(value:boolean)=>void}){
  const request = inviteRequest ?? adminRequest;
  const endpoint = inviteRequest ? "/assessment-invite/disc-questionnaire" : `/applications/${applicationId}/disc-questionnaire`;
 const [data,setData]=useState<View|null>(null),[draft,setDraft]=useState<Record<number,Choice>>({});
 const [error,setError]=useState(""),[busy,setBusy]=useState(false),[attempted,setAttempted]=useState(false),[leaving,setLeaving]=useState(false);
 const [savedBody,setSavedBody]=useState("[]"),[savedAt,setSavedAt]=useState<string|null>(null),[saveError,setSaveError]=useState(""),[restored,setRestored]=useState(0);
 const mounted=useRef(false),key=useRef<string|null>(null),fingerprint=useRef("");
 // Autosave bookkeeping lives in refs so overlapping saves send the newest answers exactly once.
 const hydrated=useRef(false),savedRef=useRef("[]"),latest=useRef("[]"),saving=useRef(false);
 const load=useCallback(async()=>{try{const value=await request<View>(endpoint);if(!mounted.current)return;
  if(!hydrated.current){hydrated.current=true;const answers=value.submission?[]:value.draft?.answers??[],body=serialize(restore(answers));
   savedRef.current=latest.current=body;setSavedBody(body);setDraft(restore(answers));setSavedAt(value.draft?.saved_at??null);setRestored(answers.length);}
  setData(value);setError("");}catch(e){if(mounted.current)setError((e as Error).message);}},[endpoint, request]);
 useEffect(()=>{mounted.current=true;const timer=setTimeout(()=>void load(),0);return()=>{mounted.current=false;clearTimeout(timer);};},[load]);
 const pending=!!data?.submission?.report_job&&["queued","running"].includes(data.submission.report_job.status);
 useEffect(()=>{if(!pending)return;const timer=setInterval(()=>void load(),2500);return()=>clearInterval(timer);},[pending,load]);
 const groups=data?.questionnaire.groups??[];
 const complete=(group:number)=>draft[group]?.most_like!==undefined&&draft[group]?.least_like!==undefined&&draft[group].most_like!==draft[group].least_like;
 const answered=groups.filter(group=>complete(group.group)).length;
 const questionnaireId=data?.questionnaire.questionnaire_id;
 const editable=!!data?.can_submit&&!data.submission;
 const body=useMemo(()=>serialize(draft),[draft]);
 const unsaved=editable&&body!==savedBody;
 const persist=useCallback(async()=>{
  if(saving.current||!questionnaireId)return latest.current===savedRef.current;
  saving.current=true;
  try{
   while(latest.current!==savedRef.current){
    const next=latest.current;
    const value=await request<Draft>(`${endpoint}/draft`,"PUT",{questionnaire_id:questionnaireId,answers:JSON.parse(next)});
    if(!mounted.current)return false;
    savedRef.current=next;setSavedBody(next);setSavedAt(value.saved_at);
   }
   setSaveError("");return true;
  }catch(e){if(mounted.current)setSaveError((e as Error).message);return false;}
  finally{saving.current=false;}
 },[endpoint, request,questionnaireId]);
 useEffect(()=>{latest.current=body;if(!editable||body===savedRef.current)return;const timer=setTimeout(()=>void persist(),600);return()=>clearTimeout(timer);},[body,editable,persist]);
 useEffect(()=>{onPendingChange(unsaved);return()=>onPendingChange(false);},[unsaved,onPendingChange]);
 useLeaveGuard(unsaved,()=>{setLeaving(true);void persist();});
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
  try{const value=await request<View>(`${endpoint}/submissions`,"POST",payload,{"Idempotency-Key":key.current!});if(mounted.current){setData(value);setDraft({});key.current=null;onComplete();}}
  catch(e){if(mounted.current)setError((e as Error).message);}finally{if(mounted.current)setBusy(false);}
 }
 return <section aria-label="Built-in DISC questionnaire" className={cn(cardClass,"mt-6 p-5 sm:p-8")}>
  <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-widest text-brand-600">Complete here in WeHire</p><h2 className="mt-2 text-2xl font-semibold tracking-tight">DISC questionnaire</h2></div><ClipboardList aria-hidden className="size-7 text-brand-500"/></div>
  {error&&<Alert className="mt-4" action={!data?<button type="button" onClick={()=>void load()} className="underline">Retry</button>:undefined}>{error}</Alert>}
  {!data&&!error&&<p role="status" className="mt-5 flex items-center gap-2 text-sm"><Spinner/>Loading questionnaire…</p>}
  {data?.submission?<div className="mt-5"><DiscResponse value={data.submission} canRequest={!inviteRequest} onRefresh={load}/></div>:data&&!data.can_submit?<p className="mt-5 text-sm leading-6 text-slate-600">DISC responses are closed for this application. Submitted questionnaire answers cannot be changed.</p>:data&&<>
   <p className="mt-4 text-sm leading-7 text-slate-600">There are 28 groups of four statements. In each group, choose <strong>one most like you</strong> with the green thumb and <strong>one different statement least like you</strong> with the red thumb. There are no right or wrong answers.</p>
   <div role="status" aria-live="polite" className="mt-5 flex flex-wrap items-center justify-between gap-2 text-sm"><span className="flex flex-wrap items-center gap-x-3 gap-y-1"><span className="font-semibold tabular-nums">{answered} / {groups.length} groups complete</span><SaveStatus unsaved={unsaved} error={saveError} savedAt={savedAt} onRetry={()=>void persist()}/></span><span className="flex gap-4 text-xs text-slate-500"><span className="inline-flex items-center gap-1"><ThumbsUp aria-hidden className="size-4 text-emerald-600"/>Most like me</span><span className="inline-flex items-center gap-1"><ThumbsDown aria-hidden className="size-4 text-rose-600"/>Least like me</span></span></div>
   <div role="progressbar" aria-label="Questionnaire completion" aria-valuemin={0} aria-valuemax={28} aria-valuenow={answered} className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-200/70"><div className="h-full rounded-full bg-brand-500 transition-[width] duration-300 motion-reduce:transition-none" style={{width:`${answered/28*100}%`}}/></div>
   {restored>0&&<p className="mt-4 rounded-xl bg-brand-50/80 px-4 py-3 text-sm text-brand-800 ring-1 ring-inset ring-brand-100 dark:bg-brand-500/10 dark:text-[#ddd3ff] dark:ring-brand-400/20">Welcome back. Your earlier choices in {restored} {restored===1?"group are":"groups are"} restored, so you can pick up where you left off.</p>}
   <form className="mt-6" onSubmit={event=>{event.preventDefault();void submit();}}>
    <div className="grid items-start gap-4 xl:grid-cols-2">{groups.map(({group,statements})=>{
     const choice=draft[group]??{},picked=(choice.most_like!==undefined?1:0)+(choice.least_like!==undefined?1:0),done=complete(group),missing=attempted&&!done;
     return <fieldset id={`disc-group-${group}`} tabIndex={-1} key={group} disabled={busy} className={cn("min-w-0 scroll-mt-24 rounded-[1.4rem] border bg-white/80 p-4 shadow-[0_1px_2px_rgb(40_24_80/0.04),0_14px_32px_-26px_rgb(76_29_149/0.4)] outline-none transition-[border-color,box-shadow] duration-300 focus-visible:ring-4 focus-visible:ring-brand-100 sm:p-5 dark:bg-white/[0.04]",
      missing?"border-rose-300 dark:border-rose-400/40":done?"border-brand-200/90 dark:border-brand-400/25":"border-slate-200/80 dark:border-white/10")}>
     <legend className="sr-only">Group {group} of {groups.length}</legend>
     <div aria-hidden className="mb-3.5 flex items-center justify-between gap-3">
      <div className="flex items-center gap-2.5">
       <span className={cn("grid size-8 place-items-center rounded-[0.65rem] text-[14px] font-semibold tabular-nums transition-colors",done?"bg-[linear-gradient(135deg,#a78bfa,#6d28d9)] text-white shadow-[0_6px_14px_-8px_rgb(109_40_217/0.9)]":"bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-brand-500/10 dark:text-[#ddd3ff] dark:ring-brand-400/20")}>{group}</span>
       <span className="text-sm font-semibold text-slate-800 dark:text-slate-800">Group {group}<span className="font-normal text-slate-400"> of {groups.length}</span></span>
      </div>
      <span className={cn("inline-flex h-6 items-center gap-1 rounded-full px-2.5 text-[12px] font-semibold ring-1 ring-inset",
       done?"bg-brand-50 text-brand-700 ring-brand-100 dark:bg-brand-500/10 dark:text-[#ddd3ff] dark:ring-brand-400/20":missing?"bg-rose-50 text-rose-700 ring-rose-200 dark:bg-rose-500/10 dark:text-rose-300 dark:ring-rose-400/20":"bg-slate-50 text-slate-500 ring-slate-200/80 dark:bg-white/5 dark:ring-white/10")}>
       {done?<><Check className="size-3"/>Done</>:`${picked} of 2 chosen`}</span>
     </div>
     <div className="space-y-1.5">{statements.map((statement,index)=>{const most=choice.most_like===index,least=choice.least_like===index;return <div key={index} className={cn("flex items-center gap-3 rounded-xl py-2 pl-3.5 pr-2 ring-1 ring-inset transition-colors duration-200",
      most?"bg-emerald-50/80 ring-emerald-200/80 dark:bg-emerald-500/10 dark:ring-emerald-400/25":least?"bg-rose-50/60 ring-rose-200/70 dark:bg-rose-500/10 dark:ring-rose-400/20":"bg-slate-50/60 ring-slate-200/60 hover:bg-white hover:ring-slate-300/70 dark:bg-white/[0.02] dark:ring-white/10 dark:hover:bg-white/[0.05] dark:hover:ring-white/20")}>
      <span id={`disc-statement-${group}-${index}`} className={cn("min-w-0 flex-1 text-sm leading-6",most?"font-semibold text-emerald-900 dark:text-[#a7f3d0]":least?"text-rose-900/70 dark:text-[#fecdd3]/85":"text-slate-700 dark:text-slate-600")}>{statement}</span>
      <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-white p-1 shadow-[0_1px_2px_rgb(0_0_0/0.05)] ring-1 ring-inset ring-slate-200/80 dark:bg-white/5 dark:ring-white/10">
       <button type="button" aria-label={`Most like me: group ${group}, statement ${index+1}`} aria-pressed={most} aria-describedby={`disc-statement-${group}-${index}`} title="Most like me" onClick={()=>select(group,"most_like",index)} className={cn("grid size-8 place-items-center rounded-full transition duration-150 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-emerald-200 dark:focus-visible:ring-emerald-400/30 active:scale-90 disabled:opacity-50",most?"bg-emerald-500 text-white shadow-[0_6px_12px_-6px_rgb(16_185_129/0.9)]":"text-slate-400 hover:bg-emerald-50 hover:text-emerald-600 dark:text-slate-400 dark:hover:bg-emerald-500/15 dark:hover:text-[#6ee7b7]")}><ThumbsUp aria-hidden className="size-4"/></button>
       <button type="button" aria-label={`Least like me: group ${group}, statement ${index+1}`} aria-pressed={least} aria-describedby={`disc-statement-${group}-${index}`} title="Least like me" onClick={()=>select(group,"least_like",index)} className={cn("grid size-8 place-items-center rounded-full transition duration-150 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-rose-200 dark:focus-visible:ring-rose-400/30 active:scale-90 disabled:opacity-50",least?"bg-rose-500 text-white shadow-[0_6px_12px_-6px_rgb(244_63_94/0.9)]":"text-slate-400 hover:bg-rose-50 hover:text-rose-600 dark:text-slate-400 dark:hover:bg-rose-500/15 dark:hover:text-[#fda4af]")}><ThumbsDown aria-hidden className="size-4"/></button>
      </span>
     </div>;})}</div>
    </fieldset>;})}</div>
    <div className="mt-6 flex flex-wrap items-center gap-3"><button type="submit" disabled={busy} className={buttonClass({size:"lg"})}>{busy?<Spinner/>:<ClipboardList aria-hidden/>}{busy?"Submitting…":"Submit all 28 groups"}</button><p className="text-xs text-slate-500">Your scores appear immediately; AI commentary is prepared separately.</p></div>
   </form>
   <p className="mt-4 text-xs text-slate-400">Questions adapted from 123test, with some statements revised by WeHire so each group offers one clear D, I, S and C statement. This is a WeHire response record, not an official 123test report.</p>
  </>}
  <Dialog open={leaving} onClose={()=>setLeaving(false)} title="Your latest choice is still saving" size="sm" icon={<RefreshCw/>}><p className="text-sm leading-6 text-slate-600">Your answers save automatically, so you can leave and continue later. Wait a moment for the latest choice to save, then try again.</p>{saveError&&<p className="mt-2 text-sm text-rose-700">{saveError}</p>}<button type="button" className={buttonClass({className:"mt-4"})} onClick={async()=>{if(await persist())setLeaving(false);}}>Save now</button><button type="button" className={buttonClass({variant:"ghost",className:"mt-2"})} onClick={()=>setLeaving(false)}>Keep answering</button></Dialog>
 </section>;
}

function SaveStatus({unsaved,error,savedAt,onRetry}:{unsaved:boolean;error:string;savedAt:string|null;onRetry:()=>void}){
 if(unsaved&&error)return <span className="inline-flex items-center gap-1.5 text-xs font-medium text-rose-700 dark:text-rose-300">Not saved<button type="button" onClick={onRetry} className="underline underline-offset-2">Retry</button></span>;
 if(unsaved)return <span className="inline-flex items-center gap-1.5 text-xs text-slate-500"><Spinner/>Saving…</span>;
 if(!savedAt)return null;
 return <span title={`Saved ${savedAt}`} className="inline-flex items-center gap-1 text-xs text-slate-500"><Check aria-hidden className="size-3.5 text-emerald-600"/>Saved</span>;
}
