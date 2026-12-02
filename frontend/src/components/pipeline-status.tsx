"use client";
import { useEffect,useState } from "react";
import { adminRequest as request } from "@/lib/admin-api";
import { Alert } from "@/components/ui/feedback";
import { buttonClass } from "@/components/ui/styles";
type Run={id:number;kind:string;configuration_id:number;application_id:number|null;document_id:number|null;status:string;stage:string|null;job_id:number|null;failure_code:string|null;superseded:boolean};
export function PipelineStatus({vacancyId,configurationId,applicationId}:{vacancyId:number;configurationId?:number;applicationId?:number}) {
 const [data,setData]=useState<{enabled:boolean;items:Run[]}|null>(null);
 const [error,setError]=useState("");const [refresh,setRefresh]=useState(0);const [busy,setBusy]=useState(false);
 useEffect(()=>{let stopped=false;let timer:ReturnType<typeof setTimeout>;
 async function load(){try{const result=await request<{enabled:boolean;items:Run[]}>(`/staff/vacancies/${vacancyId}/pipeline-runs`);if(stopped)return;setData(result);setError("");timer=setTimeout(load,4000);}catch(e){if(!stopped)setError((e as Error).message);}}
 void load();return()=>{stopped=true;clearTimeout(timer);};},[vacancyId,refresh]);
 async function resume(id:number){setBusy(true);try{await request(`/staff/vacancies/${vacancyId}/pipeline-runs/${id}/resume`,"POST");setRefresh(n=>n+1);}catch(e){setError((e as Error).message);}finally{setBusy(false);}}
 const runs=data?.items.filter(r=>applicationId?r.application_id===applicationId:r.kind==="vacancy"&&(!configurationId||r.configuration_id===configurationId));
 return <section aria-label="Recruitment workflow" className="my-5 space-y-3 rounded-2xl border border-brand-100 bg-brand-50/50 p-5"><h2 className="font-semibold">Automatic recruitment workflow</h2>{error&&<Alert>{error}</Alert>}{data&&!data.enabled&&<p className="text-sm text-slate-500">Automation is disabled. Enable it after applying migrations.</p>}{data?.enabled&&!runs?.length&&<p className="text-sm text-slate-500">No automated run for this record. Historical submissions are not processed automatically.</p>}{runs?.map(r=><div key={r.id} className="rounded-xl bg-white/60 p-3 text-sm"><p className="font-medium">Run #{r.id}{r.stage?` · ${r.stage}`:""} · {r.status.replaceAll("_"," ")}{r.superseded?" · historical resume":""}</p><p className="mt-1 text-xs text-slate-500">Configuration #{r.configuration_id}{r.document_id?` · Document #${r.document_id}`:""}{r.job_id?` · Task #${r.job_id}`:""}{r.failure_code?` · ${r.failure_code}`:""}</p>{["failed","blocked"].includes(r.status)&&<button disabled={busy||!data?.enabled} onClick={()=>void resume(r.id)} className={buttonClass({variant:"secondary",size:"sm",className:"mt-3"})}>Resume / retry</button>}</div>)}<p className="text-xs leading-5 text-slate-500">Processing runs in the background. Human approval remains explicit; no hiring decision is automated.</p></section>;
}
