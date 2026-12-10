"use client";
import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import { adminRequest as request } from "@/lib/admin-api";
import { API_URL } from "@/lib/api";
import { Brain, Check, CircleAlert, FileText, Files, Fingerprint, ImageOff, LoaderCircle, RefreshCw } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { FileCard } from "@/components/ui/file-card";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { buttonClass, cn, inputClass } from "@/components/ui/styles";

const STATUS_TONE:Record<string,"success"|"danger"|"info"|"warning"|"neutral">={succeeded:"success",completed:"success",failed:"danger",queued:"info",running:"info",needs_review:"warning"};
const words=(value?:string|null)=>value?value.replaceAll("_"," "):"";

type Explanation={summary_sentences:string[];highlights:string[];limitations:string[]};
type Submission={interpretation_history?:{job_id:number;status:string;explanation:Explanation|null}[];report_status?:string;id:number;kind:"disc"|"iq";version:number;provider:string;status:string;failure_reason:string|null;images:{id:number;position:number;original_filename:string}[];extracted?:{status:string;fields:{label:string;value:string;image:number;quote:string}[]};explanation?:Explanation};
type Data={completion?:{complete:boolean;missing:string[];received?:Record<string,boolean>;processing?:Record<string,string>};items:Submission[];resumes?:{id:number;original_filename:string;version:number;file_type?:string;size_bytes?:number;created_at?:string}[]};

function BoldSummary({value}:{value:Explanation}){
 const highlights=[...new Set(value.highlights)].sort((a,b)=>b.length-a.length);
 function parts(text:string){
  const nodes=[];let rest=text;let key=0;
  while(rest){let best=-1;let match="";for(const h of highlights){const at=rest.indexOf(h);if(at>=0&&(best<0||at<best)){best=at;match=h;}}
   if(best<0){nodes.push(rest);break;}nodes.push(rest.slice(0,best));nodes.push(<strong key={key++} className="font-semibold text-slate-900">{match}</strong>);rest=rest.slice(best+match.length);
  }return nodes;
 }
 return <p className="break-words text-sm leading-7 text-slate-600">{parts(value.summary_sentences.join(" "))}</p>;
}

type Artifact="resume"|"disc"|"iq";

export function AssessmentResults({applicationId,mode="staff",kind,focus}:{applicationId:number;mode?:"staff"|"admin"|"candidate";kind?:"disc"|"iq";focus?:Artifact}){
 const [data,setData]=useState<Data|null>(null),[error,setError]=useState("");
 const [selected,setSelected]=useState<Record<string,number>>({}),[busy,setBusy]=useState(false);
 const key=useRef<string|null>(null);
 const base=`${mode==="candidate"?"":`/${mode}`}/applications/${applicationId}`;
 const load=useCallback(async()=>{try{setData(await request<Data>(`${base}/assessments`));setError("");}catch(e){setError((e as Error).message);}},[base]);
 useEffect(()=>{const timer=setTimeout(()=>void load(),0);return()=>clearTimeout(timer);},[load]);
 const pending=data?.items.some(item=>["queued","running"].includes(item.status));
 const root=useRef<HTMLElement>(null),focused=useRef(false);
 // Opened from a specific file chip: bring that file's section into view once, with a brief highlight.
 useEffect(()=>{
  if(!data||!focus||focused.current)return;
  const target=root.current?.querySelector<HTMLElement>(`[data-artifact="${focus}"]`);if(!target)return;
  focused.current=true;target.scrollIntoView({block:"start",behavior:"smooth"});
  target.classList.add("artifact-focus");const timer=setTimeout(()=>target.classList.remove("artifact-focus"),1600);
  return()=>clearTimeout(timer);
 },[data,focus]);
 useEffect(()=>{if(!pending)return;const timer=setInterval(()=>void load(),3000);return()=>clearInterval(timer);},[load,pending]);
 async function retry(id:number){setBusy(true);key.current??=crypto.randomUUID();try{await request(`${base}/assessments/${id}/interpret`,"POST",undefined,{"Idempotency-Key":key.current});key.current=null;await load();}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 return <section ref={root} aria-label="External assessment results" className="space-y-4">
  {error&&<Alert>{error}</Alert>}
  {data?.completion&&mode!=="candidate"&&<Alert tone={data.completion.complete&&!Object.values(data.completion.processing||{}).some(state=>state!=="succeeded")?"success":"info"}>{data.completion.complete?"All required files uploaded. See each assessment’s interpretation status below; upload receipt does not confirm successful processing.":`Application uploads incomplete: ${data.completion.missing.map(value=>value.toUpperCase()).join(", ")} required.`}</Alert>}
  {mode==="admin"&&<section data-artifact="resume" className="scroll-mt-2 rounded-2xl border border-slate-200/80 bg-white/60 p-4 sm:p-5"><div className="flex items-center gap-3"><span className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-500/10 text-brand-600"><FileText aria-hidden className="size-[18px]"/></span><h3 className="font-semibold">Resume</h3></div>
   {!data?<p role="status" className="mt-4 flex items-center gap-2 text-sm text-slate-500"><Spinner/>Loading…</p>:data.resumes?.length?<ul className="mt-4 space-y-2.5">{data.resumes.map((file,i)=><li key={file.id}><FileCard eyebrow={`${i===0?"Latest · ":""}Resume · v${file.version}`} filename={file.original_filename} fileType={file.file_type??file.original_filename.split(".").pop()??"file"} sizeBytes={file.size_bytes??0} detail={file.created_at} load={async signal=>{
     const response=await fetch(`${API_URL}${base}/resumes/${file.id}/download`,{credentials:"include",cache:"no-store",signal});
     if(!response.ok)throw new Error(response.status===401?"Please sign in again.":"This resume is no longer available to your account.");
     return response.blob();}}/></li>)}</ul>:<p className="mt-4 rounded-xl border border-dashed border-slate-200 bg-slate-50/60 px-4 py-5 text-center text-sm text-slate-500">No resume uploaded.</p>}
  </section>}
  {(["disc","iq"] as const).filter(type=>!kind||type===kind).map(type=>{
   const rows=data?.items.filter(item=>item.kind===type)||[];const item=rows.find(row=>row.id===selected[type])||rows[0];
   const Icon=type==="disc"?Fingerprint:Brain;const working=item&&["queued","running"].includes(item.status);
   return <section key={type} data-artifact={type} className="scroll-mt-2 rounded-2xl border border-slate-200/80 bg-white/60 p-4 sm:p-5"><div className="flex items-center gap-3"><span className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-500/10 text-brand-600"><Icon aria-hidden className="size-[18px]"/></span><h3 className="min-w-0 flex-1 font-semibold">{type==="disc"?"DISC report":"IQ challenge / test result"}</h3><button type="button" onClick={()=>void load()} aria-label={`Refresh ${type.toUpperCase()} results`} className={buttonClass({variant:"ghost",size:"sm",className:"size-8 px-0"})}><RefreshCw aria-hidden/></button></div>
    {!item?<div className="mt-4 flex flex-col items-center gap-2 rounded-xl border border-dashed border-slate-200 bg-slate-50/60 px-4 py-7 text-center">{data?<><ImageOff aria-hidden className="size-7 text-slate-300"/><p className="text-sm font-medium text-slate-600">No result uploaded yet</p><p className="text-xs text-slate-400">Required for this application.</p></>:<p role="status" className="flex items-center gap-2 text-sm text-slate-500"><Spinner/>Loading results…</p>}</div>:<div className="mt-4 space-y-3">
     {rows.length>1&&<label className="flex items-center gap-2 text-xs font-medium text-slate-500">Submission<select aria-label={`${type.toUpperCase()} submission history`} className={cn(inputClass,"h-9 w-auto min-w-48 py-0 pr-8 text-sm")} value={item.id} onChange={e=>setSelected({...selected,[type]:Number(e.target.value)})}>{rows.map(row=><option key={row.id} value={row.id}>Version {row.version} · {row.provider}</option>)}</select></label>}
     <div className="flex flex-wrap items-center gap-1.5"><Badge tone={STATUS_TONE[item.status]??"neutral"} dot={!working}>{working&&<Spinner className="size-3"/>}{words(item.status)}</Badge><Badge tone="brand">Version {item.version}</Badge><Badge>{item.provider}</Badge>{item.report_status&&<Badge>{words(item.report_status)}</Badge>}<span className="text-xs text-slate-400">Candidate-uploaded · unverified</span></div>
     <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">{item.images.map(image=><a key={image.id} href={`${API_URL}${base}/assessments/${item.id}/images/${image.id}`} target="_blank" rel="noreferrer" className="group block overflow-hidden rounded-xl border border-slate-200/80 bg-white/70 transition hover:-translate-y-px hover:shadow-lift"><Image unoptimized src={`${API_URL}${base}/assessments/${item.id}/images/${image.id}`} alt={`${type.toUpperCase()} result screenshot ${image.position}`} width={160} height={120} className="aspect-[4/3] h-auto w-full bg-slate-50 object-contain"/><span className="block truncate border-t border-slate-200/70 px-2.5 py-1.5 text-[0.7rem] text-slate-500 group-hover:text-brand-700">{image.original_filename}</span></a>)}</div>
     {item.explanation&&mode!=="candidate"&&<><BoldSummary value={item.explanation}/><details className="text-xs text-slate-500"><summary className="cursor-pointer">Reported fields and limitations</summary><dl className="mt-2 space-y-1">{item.extracted?.fields.map((field,i)=><div key={i}><dt className="font-medium">{field.label}: {field.value}</dt><dd>Image {field.image} · “{field.quote}”</dd></div>)}</dl><ul className="mt-2 list-disc pl-4">{item.explanation.limitations.map((text,i)=><li key={i}>{text}</li>)}</ul></details></>}
     {mode!=="candidate"&&item.interpretation_history&&item.interpretation_history.length>1&&<details className="text-xs text-slate-500"><summary className="cursor-pointer">Interpretation history</summary>{item.interpretation_history.map(old=><div key={old.job_id} className="mt-2 rounded-lg border p-3"><p>Request {old.job_id} · {old.status}</p>{old.explanation&&<BoldSummary value={old.explanation}/>}</div>)}</details>}
     {item.failure_reason&&<Alert tone="warning">{item.failure_reason}</Alert>}
     {mode==="staff"&&!["queued","running"].includes(item.status)&&<button disabled={busy} onClick={()=>void retry(item.id)} className={buttonClass({variant:"secondary",size:"sm"})}>Reinterpret result</button>}
    </div>}
   </section>;
  })}
  <p className={cn("text-xs leading-5 text-slate-500",mode==="candidate"&&"pt-1")}>Required uploads; candidate-reported results only. DISC and IQ do not affect eligibility, screening points, recommendations, ranking or routing. Online challenge results do not verify intelligence or Mensa membership.</p>
 </section>;
}

const ARTIFACTS=[["resume","Resume",FileText],["disc","DISC",Fingerprint],["iq","IQ",Brain]] as const;

type ChipState="loading"|"missing"|"ready"|"reading"|"attention";
const CHIP_NOTE:Record<ChipState,string>={loading:"checking",missing:"not uploaded",ready:"received",reading:"being read",attention:"needs attention"};

/** Per-file chips in the admin applications table; each opens the files dialog at that document. */
export function ApplicationArtifacts({applicationId}:{applicationId:number}){
 const [open,setOpen]=useState<Artifact|null>(null),[completion,setCompletion]=useState<Data["completion"]|null>(null);
 useEffect(()=>{let active=true;request<Data>(`/admin/applications/${applicationId}/assessments`)
  .then(data=>{if(active)setCompletion(data.completion??{complete:false,missing:[],received:{}});}).catch(()=>{if(active)setCompletion({complete:false,missing:[],received:{}});});return()=>{active=false;};},[applicationId]);
 const state=(key:Artifact):ChipState=>{
  if(!completion)return "loading";
  if(!completion.received?.[key])return "missing";
  const processing=completion.processing?.[key];
  return processing&&["queued","running"].includes(processing)?"reading":processing&&["failed","needs_review","awaiting_staff"].includes(processing)?"attention":"ready";
 };
 const label=ARTIFACTS.find(([key])=>key===open)?.[1];
 return <>
  <ul aria-label={`Files for application ${applicationId}`} className="flex flex-nowrap items-center gap-1.5 whitespace-nowrap">
   {ARTIFACTS.map(([key,name,Icon])=>{const s=state(key);const missing=s==="missing";return <li key={key}>
    <button type="button" disabled={s==="loading"||missing} onClick={()=>setOpen(key)} aria-haspopup="dialog"
     aria-label={`${name}: ${CHIP_NOTE[s]}${missing||s==="loading"?"":". Open"}`} title={missing?`${name} not uploaded yet`:`Open ${name}`}
     className={cn("group/chip inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition duration-200 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-brand-100",
      s==="loading"&&"w-[4.75rem] animate-pulse border-slate-200/70 bg-slate-100/70 dark:border-white/10 dark:bg-white/5",
      missing&&"cursor-not-allowed border-dashed border-slate-300 bg-transparent text-slate-400 dark:border-white/20 dark:text-white/40",
      !missing&&s!=="loading"&&"border-slate-200/90 bg-surface text-slate-700 shadow-[0_1px_2px_rgb(28_23_29/0.05)] hover:-translate-y-px hover:border-brand-300 hover:text-slate-900 hover:shadow-[0_6px_16px_-8px_var(--color-accent-glow)] dark:border-white/10 dark:hover:border-brand-400/50")}>
     {s!=="loading"&&<>
      <Icon aria-hidden strokeWidth={1.6} className={cn("size-3.5",missing?"text-slate-300 dark:text-white/25":"text-brand-600 dark:text-brand-300")}/>
      <span>{name}</span>
      {s==="ready"&&<Check aria-hidden strokeWidth={3} className="size-3 text-emerald-600 dark:text-emerald-400"/>}
      {s==="reading"&&<LoaderCircle aria-hidden className="size-3 animate-spin text-slate-400"/>}
      {s==="attention"&&<CircleAlert aria-hidden className="size-3.5 text-amber-600 dark:text-amber-400"/>}
     </>}
    </button>
   </li>;})}
  </ul>
  <Dialog open={open!==null} onClose={()=>setOpen(null)} size="lg" icon={<Files/>} title={`Application ${applicationId}${label?` · ${label}`:""}`} description="Resume, DISC and IQ uploads with their AI reading. Candidate-uploaded and unverified.">
   {open&&<AssessmentResults key={open} applicationId={applicationId} mode="admin" focus={open}/>}
  </Dialog>
 </>;
}
