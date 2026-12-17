"use client";
import Link from "next/link";
import { useCallback,useEffect,useState } from "react";
import { ArrowLeft } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { Alert,Badge,Spinner } from "@/components/ui/feedback";
import { Reveal } from "@/components/ui/motion";
import { buttonClass,inputClass,cardClass,cn } from "@/components/ui/styles";
import { ApplicationCompletion } from "@/components/application-completion";
import { DiscQuestionnaire } from "@/components/disc-questionnaire";
import { adminRequest as request } from "@/lib/admin-api";
import type { Identity } from "@/lib/api";

type Context={application_id:number;role_title:string};
export function CandidateDiscPage({user,initialApplicationId}:{user:Identity;initialApplicationId?:string}){
 const [contexts,setContexts]=useState<Context[]>([]),[application,setApplication]=useState("");
 const [loading,setLoading]=useState(true),[error,setError]=useState("");
 const [dirty,setDirty]=useState(false),[submittedApplication,setSubmittedApplication]=useState<number|null>(null);
 const clearSubmission=useCallback((id:number)=>setSubmittedApplication(current=>current===id?null:current),[]);
 useEffect(()=>{let active=true;request<{items:Context[]}>("/candidate/resume-contexts").then(result=>{if(active){setContexts(result.items);setApplication(initialApplicationId?(result.items.some(row=>String(row.application_id)===initialApplicationId)?initialApplicationId:""):String(result.items[0]?.application_id||""));}}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[initialApplicationId]);
 const selected=contexts.find(row=>String(row.application_id)===application);
 return <div data-theme="candidate" className="min-h-dvh text-slate-900"><AppHeader caption="DISC questionnaire" account={<UserMenu user={user}/>}/>
  <main id="main" className="mx-auto max-w-5xl px-4 py-8 sm:px-6 sm:py-10">
   <Link href="/candidate" className={buttonClass({variant:"ghost",size:"sm"})}><ArrowLeft aria-hidden/>Your input pages</Link>
   <Reveal className="feature-panel relative mt-5 overflow-hidden rounded-[2rem] p-7 text-white shadow-lift sm:p-9"><div aria-hidden className="grid-fade absolute inset-0"/><div className="relative">
    <Badge tone="neutral" className="bg-white/15 text-white">Candidate · DISC questionnaire</Badge>
    <h1 className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl">Show us how you work.</h1>
    <p className="mt-3 max-w-xl text-sm leading-7 text-white/80">Complete all 28 groups in WeHire. DISC stays separate from job matching.</p>
   </div></Reveal>
   {error&&<Alert className="mt-5">{error}</Alert>}
   {loading?<div role="status" className="flex items-center gap-3 py-14 text-sm text-slate-500"><Spinner/>Loading your applications…</div>
    :!contexts.length?<section className={cn(cardClass,"mt-6 p-8 text-center")}><h2 className="text-lg font-semibold">Apply to a vacancy first</h2><p className="mt-2 text-sm text-slate-500">Your questionnaire response belongs to an application.</p><Link href="/candidate/vacancies" className={buttonClass({className:"mt-5"})}>Explore vacancies</Link></section>
    :<div className="mt-6 space-y-5">
     {contexts.length>1&&<label className="block text-sm font-medium">Application for your DISC response<select aria-label="DISC application" disabled={dirty} className={cn(inputClass,"mt-2 h-12")} value={application} onChange={event=>setApplication(event.target.value)}>{contexts.map(row=><option key={row.application_id} value={row.application_id}>{row.role_title} · Application {row.application_id}</option>)}</select></label>}
     {application&&<><ApplicationCompletion key={`completion-${application}`} applicationId={Number(application)} submitted={submittedApplication===Number(application)} onSubmissionChecked={clearSubmission} current="disc" roleTitle={selected?.role_title}/>
      <DiscQuestionnaire key={`disc-${application}`} applicationId={Number(application)} onPendingChange={setDirty} onComplete={()=>setSubmittedApplication(Number(application))}/></>}
    </div>}
  </main></div>;
}
