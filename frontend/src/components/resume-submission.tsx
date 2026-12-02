"use client";

import { useCallback,useEffect,useRef,useState } from "react";
import Link from "next/link";
import { ArrowLeft,Download,FileText,LockKeyhole,UploadCloud } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { MandatoryAnswers } from "@/components/mandatory-answers";
import { UserMenu } from "@/components/user-menu";
import { Alert,Badge,Spinner } from "@/components/ui/feedback";
import { Reveal } from "@/components/ui/motion";
import { buttonClass,cardClass,cn,inputClass } from "@/components/ui/styles";
import { API_URL,type Identity } from "@/lib/api";
import { adminRequest as request } from "@/lib/admin-api";
import { formatDateTime } from "@/lib/datetime";

type Binding={application_id:number;role_title:string;can_submit:boolean};
type Resume={id:number;version:number;original_filename:string;size_bytes:number;file_type:string;created_at:string};
type TextPreview={document_id:number;extracted_text:string|null;text_status:string;text_truncated:boolean};
type UploadResult={document:Resume;created:boolean;replayed:boolean;duplicate:boolean};

function transfer(path:string,file:File,key:string,token:string,progress:(value:number)=>void):Promise<UploadResult>{
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest();xhr.open("POST",API_URL+path);xhr.withCredentials=true;xhr.timeout=60000;
    xhr.setRequestHeader("X-CSRF-Token",token);xhr.setRequestHeader("Idempotency-Key",key);
    xhr.upload.onprogress=e=>{if(e.lengthComputable)progress(Math.round(e.loaded/e.total*100));};
    xhr.onerror=()=>reject(new Error("Connection interrupted. Retry the same file to confirm your submission."));
    xhr.ontimeout=()=>reject(new Error("Upload timed out. Retry the same file to confirm your submission."));
    xhr.onload=()=>{
      let data;try{data=JSON.parse(xhr.responseText);}catch{reject(new Error("Upload could not be confirmed. Please retry."));return;}
      if(xhr.status===401){window.location.replace("/sign-in");reject(new Error("Please sign in again."));return;}
      if(xhr.status>=200&&xhr.status<300)resolve(data);
      else reject(new Error(typeof data.detail==="string"?data.detail:"Resume could not be submitted. Please try again."));
    };
    const form=new FormData();form.append("file",file);xhr.send(form);
  });
}

export function ResumeSubmission({user,initialApplicationId}:{user:Identity;initialApplicationId?:string}){
  const [bindings,setBindings]=useState<Binding[]>([]);const [application,setApplication]=useState(initialApplicationId??"");
  const [maxBytes,setMaxBytes]=useState(10485760);const [versions,setVersions]=useState<Resume[]>([]);
  const [file,setFile]=useState<File|null>(null);const [progress,setProgress]=useState(0);
  const [busy,setBusy]=useState(false);const [loading,setLoading]=useState(true);const [historyLoading,setHistoryLoading]=useState(false);
  const [error,setError]=useState("");const [notice,setNotice]=useState("");const [downloading,setDownloading]=useState<number|null>(null);
  const [preview,setPreview]=useState<TextPreview|null>(null);const [reading,setReading]=useState<number|null>(null);
  const pendingKey=useRef<string|null>(null);const input=useRef<HTMLInputElement>(null);
  const selected=bindings.find(b=>String(b.application_id)===application);
  const loadContexts=useCallback(async()=>{
    setLoading(true);try{const data=await request<{items:Binding[];max_bytes:number}>("/candidate/resume-contexts");setBindings(data.items);setMaxBytes(data.max_bytes);setApplication(current=>initialApplicationId?(data.items.some(b=>String(b.application_id)===initialApplicationId)?initialApplicationId:""):data.items.some(b=>String(b.application_id)===current)?current:data.items[0]?String(data.items[0].application_id):"");setError(initialApplicationId&&!data.items.some(b=>String(b.application_id)===initialApplicationId)?"This application is unavailable. Select a vacancy to continue.":"");}
    catch(e){setError((e as Error).message);}finally{setLoading(false);}
  },[initialApplicationId]);
  useEffect(()=>{const timer=setTimeout(()=>void loadContexts(),0);return()=>clearTimeout(timer);},[loadContexts]);
  useEffect(()=>{
    let active=true;const timer=setTimeout(()=>{
      setVersions([]);setPreview(null);setFile(null);setProgress(0);pendingKey.current=null;
      if(!application){setHistoryLoading(false);return;}
      setHistoryLoading(true);request<{items:Resume[]}>(`/applications/${application}/resumes`)
      .then(data=>{if(active)setVersions(data.items);}).catch(e=>{if(active)setError(e.message);}).finally(()=>{if(active)setHistoryLoading(false);});},0);
    return()=>{active=false;clearTimeout(timer);};
  },[application]);
  function choose(next:File|null){
    setFile(null);setError("");setNotice("");setProgress(0);pendingKey.current=null;
    if(!next)return;
    if(!/\.(pdf|docx)$/i.test(next.name)){setError("Please choose a PDF or DOCX resume.");return;}
    if(!next.size||next.size>maxBytes){setError(`Choose a non-empty file up to ${(maxBytes/1048576).toFixed(0)} MB.`);return;}
    setFile(next);
  }
  async function submit(){
    if(!file||!selected?.can_submit)return;
    setBusy(true);setError("");setNotice("");setProgress(0);
    if(!pendingKey.current)pendingKey.current=crypto.randomUUID();
    try{
      const csrf=await request<{csrf_token:string}>("/auth/csrf");
      const result=await transfer(`/applications/${application}/resumes`,file,pendingKey.current,csrf.csrf_token,setProgress);
      const history=await request<{items:Resume[]}>(`/applications/${application}/resumes`);setVersions(history.items);
      setNotice(result.duplicate?"This resume is already saved. No duplicate version was created.":`Resume received successfully · version ${result.document.version}.`);
      pendingKey.current=null;setFile(null);if(input.current)input.current.value="";
    }catch(e){setError((e as Error).message);}finally{setBusy(false);}
  }
  async function readText(item:Resume){
    if(preview?.document_id===item.id){setPreview(null);return;}
    setReading(item.id);setError("");
    try{setPreview(await request<TextPreview>(`/applications/${application}/resumes/${item.id}/text`));}
    catch(e){setError((e as Error).message);}finally{setReading(null);}
  }
  async function download(item:Resume){
    setDownloading(item.id);setError("");
    try{
      const response=await fetch(`${API_URL}/applications/${application}/resumes/${item.id}/download`,{credentials:"include",cache:"no-store"});
      if(!response.ok)throw new Error(response.status===401?"Please sign in again.":"This resume is unavailable.");
      const url=URL.createObjectURL(await response.blob());const link=document.createElement("a");link.href=url;link.download=item.original_filename;link.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }catch(e){setError((e as Error).message);}finally{setDownloading(null);}
  }
  return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <AppHeader caption="Resume submission" account={<UserMenu user={user}/>}/>
    <main id="main" className="mx-auto max-w-5xl px-4 py-8 sm:px-6 sm:py-10">
      <div className="flex flex-wrap items-center gap-2"><Link href="/candidate" className={buttonClass({variant:"ghost",size:"sm"})}><ArrowLeft aria-hidden/>Your input pages</Link><Link href="/candidate/vacancies" className={buttonClass({variant:"secondary",size:"sm"})}>Explore vacancies</Link></div>
      <Reveal className="feature-panel relative mt-5 overflow-hidden rounded-[2rem] p-7 text-white shadow-lift sm:p-9"><div aria-hidden className="grid-fade absolute inset-0"/><div className="relative"><Badge tone="neutral" className="bg-white/15 text-white">Candidate · Resume</Badge><h1 className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl">Your experience starts here.</h1><p className="mt-3 max-w-xl text-sm leading-7 text-white/80">Submit your resume securely for the vacancy you selected. You can replace it later while retaining your earlier submissions.</p></div></Reveal>
      {error&&<Alert className="mt-5">{error}</Alert>}
      {notice&&<Alert tone="success" className="mt-5">{notice}</Alert>}
      {loading?<div role="status" className="flex items-center gap-3 py-14"><Spinner/>Loading your submission options…</div>:!bindings.length?<section className={cn(cardClass,"mt-6 p-8 text-center")}><LockKeyhole aria-hidden className="mx-auto size-10 text-brand-500"/><h2 className="mt-4 text-lg font-semibold">Choose a vacancy to get started</h2><p className="mx-auto mt-2 max-w-lg text-sm leading-7 text-slate-500">Explore approved vacancies, choose a role and continue directly to resume upload.</p><Link href="/candidate/vacancies" className={buttonClass({className:"mt-5"})}>Explore vacancies</Link></section>:<div className="mt-6 grid gap-5 lg:grid-cols-[1.2fr_1fr]">
        <section className={cn(cardClass,"p-5 sm:p-7")}>
          <h2 className="text-lg font-semibold">Upload your resume</h2><p className="mt-1 text-sm leading-6 text-slate-500">PDF or DOCX · maximum {(maxBytes/1048576).toFixed(0)} MB · no password protection</p>
          <label className="mt-6 block text-sm font-medium" htmlFor="resume-application">Role for this submission</label><select id="resume-application" disabled={busy} value={application} onChange={e=>{setApplication(e.target.value);setVersions([]);setPreview(null);choose(null);}} className={cn(inputClass,"mt-2 h-12")}><option value="" disabled>Choose your application</option>{bindings.map(b=><option key={b.application_id} value={b.application_id}>{b.role_title}</option>)}</select>
          {!selected?.can_submit&&<Alert tone="info" className="mt-4">New uploads are closed for this application. Your saved resumes remain available below.</Alert>}
          <form onSubmit={e=>{e.preventDefault();void submit();}}>
            <label htmlFor="resume-file" className={cn("mt-5 flex min-h-48 cursor-pointer flex-col items-center justify-center rounded-2xl border-2 border-dashed border-brand-200 bg-brand-50/40 p-6 text-center transition hover:border-brand-400 focus-within:ring-4 focus-within:ring-brand-100",busy||!selected?.can_submit?"pointer-events-none opacity-50":"")}>
              <UploadCloud aria-hidden className="size-10 text-brand-500"/><span className="mt-3 text-sm font-semibold">{file?file.name:"Choose your resume"}</span><span className="mt-2 text-xs leading-6 text-slate-500">{file?`${(file.size/1024).toFixed(1)} KB · ready to submit`:"Choose one PDF or DOCX file"}</span>
              <input ref={input} id="resume-file" aria-label="Resume file" type="file" accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document" disabled={busy||!selected?.can_submit} onChange={e=>choose(e.target.files?.[0]??null)} className="mt-4 block w-full text-xs text-slate-500 file:mr-3 file:rounded-full file:border-0 file:bg-brand-100 file:px-4 file:py-2 file:font-medium file:text-brand-700"/>
            </label>
            {busy&&<div className="mt-5" role="status" aria-live="polite"><div role="progressbar" aria-label="Resume upload progress" aria-valuenow={progress} aria-valuemin={0} aria-valuemax={100} className="h-2 overflow-hidden rounded-full bg-brand-100"><div style={{width:`${progress}%`}} className="h-full rounded-full bg-brand-600 transition-all"/></div><p className="mt-2 text-xs text-slate-500">{progress===100?"Upload transferred. Validating and saving…":`Uploading… ${progress}%`}</p></div>}
            <button disabled={busy||!file||!selected?.can_submit} className={buttonClass({className:"mt-5 w-full"})}>{busy?<Spinner/>:<UploadCloud aria-hidden/>}{versions.length?"Submit replacement resume":"Submit resume"}</button>
          </form>
          <p className="mt-4 flex items-start gap-2 text-xs leading-6 text-slate-500"><LockKeyhole aria-hidden className="mt-1 size-3 shrink-0"/>Only your account and authorised recruitment staff can access these files.</p>
        </section>
        <section className={cn(cardClass,"p-5 sm:p-7")} aria-label="Submitted resumes"><h2 className="text-lg font-semibold">Your submitted files</h2><p className="mt-1 text-sm leading-6 text-slate-500">Earlier versions remain available when you replace your resume.</p>
          {historyLoading?<div role="status" className="mt-6 flex items-center gap-2 text-sm text-slate-500"><Spinner/>Loading files…</div>:!versions.length?<div className="mt-6 rounded-2xl bg-slate-50 p-7 text-center"><FileText aria-hidden className="mx-auto size-9 text-slate-400"/><p className="mt-3 text-sm text-slate-500">No resume submitted for this role yet.</p></div>:<ul className="mt-5 space-y-3">{versions.map((item,index)=><li key={item.id} className="rounded-2xl border border-slate-200/70 bg-white/40 p-4"><div className="flex items-center justify-between gap-2"><Badge tone={index===0?"brand":"neutral"}>{index===0?"Latest · ":""}Version {item.version}</Badge><span className="text-xs uppercase text-slate-400">{item.file_type}</span></div><p className="mt-3 break-all text-sm font-semibold">{item.original_filename}</p><p className="mt-2 text-xs leading-6 text-slate-500">{(item.size_bytes/1024).toFixed(1)} KB · {formatDateTime(item.created_at)}</p><button type="button" disabled={downloading!==null} onClick={()=>void download(item)} className={buttonClass({variant:"ghost",size:"sm",className:"mt-3 -ml-2"})}>{downloading===item.id?<Spinner/>:<Download aria-hidden/>}Download version {item.version}</button><button type="button" disabled={reading!==null} onClick={()=>void readText(item)} className={buttonClass({variant:"ghost",size:"sm",className:"mt-3"})}>{reading===item.id?<Spinner/>:<FileText aria-hidden/>}{preview?.document_id===item.id?"Hide text":"View extracted text"}</button>
            {preview?.document_id===item.id&&<section aria-label={`Resume text version ${item.version}`} className="mt-4 rounded-xl border border-brand-100 bg-white/60 p-4"><h3 className="text-sm font-semibold">Extracted resume text</h3><p className="mt-2 text-xs leading-6 text-slate-500">Text read from your file. Formatting and reading order may differ from the original.</p>
              {preview.text_status==="partial_text"&&<Alert tone="warning" className="mt-3">Some PDF pages have no readable text and may need OCR.</Alert>}
              {preview.text_truncated&&<Alert tone="info" className="mt-3">This preview reached the text limit. The original file is unchanged.</Alert>}
              {preview.extracted_text?<pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words text-sm leading-7">{preview.extracted_text}</pre>:<p className="mt-3 text-sm leading-7 text-slate-500">{preview.text_status==="needs_ocr"?"This PDF has no selectable text. OCR is needed to read scanned pages.":preview.text_status==="extraction_failed"?"A text preview could not be generated. Your original resume is still saved and available to download.":"No readable text was found in this document."}</p>}
            </section>}</li>)}</ul>}
        </section>
      </div>}
      {selected && <MandatoryAnswers key={selected.application_id} applicationId={selected.application_id} />}
    </main>
  </div>;
}
