"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ArrowRight, CheckCircle2, CircleDashed, CircleAlert } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { Spinner } from "@/components/ui/feedback";
import { cardClass, cn } from "@/components/ui/styles";
import { SubmissionAcknowledgement } from "@/components/submission-acknowledgement";

const mandatoryLabels = {
 confirmation_required:"Confirm requirements", unavailable:"Questions unavailable",
 awaiting_publication:"Awaiting publication", required:"Answers required",
 submitted:"Answers submitted", not_required:"Not required",
};
export type Completion = {submissions_complete:boolean;received:Record<string,boolean>;processing:Record<string,string>;mandatory_questions:keyof typeof mandatoryLabels};
type Kind = "resume"|"disc"|"iq"|"questions";

const STEPS: {kind:Kind;label:string}[] = [
 {kind:"resume",label:"Resume"},
 {kind:"disc",label:"DISC response"},
 {kind:"iq",label:"IQ test"},
 {kind:"questions",label:"Mandatory questions"},
];

export function ApplicationCompletion({applicationId,submitted,current,roleTitle,onSubmissionChecked}:{
 applicationId:number;submitted:boolean;current?:Kind;roleTitle?:string;onSubmissionChecked:(applicationId:number)=>void;
}) {
 const [value,setValue]=useState<Completion|null>(null);
 const [acknowledge,setAcknowledge]=useState(false);
 const [error,setError]=useState("");
 useEffect(()=>{
  let active=true,inFlight=false,checkSubmission=submitted;
  async function load(){
   if(inFlight)return;
   inFlight=true;
   try{
    const data=await request<{completion:Completion}>(`/applications/${applicationId}/assessments`);
    if(!active)return;
    setValue(data.completion);setError("");
    if(checkSubmission&&data.completion.submissions_complete)setAcknowledge(true);
   }
   catch{if(active){setValue(null);setError("Unable to check submission and interpretation status. Refresh this page to try again.");}}
   finally{
    inFlight=false;
    // Polling and later visits must not replay a submission acknowledgement.
    if(active&&checkSubmission){
     checkSubmission=false;
     onSubmissionChecked(applicationId);
    }
   }
  }
  void load();const timer=setInterval(()=>{if(document.visibilityState!=="hidden")void load();},3000);
  const focus=()=>void load();window.addEventListener("focus",focus);
  return()=>{active=false;clearInterval(timer);window.removeEventListener("focus",focus);};
 },[applicationId,submitted,onSubmissionChecked]);
 const attention=value&&Object.values(value.processing||{}).some(state=>["failed","needs_review","awaiting_staff"].includes(state));
 const pending=value&&Object.values(value.processing||{}).some(state=>["queued","running"].includes(state));
 const unscored=["awaiting_scoring","awaiting_commentary"].includes(value?.processing?.disc??"");
 const steps=value?.mandatory_questions==="not_required"?STEPS.filter(step=>step.kind!=="questions"):STEPS;
 const done=value?steps.filter(({kind})=>kind==="questions"?value.mandatory_questions==="submitted":value.received[kind]).length:0;
 const resumeUrl=`/candidate/resume?application_id=${applicationId}`;
 return <section aria-label="Required application items" className={cn(cardClass,"p-5 sm:p-6")}>
  <div className="flex flex-wrap items-end justify-between gap-3">
   <div><h2 className="text-lg font-semibold">{error?"Status unavailable":!value?"Checking application status":!value.submissions_complete?"Complete your application":attention?"Required items received · interpretation needs attention":pending?"Required items received · interpretation in progress":unscored?"Required items received · DISC commentary unavailable":"All required items received"}</h2>
    <p className="mt-1 text-sm text-slate-500">Submit your resume, DISC questionnaire, IQ test, and any mandatory answers for this vacancy.</p></div>
   {value&&<p className="text-sm font-semibold tabular-nums text-slate-700">{done}<span className="text-slate-400"> / {steps.length} items received</span></p>}
  </div>
  {value&&<div aria-hidden className="mt-4 h-1.5 overflow-hidden rounded-full bg-slate-200/70"><div className={cn("h-full rounded-full transition-[width] duration-700 ease-out",attention?"bg-amber-500":"bg-gradient-to-r from-brand-500 to-emerald-500")} style={{width:`${done/steps.length*100}%`}}/></div>}
  {error?<p role="alert" className="mt-4 text-sm text-amber-700">{error}</p>
  :!value?<p role="status" className="mt-4 flex items-center gap-2 text-sm text-slate-500"><Spinner/>Checking required items…</p>
  :<ul className={cn("mt-4 grid gap-2.5",steps.length===4?"sm:grid-cols-2 lg:grid-cols-4":"sm:grid-cols-3")}>{steps.map(({kind,label})=>{
   const received=value.received[kind],here=kind===current;
   const state=kind==="resume"?null:value.processing?.[kind];
   const problem=state&&["failed","needs_review","awaiting_staff"].includes(state);
   const successful=kind==="questions"?value.mandatory_questions==="submitted":received&&(kind==="resume"||state==="succeeded");
   const labels:Record<string,string>={failed:"Interpretation failed",queued:"Interpretation queued",running:"Interpreting…",awaiting_staff:"Awaiting staff processing",needs_review:"Report needs review",awaiting_scoring:"Answers saved · scoring not configured",awaiting_commentary:"Scores ready · AI commentary unavailable",succeeded:"Interpretation complete"};
   const statusLabel=kind==="questions"?mandatoryLabels[value.mandatory_questions]:!received?(kind==="disc"?"Questionnaire required":kind==="iq"?"Test required":"Upload required"):kind==="resume"?"File uploaded":kind==="iq"&&state==="succeeded"?"Test complete":labels[state||""]||"Uploaded · processing unconfirmed";
   const href=kind==="questions"?(current==="resume"?"#mandatory-questions":`${resumeUrl}#mandatory-questions`):kind==="resume"?resumeUrl:`/candidate/assessments/${kind}?application_id=${applicationId}`;
   return <li key={kind}><Link aria-current={here?"page":undefined} href={href}
    className={cn("group flex h-full items-center gap-3 rounded-2xl border px-4 py-3 transition duration-200 hover:-translate-y-px hover:shadow-lift",
     problem?"border-amber-300 bg-amber-50/70":here?"border-brand-300 bg-brand-50/70 ring-2 ring-brand-100":successful?"border-emerald-200/80 bg-emerald-50/50":"border-slate-200/80 bg-white/50")}>
    <span className="min-w-0 flex-1"><span className="block text-sm font-semibold text-slate-800">{label}</span>
     <span className={cn("mt-0.5 flex items-center gap-1 text-xs font-medium",successful?"text-emerald-700":"text-amber-700")}>{problem?<CircleAlert aria-hidden className="size-3.5"/>:successful?<CheckCircle2 aria-hidden className="size-3.5"/>:<CircleDashed aria-hidden className="size-3.5"/>}{statusLabel}</span></span>
    <ArrowRight aria-hidden className="size-4 shrink-0 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-brand-500"/>
   </Link></li>;})}</ul>}
  <SubmissionAcknowledgement open={acknowledge} onClose={()=>setAcknowledge(false)} applicationId={applicationId} roleTitle={roleTitle} mandatoryAnswersSubmitted={value?.mandatory_questions==="submitted"}/>
  <p className="mt-4 text-xs leading-5 text-slate-500">DISC and IQ are completed here in WeHire; no screenshots are needed. DISC commentary is prepared separately, and none of these affect screening points.</p>
 </section>;
}
