"use client";
import Link from "next/link";
import { useEffect,useRef,useState,type DragEvent } from "react";
import { ArrowLeft,ArrowUpRight,ImagePlus,ShieldCheck,Upload,X } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { Alert,Badge,Spinner } from "@/components/ui/feedback";
import { Reveal } from "@/components/ui/motion";
import { buttonClass,inputClass,cardClass,cn } from "@/components/ui/styles";
import { ApplicationCompletion } from "@/components/application-completion";
import { AssessmentResults } from "@/components/assessment-results";
import { adminRequest as request } from "@/lib/admin-api";
import { API_URL,type Identity } from "@/lib/api";

const MAX_FILES=3,MAX_BYTES=5*1024*1024,TYPES=["image/png","image/jpeg","image/webp"];
type TestLink={name:string;url:string};
const COPY={
 disc:{step:"02",badge:"DISC",title:"Show us how you work.",lead:"Take a free DISC personality assessment, then upload screenshots of your result. It helps staff understand your working style."},
 iq:{step:"03",badge:"IQ",title:"Share your IQ result.",lead:"Complete the online IQ challenge, then upload screenshots of your score page."},
};
const size=(bytes:number)=>bytes<1048576?`${Math.round(bytes/1024)} KB`:`${(bytes/1048576).toFixed(1)} MB`;

/** Local preview: the object URL is assigned directly and revoked on unmount, so no state round-trip. */
function Thumb({file,onRemove,disabled}:{file:File;onRemove:()=>void;disabled:boolean}){
 const img=useRef<HTMLImageElement>(null);
 useEffect(()=>{const url=URL.createObjectURL(file);if(img.current)img.current.src=url;return()=>URL.revokeObjectURL(url);},[file]);
 return <li className="group relative overflow-hidden rounded-2xl border border-slate-200/80 bg-white/70 shadow-sm">
  {/* eslint-disable-next-line @next/next/no-img-element -- local blob preview */}
  <img ref={img} alt={`Preview of ${file.name}`} className="aspect-[4/3] w-full bg-slate-50 object-contain"/>
  <div className="border-t border-slate-200/70 px-3 py-2"><p className="truncate text-xs font-medium text-slate-700">{file.name}</p><p className="text-[0.7rem] text-slate-400">{size(file.size)}</p></div>
  <button type="button" disabled={disabled} onClick={onRemove} aria-label={`Remove ${file.name}`} className="absolute right-2 top-2 grid size-7 place-items-center rounded-full bg-slate-900/70 text-white opacity-90 backdrop-blur transition hover:bg-slate-900 disabled:opacity-40"><X aria-hidden className="size-3.5"/></button>
 </li>;
}

export function AssessmentUpload({user,kind,initialApplicationId}:{user:Identity;kind:"disc"|"iq";initialApplicationId?:string}){
 const [contexts,setContexts]=useState<{application_id:number;role_title:string;can_submit:boolean;can_submit_assessments?:Record<"disc"|"iq",boolean>}[]>([]),[application,setApplication]=useState("");
 const [files,setFiles]=useState<File[]>([]),[provider,setProvider]=useState("");
 const [links,setLinks]=useState<TestLink[]|null>(null);
 const [busy,setBusy]=useState(false),[loading,setLoading]=useState(true),[error,setError]=useState("");const [refresh,setRefresh]=useState(0);
 const [drag,setDrag]=useState(false);const depth=useRef(0),input=useRef<HTMLInputElement>(null);
 const pending=useRef<{fingerprint:string;key:string}|null>(null);
 useEffect(()=>{let active=true;request<{items:typeof contexts}>("/candidate/resume-contexts").then(result=>{if(active){setContexts(result.items);setApplication(initialApplicationId?(result.items.some(row=>String(row.application_id)===initialApplicationId)?initialApplicationId:""):String(result.items[0]?.application_id||""));}}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setLoading(false);});return()=>{active=false;};},[initialApplicationId]);
 // Administrator-managed test catalogue; the chosen test's display name is the reported provider.
 useEffect(()=>{let active=true;request<Record<"disc"|"iq",TestLink[]>>("/candidate/assessment-links").then(result=>{if(!active)return;const list=result[kind]??[];setLinks(list);setProvider(current=>list.some(link=>link.name===current)?current:list[0]?.name??"");}).catch(()=>{if(active)setLinks([]);});return()=>{active=false;};},[kind]);
 const selectedContext=contexts.find(row=>String(row.application_id)===application);
 const active=selectedContext?{...selectedContext,can_submit:selectedContext.can_submit_assessments?.[kind]??false}:undefined;
 const canPick=!busy&&!!active?.can_submit&&files.length<MAX_FILES;
 const copy=COPY[kind];

 function add(list:FileList|null|undefined){
  const picked=Array.from(list||[]);if(!picked.length)return;
  if(picked.some(file=>!TYPES.includes(file.type))){setError("Choose PNG, JPEG or WebP images.");return;}
  if(picked.some(file=>file.size>MAX_BYTES)){setError("Each image must be 5 MB or smaller.");return;}
  const next=[...files,...picked.filter(file=>!files.some(f=>f.name===file.name&&f.size===file.size&&f.lastModified===file.lastModified))];
  if(next.length>MAX_FILES){setError(`Upload at most ${MAX_FILES} images per submission.`);return;}
  setFiles(next);setError("");
 }
 const dragProps={
  onDragEnter:(e:DragEvent)=>{e.preventDefault();if(!canPick)return;depth.current+=1;setDrag(true);},
  onDragLeave:(e:DragEvent)=>{e.preventDefault();depth.current=Math.max(0,depth.current-1);if(!depth.current)setDrag(false);},
  onDragOver:(e:DragEvent)=>{e.preventDefault();e.dataTransfer.dropEffect=canPick?"copy":"none";},
  onDrop:(e:DragEvent)=>{e.preventDefault();depth.current=0;setDrag(false);if(canPick)add(e.dataTransfer.files);},
 };

 async function submit(){
  if(!application||!files.length||!provider)return;
  setBusy(true);setError("");
  const fingerprint=JSON.stringify([application,provider,files.map(file=>[file.name,file.size,file.lastModified])]);
  if(pending.current?.fingerprint!==fingerprint)pending.current={fingerprint,key:crypto.randomUUID()};
  try{
   const csrf=await request<{csrf_token:string}>("/auth/csrf");const form=new FormData();form.append("provider",provider);files.forEach(file=>form.append("files",file));
   const response=await fetch(`${API_URL}/applications/${application}/assessments/${kind}`,{method:"POST",credentials:"include",headers:{"X-CSRF-Token":csrf.csrf_token,"Idempotency-Key":pending.current.key},body:form});
   const result=await response.json();if(!response.ok)throw new Error(typeof result.detail==="string"?result.detail:"Unable to upload these images.");
   pending.current=null;setFiles([]);setContexts(rows=>rows.map(row=>String(row.application_id)===application?{...row,can_submit_assessments:{disc:row.can_submit_assessments?.disc??false,iq:row.can_submit_assessments?.iq??false,[kind]:false}}:row));setRefresh(n=>n+1);
  }catch(e){setError((e as Error).message);}finally{setBusy(false);}
 }

 return <div data-theme="candidate" className="min-h-dvh text-slate-900"><AppHeader caption={`${kind.toUpperCase()} result upload`} account={<UserMenu user={user}/>}/>
  <main id="main" className="mx-auto max-w-5xl px-4 py-8 sm:px-6 sm:py-10">
   <div className="flex flex-wrap items-center gap-2"><Link href="/candidate" className={buttonClass({variant:"ghost",size:"sm"})}><ArrowLeft aria-hidden/>Your input pages</Link></div>
   <Reveal className="feature-panel relative mt-5 overflow-hidden rounded-[2rem] p-7 text-white shadow-lift sm:p-9"><div aria-hidden className="grid-fade absolute inset-0"/><div className="relative">
    <Badge tone="neutral" className="bg-white/15 text-white">Step {copy.step} · {copy.badge} result</Badge>
    <h1 className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl">{copy.title}</h1>
    <p className="mt-3 max-w-xl text-sm leading-7 text-white/80">{copy.lead}</p>
   </div></Reveal>

   {error&&<Alert className="mt-5">{error}</Alert>}

   {loading?<div role="status" className="flex items-center gap-3 py-14 text-sm text-slate-500"><Spinner/>Loading your applications…</div>
   :!contexts.length?<section className={cn(cardClass,"mt-6 p-8 text-center")}><ImagePlus aria-hidden className="mx-auto size-10 text-brand-500"/><h2 className="mt-4 text-lg font-semibold">Apply to a vacancy first</h2><p className="mx-auto mt-2 max-w-md text-sm leading-7 text-slate-500">Assessment results are attached to an application. Choose a role to get started.</p><Link href="/candidate/vacancies" className={buttonClass({className:"mt-5"})}>Explore vacancies</Link></section>
   :<div className="mt-6 space-y-5">
    {application&&<ApplicationCompletion key={application} applicationId={Number(application)} refresh={refresh} current={kind} roleTitle={active?.role_title}/>}
    <div className="grid gap-5 lg:grid-cols-[1.25fr_1fr]">
     <section className={cn(cardClass,"p-5 sm:p-7")}>
      <h2 className="text-lg font-semibold">Upload your result</h2>
      <p className="mt-1 text-sm leading-6 text-slate-500">Up to {MAX_FILES} screenshots per submission. Earlier submissions stay available.</p>

      <ol className="mt-6 space-y-6">
       <li><p className="text-xs font-semibold uppercase tracking-wider text-slate-400">1 · Take the assessment</p>
        {links===null?<p className="mt-3 flex items-center gap-2 text-sm text-slate-500"><Spinner className="size-3.5"/>Loading tests…</p>:!links.length?<p className="mt-3 rounded-xl bg-slate-50/80 px-3.5 py-3 text-sm text-slate-600 ring-1 ring-inset ring-slate-200/70">No tests are listed yet. Please check back later.</p>:<div className="mt-3 grid gap-2 sm:grid-cols-3">{links.map(link=><a key={link.url} href={link.url} target="_blank" rel="noopener noreferrer" className="group flex items-center justify-between gap-2 rounded-xl border border-slate-200/80 bg-white/60 px-3.5 py-3 text-sm font-semibold text-slate-700 transition hover:-translate-y-px hover:border-brand-300 hover:text-brand-700 hover:shadow-lift">{link.name}<ArrowUpRight aria-hidden className="size-4 text-slate-400 transition group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-brand-500"/></a>)}</div>}
        <p className="mt-2 text-xs leading-5 text-slate-500">{kind==="iq"?"Opens an external site. The online challenge is practice, not an official or verified IQ assessment.":"Opens an external site with its own account and privacy terms. Paid reports are optional."}</p>
       </li>

       <li><p className="text-xs font-semibold uppercase tracking-wider text-slate-400">2 · Choose application &amp; provider</p>
        {contexts.length>1&&<select aria-label="Application" disabled={busy} className={cn(inputClass,"mt-3 h-12")} value={application} onChange={e=>{setApplication(e.target.value);setFiles([]);}}>{contexts.map(row=><option key={row.application_id} value={row.application_id}>{row.role_title} · Application {row.application_id}</option>)}</select>}
        {contexts.length===1&&active&&<p className="mt-3 rounded-xl bg-slate-50/80 px-3.5 py-3 text-sm text-slate-700 ring-1 ring-inset ring-slate-200/70"><span className="font-semibold">{active.role_title}</span> <span className="text-slate-400">· Application {active.application_id}</span></p>}
        <div role="radiogroup" aria-label="Result provider" className="mt-3 flex flex-wrap gap-2">{(links??[]).map(({name})=><button key={name} type="button" role="radio" aria-checked={provider===name} disabled={busy} onClick={()=>setProvider(name)}
         className={cn("h-9 rounded-full px-4 text-sm font-medium ring-1 ring-inset transition",provider===name?"bg-brand-600 text-white ring-brand-600 shadow-brand":"bg-white/60 text-slate-600 ring-slate-200 hover:text-slate-900 hover:ring-slate-300")}>{name}</button>)}</div>
       </li>

       <li><p className="text-xs font-semibold uppercase tracking-wider text-slate-400">3 · Add result screenshots</p><p className="mt-2 text-sm leading-6 text-slate-500">Check all images before submitting. Each assessment can be submitted only once per application.</p>
        {!active?.can_submit&&<Alert tone="info" className="mt-3">Submitted assessments are final. Your saved report remains available; missing assessments can still be submitted.</Alert>}
        <input ref={input} type="file" hidden multiple disabled={!canPick} accept={TYPES.join(",")} aria-label="Result screenshots" onChange={e=>{add(e.target.files);e.target.value="";}}/>
        {files.length<MAX_FILES&&<button type="button" disabled={!canPick} onClick={()=>input.current?.click()} {...dragProps}
         className={cn("mt-3 flex w-full flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed px-4 py-8 text-center transition duration-200 disabled:cursor-not-allowed disabled:opacity-50",
          drag?"border-emerald-400 bg-emerald-50/80 shadow-[0_0_0_6px_rgb(16_185_129/0.08)]":"border-slate-300/80 bg-white/40 enabled:hover:border-brand-300 enabled:hover:bg-brand-50/40")}>
         <span className={cn("grid size-12 place-items-center rounded-2xl transition",drag?"bg-emerald-500/10 text-emerald-600":"bg-brand-500/10 text-brand-600")}><ImagePlus aria-hidden className="size-6"/></span>
         <span className="text-sm font-semibold text-slate-700">{drag?"Drop to add":<>Drag screenshots here or <span className="text-brand-700 underline underline-offset-2">browse</span></>}</span>
         <span className="text-xs text-slate-500">PNG, JPEG or WebP · up to 5 MB and 16 MP each · {MAX_FILES-files.length} remaining</span>
        </button>}
        {files.length>0&&<ul className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3">{files.map((file,i)=><Thumb key={`${file.name}:${file.size}:${file.lastModified}`} file={file} disabled={busy} onRemove={()=>setFiles(files.filter((_,j)=>j!==i))}/>)}</ul>}
       </li>
      </ol>

      <button disabled={busy||!active?.can_submit||!files.length||!provider} onClick={()=>void submit()} className={buttonClass({size:"lg",className:"mt-7 w-full"})}>{busy?<Spinner/>:<Upload aria-hidden/>}{busy?"Uploading…":files.length?`Submit ${files.length} screenshot${files.length>1?"s":""}`:"Submit result"}</button>
      <p className="mt-4 flex items-start gap-2 text-xs leading-5 text-slate-500"><ShieldCheck aria-hidden className="mt-0.5 size-3.5 shrink-0"/>Upload only the result page and crop out unrelated personal details. AI reads the report and only authorised recruitment staff can view it.</p>
     </section>

     {application&&<section aria-label="Your submissions" className={cn(cardClass,"p-5 sm:p-7")}><h2 className="text-lg font-semibold">Your submissions</h2><p className="mb-4 mt-1 text-sm leading-6 text-slate-500">Latest {kind.toUpperCase()} result for this application.</p>
      <AssessmentResults key={`${application}:${refresh}`} applicationId={Number(application)} mode="candidate" kind={kind}/></section>}
    </div>
   </div>}
  </main></div>;
}
