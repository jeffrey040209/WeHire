"use client";
import { PhoneLink } from "@/components/ui/phone-link";
import { EmailLink } from "@/components/ui/email-link";
import {useCallback,useEffect,useRef,useState,type ReactNode} from "react";
import {Check,ChevronLeft,ChevronRight,CircleCheck,CirclePause,CircleX,FileSearch,FilterX,Inbox,ClipboardCheck,Mail,MessageSquareText,Pause,Search,X} from "lucide-react";
import { SectionHeading, type HeadingTone } from "@/components/ui/section-heading";
import {formatDate,formatDateTime} from "@/lib/datetime";
import {adminRequest as request} from "@/lib/admin-api";
import {Alert,Badge,Spinner} from "@/components/ui/feedback";
import {DecisionToast,type DecisionNotice,type DecisionOutcome} from "@/components/ui/decision-toast";
import {useConfirm} from "@/components/ui/dialog";
import {buttonClass,cardClass,cn,inputClass} from "@/components/ui/styles";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { RecordId } from "@/components/ui/record-id";
import { QualityCheck, type Quality } from "@/components/quality-check";
import {recommendationText, decisionTones, recommendationTones } from "@/components/ui/tones";
import { AssessmentResults } from "@/components/assessment-results";
import { AssessmentInviteLink } from "@/components/assessment-invite-link";
import { EligibilityReview } from "@/components/eligibility-review";
import { PipelineStatus } from "@/components/pipeline-status";
import { ResumeProof, ResumeTools, useApplicationResume, type ApplicationResume } from "@/components/application-resume";
import { MatchingPanel } from "@/components/matching-panel";
import { RubricScore, type ScoreCalculation } from "@/components/rubric-score";
import { AssessmentSheet } from "@/components/assessment-sheet";
import { useRevealAfterWait } from "@/components/ui/typing-reveal";
import { CandidatePhoto } from "@/components/ui/candidate-photo";

type Rec={id:number;job_id:number;screening_result_id:number;category:string;rationale:string;outdated:boolean;created_at:string;strengths:{title?:string|null;explanation:string;citations:{evidence_id:number;source_id:number;quote:string}[]}[];gaps:{criterion_id:number;significance:string;explanation:string}[]};
type Item={review_context:Record<string,unknown>;application_id:number;candidate_email:string;candidate_name?:string|null;candidate_phone?:string|null;is_external?:boolean;created_at:string;category:string|null;outdated:boolean;technical_issue:boolean;screening_result_id:number|null;calculation:ScoreCalculation|null;eligibility:{current:{state:string;notice:string;rules:{rule_id:number;name:string;state:string;reason:string}[]}};recommendation:Rec|null;recommendations:Rec[];sources:{source_id:number;location:string;text:string}[];jobs:{id:number;status:string;failure_reason:string|null;llm_usage:{reported_totals:{total_tokens:number|null}}}[];quality:Quality|null;quality_jobs:{id:number;status:string;failure_reason:string|null}[];decisions:{id:number;via_assistant?:boolean;actor_id:number;outcome:string;remark:string|null;created_at:string;inputs_changed:boolean}[]};
/** Name first: the candidate's account name, or the name read from an external resume; email as fallback. */
const displayName=(i:Pick<Item,"candidate_name"|"candidate_email">)=>i.candidate_name||i.candidate_email;
/** The email shown under the name, when there is a real one that differs from the displayed name. */
/** Phones are stored as +60 11-0000 0000; match them however the digits are typed (0110000, 11-0000...). */
const phoneMatches=(phone:string|null|undefined,needle:string)=>{if(!phone)return false;if(phone.toLowerCase().includes(needle))return true;const digits=needle.replace(/\D/g,"");if(digits.length<4||/[a-z@]/i.test(needle))return false;return phone.replace(/\D/g,"").includes(digits.startsWith("0")?digits.slice(1):digits);};
// External applications carry the email read from the resume; with none found, the "email" is the file label.
const secondaryEmail=(i:Pick<Item,"candidate_name"|"candidate_email">)=>i.candidate_name&&i.candidate_email!==i.candidate_name&&i.candidate_email.includes("@")?i.candidate_email:null;
const labels = Object.fromEntries(Object.entries(recommendationTones).map(([category, tone]) => [category, tone.label]));
const decisionFilters=[["all","All"],["unreviewed","Not reviewed"],["shortlist","Shortlisted"],["hold","On hold"],["reject","Rejected"]] as const;
const decisionNoun:Record<string,string>={unreviewed:"unreviewed",shortlist:"shortlisted",hold:"on-hold",reject:"rejected"};
const outcomeTone:Record<string,"success"|"warning"|"danger">={shortlist:"success",hold:"warning",reject:"danger"};
function matchesDecision(item:{decisions:{outcome:string}[]},filter:string){return filter==="all"||(filter==="unreviewed"?!item.decisions.length:item.decisions[0]?.outcome===filter);}
/** Decision tab in the list column: the count over a short label, the active one raised. */
function DecisionTab({active,count,onClick,children}:{active:boolean;count:number;onClick:()=>void;children:ReactNode}){return <button type="button" aria-pressed={active} onClick={onClick} className={cn("flex min-w-0 flex-col items-center rounded-xl py-1.5 transition",active?"bg-white text-slate-900 shadow-sm ring-1 ring-black/5 dark:bg-white/15 dark:text-white dark:ring-white/10":"text-slate-500 hover:text-slate-900 dark:hover:text-white")}><span className="text-[15px] font-semibold tabular-nums leading-5">{count}</span><span className="w-full truncate text-center text-[11px] leading-4 tracking-tight sm:text-[11.5px] sm:tracking-normal">{children}</span></button>;}
const tabLabel:Record<string,string>={unreviewed:"To review",hold:"On hold"};
/** Final screening score as a small pill; 80+ (out of 100) in green, under 40 in red. */
function ScorePill({calculation}:{calculation:ScoreCalculation|null}){if(calculation?.final_total==null)return null;const value=Number(calculation.final_total);return <span aria-label={`Score ${value} out of 100`} className={cn("inline-flex min-w-10 shrink-0 justify-center rounded-lg px-1.5 py-0.5 text-[13px] font-semibold tabular-nums",value>=80?"bg-[#d4f1c5] text-[#2c6420] dark:bg-[#4ade80]/15 dark:text-[#9be58a]":value<40?"bg-[#fde2e1] text-[#a3261f] dark:bg-[#f87171]/15 dark:text-[#fca5a5]":"bg-slate-100 text-slate-700 dark:bg-white/[0.07] dark:text-white/80")}>{value.toLocaleString("en-GB",{maximumFractionDigits:2})}</span>;}
const decisionLabel:Record<string,string>={shortlist:"Shortlist",hold:"Hold",reject:"Reject"};
const decisionConfirm:Record<DecisionOutcome,{verb:string;icon:ReactNode}>={shortlist:{verb:"Shortlist",icon:<CircleCheck/>},hold:{verb:"Put on hold",icon:<CirclePause/>},reject:{verb:"Reject",icon:<CircleX/>}};
const barChoice:Record<DecisionOutcome,{icon:ReactNode;on:string;soft:string}>={
 shortlist:{icon:<Check/>,on:"border-transparent bg-emerald-600 text-white",soft:"hover:bg-emerald-50 hover:text-emerald-700 dark:hover:bg-emerald-400/10 dark:hover:text-emerald-300"},
 hold:{icon:<Pause/>,on:"border-transparent bg-amber-500 text-white",soft:"hover:bg-amber-50 hover:text-amber-800 dark:hover:bg-amber-400/10 dark:hover:text-amber-300"},
 reject:{icon:<X/>,on:"border-transparent bg-red-600 text-white",soft:"hover:bg-red-50 hover:text-red-700 dark:hover:bg-red-400/10 dark:hover:text-red-300"}};
const jobTone:Record<string,"brand"|"success"|"danger"|"neutral">={queued:"brand",running:"brand",succeeded:"success",failed:"danger"};
const ruleTone:Record<string,"success"|"warning"|"neutral">={met:"success",not_met:"warning",unknown:"neutral"};
const eligibilityHeadingTone:Record<string,HeadingTone>={met:"success",not_met:"warning",unknown:"warning",no_mandatory_checks:"neutral"};
function humanise(value:string){const text=value.replaceAll("_"," ");return text.charAt(0).toUpperCase()+text.slice(1);}
function Group({title,status,tone,children}:{title:string;status?:ReactNode;tone?:HeadingTone;children:ReactNode}){return <div className="space-y-4 pt-2"><SectionHeading title={title} status={status} tone={tone}/>{children}</div>;}
/** Holds one application's resume state; keyed by application so another candidate never shows stale files. */
function ResumeScope({applicationId,canExtract,children}:{applicationId:number;canExtract:boolean;children:(resume:ApplicationResume)=>ReactNode}){return <>{children(useApplicationResume(applicationId,canExtract))}</>;}

/**
 * The one list of applications for a vacancy and the review of the selected one. The review reads top to
 * bottom: score, recommendation sheet, eligibility, quality check, proof, assessments, decision, then tools.
 */
export function ReviewQueue({vacancy,refreshSignal=0,initialCategory="all",initialDecision="all",initialApplication=null}:{vacancy:{id:number;status:string};refreshSignal?:number;initialCategory?:string;initialDecision?:string;initialApplication?:number|null}) {
 const vacancyId=vacancy.id,canExtract=vacancy.status==="approved";
 const [data,setData]=useState<{items:Item[];total:number;limit:number;offset:number;counts:Record<string,number>}|null>(null),[error,setError]=useState(""),[category,setCategory]=useState(Object.hasOwn(labels,initialCategory)?initialCategory:"all"),[decision,setDecision]=useState(initialDecision==="not_reviewed"||initialDecision==="unreviewed"?"unreviewed":["shortlist","hold","reject"].includes(initialDecision)?initialDecision:"all"),[selected,setSelected]=useState<number|null>(initialApplication),[offset,setOffset]=useState(0),[refresh,setRefresh]=useState(0),[busy,setBusy]=useState(false),[remark,setRemark]=useState(""),[noteOpen,setNoteOpen]=useState(false),[outcome,setOutcome]=useState<""|DecisionOutcome>(""),[query,setQuery]=useState("");
 const [confirm,confirmDialog]=useConfirm();const [notice,setNotice]=useState<DecisionNotice|null>(null);const dismissNotice=useCallback(()=>setNotice(null),[]);const noticeId=useRef(0);const keys=useRef<Record<string,string>>({});const mounted=useRef(true);
 useEffect(()=>{mounted.current=true;return()=>{mounted.current=false;};},[]);
 // Opened from a dashboard link: filters are applied on the loaded page, so load a larger page and bring the queue into view.
 const linked=initialCategory!=="all"||initialDecision!=="all"||initialApplication!==null,size=linked?100:25;
 const section=useRef<HTMLElement>(null),detail=useRef<HTMLElement>(null),scrolled=useRef(false);
 useEffect(()=>{let stopped=false;let timer:ReturnType<typeof setTimeout>;async function load(){try{const r=await request<typeof data>(`/staff/vacancies/${vacancyId}/review-queue?limit=${size}&offset=${offset}`);if(stopped)return;setData(r);setError("");timer=setTimeout(load,5000);}catch(e){if(!stopped)setError((e as Error).message);}}void load();return()=>{stopped=true;clearTimeout(timer);};},[vacancyId,refresh,offset,size,refreshSignal]);
 // Opened from a link to one application (e.g. the assistant) that is not on the first page: find its page once.
 const wanted=useRef(initialApplication);const [missing,setMissing]=useState(false);
 const loadedOffset=data?.offset,loadedTotal=data?.total,hasWanted=initialApplication!==null&&!!data?.items.some(i=>i.application_id===initialApplication);
 useEffect(()=>{
  const target=wanted.current;if(target===null||loadedTotal===undefined)return;
  if(hasWanted){wanted.current=null;return;}
  let cancelled=false;
  (async()=>{for(let start=0;start<loadedTotal;start+=100){
   const page=await request<{items:{application_id:number}[]}>(`/staff/vacancies/${vacancyId}/applications?limit=100&offset=${start}`);if(cancelled)return;
   const index=page.items.findIndex(i=>i.application_id===target);
   if(index>=0){const next=Math.floor((start+index)/size)*size;if(next===loadedOffset)wanted.current=null;else setOffset(next);return;}
  }wanted.current=null;setMissing(true);setSelected(current=>current===target?null:current);})().catch(()=>{wanted.current=null;});
  return()=>{cancelled=true;};
 },[vacancyId,size,loadedOffset,loadedTotal,hasWanted]);
 const items=data?.items??[];const inCategory=items.filter(i=>category==="all"||i.category===category);const needle=query.trim().toLowerCase();const visible=inCategory.filter(i=>matchesDecision(i,decision)&&(!needle||i.candidate_email.toLowerCase().includes(needle)||(i.candidate_name??"").toLowerCase().includes(needle)||phoneMatches(i.candidate_phone,needle)||String(i.application_id).includes(needle)));const filtered=category!=="all"||decision!=="all"||!!needle;
 // With nothing chosen (or after a page change) the first listed application opens, so the review pane is never empty.
 const current=selected===null?visible[0]:data?.items.find(i=>i.application_id===selected);
 const [assessments,setAssessments]=useState<{app:number;done:number;total:number}|null>(null);
 const recommendationWaiting = !!current?.jobs.some(job => ["queued", "running"].includes(job.status));
 const revealRecommendation = useRevealAfterWait(current?.application_id, recommendationWaiting, current?.recommendation?.id);
 const visibleGaps = (current?.recommendation?.gaps ?? []).filter(gap => gap.significance === "significant" || gap.significance === "moderate");
 useEffect(()=>{if(!linked||!data||scrolled.current||wanted.current!==null)return;scrolled.current=true;
  const target=initialApplication!==null&&current?.application_id===initialApplication?detail.current:section.current;
  target?.scrollIntoView({behavior:"smooth",block:"start"});},[linked,data,current,initialApplication]);
 const screeningInProgress=current?.category==="screening_in_progress";
 const emphasisHighlights = [
   ...(current?.calculation?.criteria ?? []).map(criterion => criterion.name),
   ...(current?.eligibility.current.rules ?? []).map(rule => rule.name),
   ...(current?.category ? [labels[current.category]] : []),
 ];
 const criterionNames:Record<number,string>=Object.fromEntries((current?.calculation?.criteria??[]).map(c=>[c.criterion_id,c.name]));
 const position=current?visible.findIndex(i=>i.application_id===current.application_id):-1;
 function choose(id:number,scroll=false){setSelected(id);setRemark("");setOutcome("");setNoteOpen(false);if(scroll)requestAnimationFrame(()=>detail.current?.scrollIntoView({behavior:"smooth",block:"start"}));}
 async function act(kind:"recommend"|"decide",decision?:{outcome:DecisionOutcome;remark:string|null;payload:Record<string,unknown>}) {if(!current||busy||(kind==="decide"&&!decision))return;const payload=kind==="recommend"?{screening_result_id:current.screening_result_id}:decision!.payload;const target=`${current.application_id}:${kind}:${JSON.stringify(payload)}`;keys.current[target]??=crypto.randomUUID();setBusy(true);setError("");try{await request(`/staff/applications/${current.application_id}/${kind==="recommend"?"recommendation-jobs":"decisions"}`,"POST",payload,{"Idempotency-Key":keys.current[target]});if(!mounted.current)return;delete keys.current[target];if(kind==="decide"&&decision){setRemark("");setOutcome("");setNoteOpen(false);setNotice({id:++noticeId.current,outcome:decision.outcome,candidate:displayName(current),remark:decision.remark});}setRefresh(n=>n+1);}catch(e){if(mounted.current)setError((e as Error).message);}finally{if(mounted.current)setBusy(false);}}
 /** Save: snapshot exactly what the reviewer sees, then ask them to confirm it in a centred dialog. */
 async function decide(){if(!current||busy||!outcome)return;
  const chosen=outcome,note=remark.trim()||null,candidate=displayName(current);
  const payload={review_context:current.review_context,recommendation_id:current.outdated?null:current.recommendation?.id??null,outcome:chosen,remark:note,confirmed:true};
  const ok=await confirm({title:`${decisionConfirm[chosen].verb} ${candidate}?`,message:`Please confirm carefully: you have reviewed the current evidence, eligibility and any warnings for this application. The decision is recorded under your name${note?" with your remark":""}; the candidate is not notified.`,confirmLabel:`Confirm ${decisionLabel[chosen].toLowerCase()}`,tone:chosen==="reject"?"danger":"default",icon:decisionConfirm[chosen].icon});
  if(ok)await act("decide",{outcome:chosen,remark:note,payload});}
 const latestDecision=current?.decisions[0]?.outcome;
 // Deciding needs a current recommendation, unless processing failed technically.
 const decisionBlocked=!!current&&!current.technical_issue&&(current.outdated||!current.recommendation);
 const recommendAction=current&&<div className="space-y-2"><div className="flex flex-wrap items-center gap-3"><button disabled={busy||screeningInProgress||!current.screening_result_id||current.jobs.some(j=>["queued","running"].includes(j.status))} onClick={()=>void act("recommend")} className={buttonClass({size:"sm"})}><ClipboardCheck aria-hidden/>Request recommendation</button>{current.jobs[0]&&(!screeningInProgress||current.jobs[0].status!=="failed")&&<span role="status" className="flex flex-wrap items-center gap-2 text-xs text-slate-500"><Badge tone={jobTone[current.jobs[0].status]??"neutral"} dot>{current.jobs[0].status}</Badge>{current.jobs[0].status==="failed"&&current.jobs[0].failure_reason}</span>}</div>
  {current.jobs.length>1&&<details className="group"><summary className="inline-flex cursor-pointer list-none items-center gap-1 text-xs font-medium text-slate-500 hover:text-brand-600 [&::-webkit-details-marker]:hidden"><ChevronRight aria-hidden className="size-3.5 transition-transform group-open:rotate-90"/>Earlier requests ({current.jobs.length-1})</summary><ul className="mt-2 space-y-1.5 pl-5 text-xs text-slate-500">{current.jobs.slice(1,5).map(j=><li key={j.id}>{j.status}{j.failure_reason?` · ${j.failure_reason}`:""}</li>)}</ul></details>}</div>;
 return <>
 {missing&&initialApplication!==null&&<div className="mt-6"><Alert tone="warning" action={<button type="button" onClick={()=>setMissing(false)} className="shrink-0 underline">Dismiss</button>}>Application {initialApplication} is not in this vacancy&apos;s review list, so another application is shown. It may have been archived.</Alert></div>}
 {/* Split inbox: the list stays beside the open review (stacked below xl). */}
 <div className="mt-6 grid gap-5 xl:grid-cols-[26.5rem_minmax(0,1fr)] xl:items-start">
 <section ref={section} aria-label="Applications" className={cn(cardClass,"flex min-w-0 scroll-mt-24 flex-col overflow-hidden xl:sticky xl:top-24 xl:max-h-[calc(100dvh-7.5rem)]")}>
  <div className="space-y-3 border-b border-slate-200/70 p-4 dark:border-white/10">
   <div className="flex items-baseline justify-between gap-3"><h2 className="text-base font-semibold">Applications</h2>{data&&<span className="text-xs tabular-nums text-slate-500">{data.total} in total</span>}</div>
   <label className="relative block"><span className="sr-only">Search applications</span><Search aria-hidden className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-400"/><input type="search" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Search email or application ID" className={cn(inputClass,"h-10 rounded-full pl-10 text-sm")}/></label>
   <label className="block"><span className="sr-only">AI recommendation</span><select value={category} onChange={e=>setCategory(e.target.value)} className={cn(inputClass,"h-10 rounded-full text-sm")}><option value="all">All recommendations ({items.length})</option>{Object.entries(labels).map(([value,label])=><option key={value} value={value}>{label} ({data?.counts[value]??0})</option>)}</select></label>
   <div role="group" aria-label="Decision" className="grid grid-cols-5 gap-0.5 rounded-2xl bg-slate-100 p-1 ring-1 ring-inset ring-slate-200/60 dark:bg-white/[0.05] dark:ring-white/10">{decisionFilters.map(([value,label])=><DecisionTab key={value} active={decision===value} count={inCategory.filter(i=>matchesDecision(i,value)).length} onClick={()=>setDecision(value)}>{tabLabel[value]??label}</DecisionTab>)}</div>
  </div>
  {error&&<div className="p-4"><Alert>{error}</Alert></div>}
  {!data&&!error&&<p role="status" className="flex items-center gap-2 p-5 text-sm text-slate-500"><Spinner/>Loading applications…</p>}
  {data&&!visible.length?<div className="px-6 py-10 text-center"><span className="mx-auto grid size-11 place-items-center rounded-2xl bg-brand-50 text-brand-500"><Inbox aria-hidden className="size-5"/></span><p className="mt-4 text-sm font-semibold">{!items.length?"No applications on this page":needle?"No matching applications":`No ${decision==="all"?"":decisionNoun[decision]+" "}applications${category==="all"?"":` in ${labels[category]}`}`}</p><p className="mx-auto mt-1 max-w-xs text-xs leading-5 text-slate-500">{!items.length?"Applications appear here once candidates submit resumes for this vacancy.":"Nothing on this page matches. Try another filter or clear them."}</p>{filtered&&items.length>0&&<button type="button" onClick={()=>{setCategory("all");setDecision("all");setQuery("");}} className={buttonClass({variant:"secondary",size:"sm",className:"mt-4"})}><FilterX aria-hidden/>Clear filters</button>}</div>
  :<ul className="max-h-[32rem] min-h-0 xl:max-h-none flex-1 divide-y divide-slate-200/70 overflow-y-auto overscroll-contain dark:divide-white/[0.06]">{visible.map(i=>{const latest=i.decisions[0]?.outcome;const tone=decisionTones[latest??"not_reviewed"];const active=i.application_id===current?.application_id;return <li key={i.application_id}><button type="button" aria-pressed={active} onClick={()=>choose(i.application_id,true)} className={cn("relative flex w-full items-center gap-3 px-4 py-3 text-left transition-colors",active?"bg-brand-500/[0.08] dark:bg-white/[0.06]":"hover:bg-slate-50 dark:hover:bg-white/[0.03]")}>
   {active&&<span aria-hidden className="absolute inset-y-2 left-0 w-1 rounded-r-full bg-brand-500"/>}
   <CandidatePhoto applicationId={i.application_id} email={displayName(i)} size="md"/>
   <span className="min-w-0 flex-1"><span className="flex items-center gap-2"><span className="min-w-0 flex-1 truncate text-sm font-semibold text-slate-900">{displayName(i)}</span><ScorePill calculation={i.calculation}/></span>{secondaryEmail(i)&&<span className="block truncate text-xs text-slate-500">{secondaryEmail(i)}</span>}
    <span className="mt-0.5 flex items-center gap-1.5 truncate text-xs text-slate-600"><span aria-hidden className="size-1.5 shrink-0 rounded-full" style={{background:tone?.color}}/>{tone?.label??humanise(latest??"")}<span className="text-slate-300 dark:text-white/20">·</span><span className={cn("truncate font-medium",recommendationText[i.category??""]??"font-normal text-slate-500")}>{i.category?labels[i.category]:"No recommendation yet"}</span></span>
    <span className="mt-0.5 block truncate text-[12px] text-slate-400">Application {i.application_id} · {formatDate(i.created_at)}{i.is_external&&" · External"}</span></span>
  </button></li>;})}</ul>}
  {data&&data.total>data.limit&&<div className="flex items-center justify-between gap-2 border-t border-slate-200/70 px-4 py-2.5 text-xs text-slate-500 dark:border-white/10"><span className="tabular-nums">{offset+1}–{Math.min(offset+data.limit,data.total)} of {data.total}</span><div className="flex gap-1"><button type="button" aria-label="Previous page" className={buttonClass({variant:"secondary",size:"sm"})} disabled={offset===0} onClick={()=>{setSelected(null);setOffset(Math.max(0,offset-size));}}><ChevronLeft data-button-icon aria-hidden/></button><button type="button" aria-label="Next page" className={buttonClass({variant:"secondary",size:"sm"})} disabled={offset+data.limit>=data.total} onClick={()=>{setSelected(null);setOffset(offset+size);}}><ChevronRight data-button-icon aria-hidden/></button></div></div>}
 </section>
 <div className="min-w-0">
 {current?<ResumeScope key={current.application_id} applicationId={current.application_id} canExtract={canExtract}>{resume=><section ref={detail} aria-label="Application review" className={cn(cardClass,"min-w-0 scroll-mt-24 space-y-6 p-5 sm:p-7")}>
 {/* 1. Who, where they stand, and moving through the filtered list without scrolling back up. */}
 <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><p className="text-xs text-slate-400"><span className="font-mono">Application {current.application_id}</span> · {formatDateTime(current.created_at)}</p><div className="mt-3 flex min-w-0 items-center gap-4"><CandidatePhoto applicationId={current.application_id} email={displayName(current)} size="xl" className="shadow-[0_6px_18px_-8px_rgb(76_29_149/0.35)]" /><div className="min-w-0"><h3 className="break-words text-lg font-semibold">{displayName(current)}</h3>{(secondaryEmail(current)||current.candidate_phone)&&<p className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-sm text-slate-500">{secondaryEmail(current)&&<EmailLink email={secondaryEmail(current)!} className="inline-flex min-w-0 items-center gap-1.5 break-all"><Mail aria-hidden className="size-3.5 shrink-0"/>{secondaryEmail(current)}</EmailLink>}{current.candidate_phone&&<PhoneLink phone={current.candidate_phone} icon/>}</p>}<div className="mt-2.5 flex flex-wrap gap-1.5">{current.category?<Badge tone={recommendationTones[current.category]?.badge??"neutral"}>{labels[current.category]}</Badge>:<Badge>Awaiting recommendation</Badge>}<Badge tone={latestDecision?outcomeTone[latestDecision]??"neutral":"neutral"} dot>{latestDecision?decisionNoun[latestDecision]??latestDecision:"Not reviewed"}</Badge>{current.is_external&&<Badge tone="neutral">External screening</Badge>}</div></div></div></div>
  {position>=0&&visible.length>1&&<nav aria-label="Move between applications" className="flex items-center gap-1"><button type="button" aria-label="Previous application" disabled={position===0} onClick={()=>choose(visible[position-1].application_id,true)} className={buttonClass({variant:"secondary",size:"sm"})}><ChevronLeft data-button-icon aria-hidden/>Previous</button><span className="px-2 text-xs tabular-nums text-slate-500">{position+1} of {visible.length}</span><button type="button" aria-label="Next application" disabled={position===visible.length-1} onClick={()=>choose(visible[position+1].application_id,true)} className={buttonClass({variant:"secondary",size:"sm"})}>Next<ChevronRight data-button-icon aria-hidden/></button></nav>}</div>
 <div className="empty:hidden [&>section]:my-0"><PipelineStatus key={`run-${current.application_id}`} vacancyId={vacancyId} applicationId={current.application_id}/></div>
 {/* 2. Anything that changes how far the results below can be trusted. */}
 {screeningInProgress&&<div role="status" className="flex items-center gap-2 rounded-2xl border border-brand-100 bg-brand-50/50 px-4 py-3 text-sm text-slate-700"><Spinner/>Results will appear here when screening finishes.</div>}
 {!screeningInProgress&&current.technical_issue&&<Alert tone="warning">Processing or source freshness needs attention. This is not a judgement of candidate suitability.</Alert>}{!screeningInProgress&&current.outdated&&<Alert tone="warning">Recommendation inputs changed. Request a current recommendation before using it for a decision. A technical issue can be reviewed separately.</Alert>}
 {/* 3. Verdict: the score, each criterion's rating and, one click away, how each was scored. */}
 {(current.calculation||resume.run)&&<RubricScore calculation={current.calculation} gaps={Object.fromEntries(visibleGaps.map(g=>[g.criterion_id,g.significance]))}>{resume.document&&resume.run?<MatchingPanel key={`${resume.document.id}:${resume.run.id}`} applicationId={current.application_id} documentId={resume.document.id} extractionId={resume.run.id} enabled={canExtract&&!resume.superseded}/>:<p className="text-sm text-slate-500">{resume.loading||resume.filesLoading?"Loading scoring detail…":"There is no saved evidence for the latest resume, so scoring detail is unavailable. Run evidence extraction from Tools below."}</p>}</RubricScore>}
 {/* 4. The AI recommendation as an assessment sheet: category, counts, reasoning, then gap and strength rows. */}
 {current.recommendation?<AssessmentSheet category={labels[current.recommendation.category]??humanise(current.recommendation.category)} rationale={current.recommendation.rationale} strengths={current.recommendation.strengths} gaps={visibleGaps} criterionNames={criterionNames} sources={current.sources} eligibility={current.eligibility.current.state} highlights={emphasisHighlights} reveal={revealRecommendation} revealKey={current.recommendation.id}/>
  :!screeningInProgress&&<div className="space-y-3 rounded-2xl border border-dashed border-slate-200 bg-white/40 p-5"><div><p className="font-semibold">No recommendation yet</p><p className="mt-1 text-sm text-slate-500">Request one when the screening result is ready. The decision bar unlocks once a recommendation exists.</p></div>{recommendAction}</div>}
 {/* 5. Mandatory eligibility rules and the candidate's answers; external screening has neither, and the sheet's count line already says so. */}
 {(!current.is_external||current.eligibility.current.rules.length>0)&&<div className="space-y-4 pt-2"><SectionHeading title="Mandatory eligibility" status={`${humanise(current.eligibility.current.state)}, separate from points`} tone={eligibilityHeadingTone[current.eligibility.current.state]??"neutral"}/><div className="rounded-2xl border border-slate-200/70 bg-white/50 p-4">{current.eligibility.current.rules.length>0&&<ul className="-my-2.5 divide-y divide-slate-200/70">{current.eligibility.current.rules.map(rule=><li key={rule.rule_id} className="flex flex-wrap items-start justify-between gap-2 py-2.5 text-sm"><div className="min-w-0"><p className="font-medium">{rule.name}</p><p className="mt-0.5 text-xs leading-5 text-slate-500">{humanise(rule.reason)}</p></div><Badge tone={ruleTone[rule.state]??"neutral"}>{humanise(rule.state)}</Badge></li>)}</ul>}
  {current.is_external?<p className={cn("text-xs leading-5 text-slate-500",current.eligibility.current.rules.length>0&&"mt-5 border-t border-slate-200/70 pt-3")}>External resume screening · Mandatory eligibility questions, DISC and IQ are not required.</p>
  :<details className={cn("group",current.eligibility.current.rules.length>0&&"mt-5 border-t border-slate-200/70 pt-3")}><summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-brand-600 [&::-webkit-details-marker]:hidden"><ChevronRight aria-hidden className="size-4 transition-transform group-open:rotate-90"/>Candidate answers and history</summary><div className="mt-3"><EligibilityReview embedded applicationId={current.application_id}/></div></details>}</div></div>}
 {/* 6. Quality check of the recommendation. */}
 {current.recommendation&&<QualityCheck applicationId={current.application_id} recommendationId={current.recommendation.id} canRun={!screeningInProgress&&!current.outdated&&!current.technical_issue&&current.recommendation.category!=="processing_issue"} quality={current.quality} jobs={current.quality_jobs} criteria={criterionNames} rules={Object.fromEntries(current.eligibility.current.rules.map(r=>[r.rule_id,r.name]))} sources={current.sources} onQueued={()=>setRefresh(n=>n+1)}/>}
 {/* 7. Proof: the resume and its extracted evidence. */}
 <Group title="Resume and evidence" status={resume.document?`Version ${resume.document.version}`:resume.filesLoading?undefined:"No resume yet"}><ResumeProof resume={resume}/></Group>
 {/* 8. Assessments. */}
 <Group title="Assessments" status={assessments?.app===current.application_id?`${assessments.done} of ${assessments.total} completed`:undefined} tone={assessments?.app===current.application_id&&assessments.done===assessments.total?"success":"neutral"}>
  {current.is_external&&<div className="mb-4"><AssessmentInviteLink key={current.application_id} applicationId={current.application_id}/></div>}
  <AssessmentResults key={current.application_id} applicationId={current.application_id} onSummary={(done,total)=>setAssessments({app:current.application_id,done,total})}/>
 </Group>
 <div className="space-y-6 pt-2">
 <div className="space-y-4"><SectionHeading title="Decision history" status={current.decisions.length?`${current.decisions.length} ${current.decisions.length===1?"decision":"decisions"}`:"None yet"}/>{current.decisions.length?<ol className="space-y-2.5">{current.decisions.map(d=><li key={d.id} className="rounded-2xl border border-slate-200/70 bg-white/40 p-4"><div className="flex flex-wrap items-center gap-2 text-xs text-slate-500"><Badge tone={outcomeTone[d.outcome]??"neutral"} dot>{decisionLabel[d.outcome]??d.outcome}</Badge><span>User {d.actor_id}</span><span>·</span><span>{formatDateTime(d.created_at)}</span>{d.via_assistant&&<span className="rounded-full bg-brand-50 px-2 py-0.5 font-medium text-brand-700 ring-1 ring-inset ring-brand-100">Confirmed in assistant</span>}{d.inputs_changed&&<Badge tone="warning">Inputs changed since review</Badge>}</div>{d.remark&&<p className="mt-2.5 whitespace-pre-wrap text-sm leading-6 text-slate-700"><span className="font-medium">Remark:</span> {d.remark}</p>}</li>)}</ol>:<p className="text-sm text-slate-500">No decision recorded yet.</p>}</div></div>
 {/* 10. Tools: re-running AI steps and refreshing, kept out of the reading path. */}
 <Group title="Tools">
  {(current.recommendation||current.recommendations.length>0)&&<div className="space-y-3 rounded-2xl border border-slate-200/70 bg-white/40 p-4 sm:p-5"><div><p className="flex items-center gap-2 text-sm font-semibold"><ClipboardCheck aria-hidden className="size-4 text-brand-600"/>AI recommendation</p><p className="mt-1 text-xs leading-5 text-slate-500">Request a fresh recommendation from the current screening result, for example after inputs changed.</p></div>
   {current.recommendation&&recommendAction}
   {current.recommendations.length>0&&<details className="group"><summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-xs font-medium text-slate-500 hover:text-brand-600 [&::-webkit-details-marker]:hidden"><ChevronRight aria-hidden className="size-3.5 transition-transform group-open:rotate-90"/>Recommendation history ({current.recommendations.length})</summary><ul className="mt-3 space-y-2.5">{current.recommendations.map(r=><li key={r.id} className="rounded-xl bg-slate-50/80 p-3 text-sm"><div className="flex flex-wrap items-center gap-2 text-xs text-slate-500"><RecordId value={r.id} /><Badge tone={recommendationTones[r.category]?.badge??"neutral"}>{labels[r.category]}</Badge><span>{formatDateTime(r.created_at)}</span><Badge tone={r.outdated?"warning":"success"}>{r.outdated?"Outdated":"Current inputs"}</Badge></div><p className="mt-2 leading-6 text-slate-600"><EmphasizedText text={r.rationale} highlights={[labels[r.category]]}/></p></li>)}</ul></details>}</div>}
  <ResumeTools resume={resume}/>
 </Group>
 {/* 9. The human decision: pinned to the bottom of the screen while the review scrolls, so it is always one click away. */}
 <div className="sticky bottom-4 z-20 rounded-[2.4rem] border border-slate-200/80 bg-white/90 p-3.5 shadow-[0_16px_40px_-16px_rgb(28_23_29/0.35)] backdrop-blur-xl dark:border-white/10 dark:bg-[#26222a]/95">
  {noteOpen&&<input aria-label="Decision remark" autoFocus value={remark} maxLength={4000} onChange={e=>setRemark(e.target.value)} placeholder="Remark for your team (optional). The candidate is not notified." className="mb-3 h-10 w-full rounded-full bg-slate-100 px-4 text-sm outline-none placeholder:text-slate-400 focus-visible:ring-2 focus-visible:ring-brand-300 dark:bg-white/[0.06]"/>}
  {decisionBlocked&&<p className="px-3 pb-2.5 pt-0.5 text-xs text-slate-500">{current.outdated?"Inputs changed. Request a fresh recommendation before deciding.":"A decision can be saved once a recommendation exists."}</p>}
  <div className="flex items-center gap-2.5">
   <div role="radiogroup" aria-label="Outcome" className="flex min-w-0 flex-1 gap-2.5">{(["shortlist","hold","reject"] as const).map(v=><button key={v} type="button" role="radio" aria-checked={outcome===v} aria-label={decisionLabel[v]} disabled={decisionBlocked} onClick={()=>setOutcome(outcome===v?"":v)} className={cn("inline-flex h-10 min-w-0 flex-1 items-center justify-center gap-1.5 rounded-full border text-sm font-medium transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:pointer-events-none disabled:opacity-45 [&_svg]:size-4 [&_svg]:shrink-0",outcome===v?barChoice[v].on:cn("border-slate-200 text-slate-600 dark:border-white/10 dark:text-white/70",barChoice[v].soft))}>{barChoice[v].icon}<span className="hidden truncate sm:inline">{decisionLabel[v]}</span></button>)}</div>
   <button type="button" aria-label={noteOpen?"Hide remark":remark?"Edit remark":"Add remark"} aria-expanded={noteOpen} onClick={()=>setNoteOpen(o=>!o)} className={cn("relative grid size-10 shrink-0 place-items-center rounded-full text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:hover:bg-white/10 dark:hover:text-white [&_svg]:size-[18px]",noteOpen&&"bg-slate-100 text-slate-900 dark:bg-white/10 dark:text-white")}><MessageSquareText aria-hidden/>{remark.trim()&&!noteOpen&&<span aria-hidden className="absolute right-2 top-2 size-2 rounded-full bg-brand-500 ring-2 ring-white dark:ring-[#26222a]"/>}</button>
   <button type="button" disabled={busy||!outcome||decisionBlocked} title={!outcome&&!decisionBlocked?"Choose Shortlist, Hold or Reject first":undefined} onClick={()=>void decide()} className="inline-flex h-10 shrink-0 items-center gap-2 rounded-full bg-[#1c171d] px-5 text-sm font-semibold text-white transition hover:bg-black focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:opacity-40 dark:bg-white dark:text-[#1c171d] dark:hover:bg-white/90">{busy&&<Spinner/>}<span>Save<span className="hidden sm:inline"> decision</span></span></button>
  </div>
 </div>
 </section>}</ResumeScope>
 :data&&visible.length>0&&<section className={cn(cardClass,"p-10 text-center sm:py-16")}><FileSearch aria-hidden className="mx-auto size-12 text-brand-300"/><h2 className="mt-5 text-lg font-semibold">Select an application</h2><p className="mx-auto mt-2 max-w-sm text-sm leading-7 text-slate-500">Choose a candidate from the list to see the recommendation, evidence, assessments and decision in one place.</p></section>}
 </div>
 </div>
 {confirmDialog}
 <DecisionToast notice={notice} onDismiss={dismissNotice}/>
 </>;
}
