"use client";
import { useEffect,useState,useRef } from "react";
import { adminRequest as request } from "@/lib/admin-api";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { inputClass, textareaClass } from "@/components/ui/styles";
import { buttonClass } from "@/components/ui/styles";
import { DEFAULT_INTERVIEW_QUESTION_COUNT, MAX_INTERVIEW_QUESTIONS } from "@/lib/vacancies";
type Run={id:number;kind:string;configuration_id:number;application_id:number|null;document_id:number|null;status:string;stage:string|null;job_id:number|null;failure_code:string|null;superseded:boolean};
export function PipelineStatus({vacancyId,configurationId,applicationId,revision,canStart=false,dirty=false,onReview}:{vacancyId:number;configurationId?:number;applicationId?:number;revision?:number;canStart?:boolean;dirty?:boolean;onReview?:(tab:"brief"|"scorecard"|"questions"|"interview")=>void}) {
 const [data,setData]=useState<{enabled:boolean;items:Run[]}|null>(null);
 const signature=useRef("");
 const [shortBrief,setShortBrief]=useState("");const [draftVacancy,setDraftVacancy]=useState(true);
 const [researchSalary,setResearchSalary]=useState(false);const [consent,setConsent]=useState(false);
 const [minExperience,setMinExperience]=useState(0);const [maxExperience,setMaxExperience]=useState(2);
 const [currency,setCurrency]=useState("MYR");const [interviews,setInterviews]=useState(true);const [questionCount,setQuestionCount]=useState(DEFAULT_INTERVIEW_QUESTION_COUNT);
 const [error,setError]=useState("");const [refresh,setRefresh]=useState(0);const [busy,setBusy]=useState(false);
 useEffect(()=>{let stopped=false;let timer:ReturnType<typeof setTimeout>;
 async function load(){try{const result=await request<{enabled:boolean;items:Run[]}>(`/staff/vacancies/${vacancyId}/pipeline-runs`);if(stopped)return;setData(result);setError("");const next=JSON.stringify(result.items.map(r=>[r.id,r.status,r.job_id]));if(next!==signature.current){signature.current=next;window.dispatchEvent(new Event("wehire:workflow-updated"));}timer=setTimeout(load,4000);}catch(e){if(!stopped)setError((e as Error).message);}}
 void load();return()=>{stopped=true;clearTimeout(timer);};},[vacancyId,refresh]);
 async function resume(id:number){setBusy(true);try{await request(`/staff/vacancies/${vacancyId}/pipeline-runs/${id}/resume`,"POST");setRefresh(n=>n+1);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 async function start(){
  if(!configurationId||revision===undefined)return;
  setBusy(true);setError("");
  try{
   await request(`/staff/vacancies/${vacancyId}/pipeline-runs/configurations/${configurationId}/start`,"POST",{
    revision,short_brief:shortBrief.trim(),draft_vacancy:draftVacancy,draft_interviews:interviews,question_count:questionCount,
    salary:researchSalary?{revision,public_search_confirmed:consent,experience_min:minExperience,experience_max:maxExperience,currency,period:"month"}:null});
   setRefresh(n=>n+1);
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }
 const runs=data?.items.filter(r=>applicationId?r.application_id===applicationId:(r.kind==="vacancy"||r.kind==="auxiliary")&&(!configurationId||r.configuration_id===configurationId));
 const currentRuns = runs?.filter(run => !run.superseded) ?? [];
 const activeRuns = currentRuns.filter(run => run.status !== "ready");
 const needsAttention = activeRuns.some(run => ["failed", "blocked"].includes(run.status));
 const awaitingReview = activeRuns.some(run => run.status.startsWith("awaiting_"));
 const processing = activeRuns.some(run => ["pending", "queued", "running", "processing"].includes(run.status));
 const statusLabel = needsAttention ? "Needs attention" : awaitingReview ? "Review required" : "Processing";
 const statusTone = needsAttention ? "danger" : awaitingReview ? "warning" : "neutral";
 const reviewTab=(status:string)=>status==="awaiting_scorecard_review"?"scorecard":status==="awaiting_question_review"?"questions":status==="awaiting_interview_review"?"interview":"brief";
 const reviewLabel=(status:string)=>status==="awaiting_scorecard_review"?"Review scorecard":status==="awaiting_question_review"?"Review mandatory questions":status==="awaiting_interview_review"?"Review interview questions":status==="awaiting_salary_review"?"Review salary research":"Review role brief";
 // Keep polling after completion so later work still appears without a page reload.
 if (!error && !activeRuns.length && !(canStart && data?.enabled)) return null;
 return <section aria-label="Recruitment workflow" className="my-5 space-y-3 rounded-2xl border border-slate-200/70 bg-white/40 p-4">
  {activeRuns.length > 0 && <div role="status" aria-live="polite" className="flex flex-wrap items-center gap-3 text-sm">
   {processing && <Spinner />}<span className="font-medium">Recruitment processing</span><Badge tone={statusTone}>{statusLabel}</Badge>
   {processing && <span className="text-slate-500">Results will appear when ready.</span>}
  </div>}
  {error && <Alert action={<button type="button" onClick={()=>setRefresh(n=>n+1)} className="shrink-0 underline">Retry</button>}>{error}</Alert>}
  {activeRuns.filter(run=>run.status.startsWith("awaiting_") || ["failed","blocked"].includes(run.status)).map(run=><div key={run.id} className="flex flex-wrap items-center gap-3 text-sm">
   {run.status.startsWith("awaiting_") ? <>
    <span className="text-slate-600">{reviewLabel(run.status)} to continue.</span>
    {onReview && <button type="button" onClick={()=>onReview(reviewTab(run.status))} className={buttonClass({variant:"secondary",size:"sm"})}>{reviewLabel(run.status)}</button>}
   </> : <>
    <span className="text-amber-800">{run.kind==="assessment" ? "Assessment processing" : "Recruitment processing"} needs attention. Review the related result.</span>
    {run.kind!=="auxiliary" && <button type="button" disabled={busy||!data?.enabled} onClick={()=>void resume(run.id)} className={buttonClass({variant:"secondary",size:"sm"})}>{busy ? "Resuming…" : "Resume / retry"}</button>}
   </>}
  </div>)}
 {canStart&&data?.enabled&&<details className="rounded-xl border border-brand-100 bg-white/60 p-4">
  <summary className="cursor-pointer font-medium">Prepare this vacancy automatically</summary>
  <div className="mt-4 space-y-4 text-sm">
   <p>Save staff-owned role details and select any project documents first. Generate vacancy details, optionally research salary, prepare the scorecard and mandatory questions, then draft interview questions. Reviews remain yours.</p>
   {dirty&&<p className="text-amber-700">Save your role changes before starting preparation.</p>}
   <label className="flex gap-2"><input type="checkbox" checked={draftVacancy} onChange={e=>setDraftVacancy(e.target.checked)}/>Draft vacancy details from a short brief</label>
   {draftVacancy&&<label className="block">Short role brief<textarea maxLength={4000} className={`${textareaClass} mt-2 min-h-24`} value={shortBrief} onChange={e=>setShortBrief(e.target.value)} placeholder="Hire a junior AI engineer to build our customer-support chatbot."/></label>}
   <label className="flex gap-2"><input type="checkbox" checked={researchSalary} onChange={e=>setResearchSalary(e.target.checked)}/>Include optional market salary research</label>
   {researchSalary&&<div className="space-y-3 rounded-lg border border-brand-100 p-3">
    <div className="grid gap-3 sm:grid-cols-3"><label>Minimum years<input aria-label="Minimum years" type="number" min={0} max={60} className={inputClass} value={minExperience} onChange={e=>setMinExperience(Number(e.target.value))}/></label><label>Maximum years<input aria-label="Maximum years" type="number" min={minExperience} max={60} className={inputClass} value={maxExperience} onChange={e=>setMaxExperience(Number(e.target.value))}/></label><label>Currency<input aria-label="Currency" maxLength={3} className={inputClass} value={currency} onChange={e=>setCurrency(e.target.value.toUpperCase())}/></label></div>
    <label className="flex gap-2"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/>I authorise public searches using the saved role title, seniority, location and experience range. Search credits and model tokens may be consumed. Private documents are excluded from search queries.</label>
    <p>Salary evidence must be reviewed and applied or dismissed before scorecard preparation continues. Internal-band checks remain available through the manual research panel.</p>
   </div>}
   <label className="flex gap-2"><input type="checkbox" checked={interviews} onChange={e=>setInterviews(e.target.checked)}/>Draft role-level interview questions after approval, alongside mandatory questions</label>
   {interviews&&<label className="block">Interview questions per level<input aria-label="Interview question count" type="number" min={1} max={MAX_INTERVIEW_QUESTIONS} className={`${inputClass} mt-1 max-w-28`} value={questionCount} onChange={e=>setQuestionCount(Number(e.target.value))}/></label>}
   <button disabled={busy||dirty||(draftVacancy&&!shortBrief.trim())||(researchSalary&&(!consent||maxExperience<minExperience||!(/^[A-Z]{3}$/).test(currency)))||questionCount<1||questionCount>MAX_INTERVIEW_QUESTIONS||runs?.some(r=>r.kind==="vacancy"&&r.status==="processing")} onClick={()=>void start()} className={buttonClass({size:"sm"})}>{busy?"Starting…":"Start preparation"}</button>
   <p className="text-xs text-slate-500">Existing manual generation, revisions, approvals and retries remain available. Starting a changed plan requires an explicit action; it does not process historical applications.</p>
  </div>
 </details>}
</section>;
}

/**
 * Invisible companion for pages that don't show the workflow panel: polls the vacancy's runs and
 * announces changes so drafting, salary, scorecard and questionnaire panels refresh themselves.
 */
export function WorkflowWatcher({vacancyId}:{vacancyId:number}) {
 const signature=useRef("");
 useEffect(()=>{let stopped=false;let timer:ReturnType<typeof setTimeout>;
 async function poll(){try{const result=await request<{items:Run[]}>(`/staff/vacancies/${vacancyId}/pipeline-runs`);if(stopped)return;const next=JSON.stringify(result.items.map(r=>[r.id,r.status,r.job_id]));if(next!==signature.current){signature.current=next;window.dispatchEvent(new Event("wehire:workflow-updated"));}}catch{/* best effort; panels still load on their own */}if(!stopped)timer=setTimeout(poll,4000);}
 void poll();return()=>{stopped=true;clearTimeout(timer);};},[vacancyId]);
 return null;
}
