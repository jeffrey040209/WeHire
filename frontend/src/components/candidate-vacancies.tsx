"use client";

import {useEffect,useState} from "react";
import Link from "next/link";
import {useRouter} from "next/navigation";
import {ArrowLeft,ArrowRight,BriefcaseBusiness,Building2,ChevronLeft,ChevronRight,FileUp,GraduationCap,Hourglass,Laptop,MapPin,Search,ShieldCheck,Wallet} from "lucide-react";
import {AppHeader} from "@/components/app-frame";
import {UserMenu} from "@/components/user-menu";
import {Alert,Badge,Spinner} from "@/components/ui/feedback";
import {Item,Reveal,Stagger} from "@/components/ui/motion";
import {buttonClass,cardClass,cn,inputClass} from "@/components/ui/styles";
import {adminRequest as request} from "@/lib/admin-api";
import type {Identity} from "@/lib/api";
import {formatCgpa,formatExperience,formatSalary,levelLabel,levelRange,levelsTitle,workModeLabel,type LevelBand} from "@/lib/vacancies";
import { JdText } from "@/components/jd-text";

type Vacancy={id:number;intake_closed:boolean;title:string;jd:string;responsibilities:string;seniority:string;location:string;employment_type:string;work_mode:string;salary_min:number|null;salary_max:number|null;salary_currency:string;salary_period:string;min_cgpa?:number|null;min_experience_years?:number|null;levels?:LevelBand[]};
type Listing={items:Vacancy[];total:number;limit:number;offset:number};
type Applied={application_id:number;vacancy_id:number;created:boolean;resume_url:string};
const label=(value:string)=>value.replaceAll("_"," ");

export function CandidateVacancies({user,vacancyId}:{user:Identity;vacancyId?:number}){
  const router=useRouter();
  const [search,setSearch]=useState("");const [query,setQuery]=useState("");const [offset,setOffset]=useState(0);
  const [list,setList]=useState<Listing>({items:[],total:0,limit:12,offset:0});
  const [detail,setDetail]=useState<Vacancy|null>(null);const [loading,setLoading]=useState(true);
  const [error,setError]=useState("");const [applying,setApplying]=useState<number|null>(null);
  useEffect(()=>{
    let active=true;
    const timer=setTimeout(()=>{
      setLoading(true);setError("");
      const path=vacancyId?`/candidate/vacancies/${vacancyId}`:`/candidate/vacancies?${new URLSearchParams({q:query,limit:"12",offset:String(offset)})}`;
      request<Vacancy|Listing>(path).then(data=>{if(active){if("items" in data)setList(data);else setDetail(data);}})
        .catch(e=>{if(active){setError(e.message);setDetail(null);setList({items:[],total:0,limit:12,offset:0});}})
        .finally(()=>{if(active)setLoading(false);});
    },0);
    return()=>{active=false;clearTimeout(timer);};
  },[vacancyId,query,offset]);
  async function apply(id:number){
    setApplying(id);setError("");
    try{const result=await request<Applied>(`/candidate/vacancies/${id}/apply`,"POST",{});router.push(result.resume_url);}
    catch(e){setError((e as Error).message);}
    finally{setApplying(null);}
  }
  function metadata(item:Vacancy){return <div className="flex flex-wrap gap-x-4 gap-y-2 text-xs text-slate-500"><span className="inline-flex items-center gap-1.5"><MapPin aria-hidden className="size-3.5"/>{item.location||"Location to be confirmed"}</span><span className="inline-flex items-center gap-1.5 capitalize"><BriefcaseBusiness aria-hidden className="size-3.5"/>{label(item.employment_type)}</span>{item.work_mode&&<span className="inline-flex items-center gap-1.5"><Laptop aria-hidden className="size-3.5"/>{workModeLabel(item.work_mode)}</span>}{formatSalary(item)&&<span className="inline-flex items-center gap-1.5"><Wallet aria-hidden className="size-3.5"/>{formatSalary(item)}</span>}{item.min_cgpa!=null&&<span className="inline-flex items-center gap-1.5"><GraduationCap aria-hidden className="size-3.5"/>Min. CGPA {formatCgpa(item.min_cgpa)}</span>}{!item.levels?.length&&item.min_experience_years!=null&&<span className="inline-flex items-center gap-1.5"><Hourglass aria-hidden className="size-3.5"/>{item.min_experience_years===0?"No minimum experience":`${formatExperience(item.min_experience_years)} experience`}</span>}</div>;}
  return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user}/>}/>
    <main id="main" className="mx-auto max-w-6xl px-4 pb-16 pt-8 sm:px-6 sm:pt-10">
      <div className="mb-5 flex flex-wrap items-center justify-between gap-3"><Link href={vacancyId?"/candidate/vacancies":"/candidate"} className={buttonClass({variant:"ghost",size:"sm"})}><ArrowLeft aria-hidden/>{vacancyId?"All vacancies":"Your account"}</Link><Link href="/candidate/applications" className={buttonClass({variant:"secondary",size:"sm"})}>Your resume uploads</Link></div>
      {!vacancyId&&<Reveal className="feature-panel relative overflow-hidden rounded-[2rem] px-7 py-10 text-white shadow-lift sm:px-10 sm:py-12"><div aria-hidden className="grid-fade absolute inset-0"/><div className="relative max-w-2xl"><h1 className="text-4xl font-semibold tracking-tight sm:text-5xl">Find a role.<br/><span className="text-white/70">Make your next move.</span></h1><p className="mt-4 max-w-xl text-sm leading-7 text-white/80">Explore our open vacancies. Choose the role that fits you and continue straight to your resume upload.</p></div></Reveal>}
      {error&&<Alert className="mt-5" action={<Link href="/candidate/vacancies" className="shrink-0 underline">Browse vacancies</Link>}>{error}</Alert>}
      {!vacancyId&&<form className={cn(cardClass,"mt-6 flex flex-col gap-3 p-4 sm:flex-row sm:items-center")} onSubmit={e=>{e.preventDefault();setQuery(search.trim());setOffset(0);}}><label className="relative flex-1"><span className="sr-only">Search vacancies</span><Search aria-hidden className="pointer-events-none absolute left-4 top-1/2 size-4 -translate-y-1/2 text-slate-400"/><input type="search" maxLength={100} value={search} onChange={e=>setSearch(e.target.value)} placeholder="Job title or location" className={cn(inputClass,"h-12 pl-11")}/></label><button className={buttonClass({className:"h-12"})}>Search roles<ArrowRight aria-hidden/></button></form>}
      {loading?<div role="status" className="flex items-center gap-3 py-16 text-sm text-slate-500"><Spinner/>Loading vacancies…</div>:vacancyId?detail&&<div className="mt-2 grid items-start gap-6 lg:grid-cols-[1fr_320px]"><Reveal className={cn(cardClass,"overflow-hidden p-6 sm:p-9")}><div className="mb-6 flex items-center justify-between gap-3"><span aria-hidden className="grid size-14 place-items-center rounded-2xl bg-brand-50 text-brand-600 ring-1 ring-brand-100"><Building2 className="size-7"/></span><Badge tone={detail.intake_closed?"neutral":"success"} dot>{detail.intake_closed?"Applications closed":"Accepting applications"}</Badge></div><Badge tone="brand">{levelsTitle(detail)}</Badge><h1 className="mt-3 break-words text-3xl font-semibold tracking-tight sm:text-4xl">{detail.title}</h1><div className="mt-4">{metadata(detail)}</div>{(detail.levels?.length??0)>1&&<div className="mt-7 border-t border-slate-200/70 pt-7"><h2 className="text-lg font-semibold">Levels</h2><p className="mt-1 text-sm text-slate-500">One role, open at more than one level. We match you to the level your experience fits.</p><ul className="mt-4 grid gap-3 sm:grid-cols-2">{detail.levels!.map(band=>{const pay=formatSalary({...detail,salary_min:band.salary_min,salary_max:band.salary_max});return <li key={band.level} className="rounded-2xl bg-brand-50/50 px-4 py-3 ring-1 ring-inset ring-brand-100"><p className="font-semibold">{levelLabel(band.level)}</p><p className="mt-0.5 text-sm text-slate-600">Experience: {levelRange(band).toLowerCase()}</p>{pay&&<p className="mt-0.5 text-sm text-slate-500">{pay}</p>}</li>;})}</ul></div>}<div className="mt-8 border-t border-slate-200/70 pt-7"><h2 className="text-lg font-semibold">About the role</h2><JdText text={detail.jd} candidate className="mt-3" /></div><div className="mt-7 border-t border-slate-200/70 pt-7"><h2 className="text-lg font-semibold">What you’ll do</h2><JdText text={detail.responsibilities} candidate className="mt-3" /></div></Reveal><Reveal className={cn(cardClass,"p-6 lg:sticky lg:top-28")}><span aria-hidden className="grid size-11 place-items-center rounded-xl bg-brand-50 text-brand-600"><FileUp className="size-5"/></span>{detail.intake_closed ? <>
        <h2 className="mt-4 text-xl font-semibold">Applications are closed</h2>
        <p className="mt-3 text-sm leading-7 text-slate-500">Already applied? You can complete your remaining steps from My applications.</p>
        <Link href="/candidate/applications" className={buttonClass({className:"mt-5 w-full"})}>My applications</Link>
      </> : <><h2 className="mt-4 text-xl font-semibold">Ready for your next step?</h2><p className="mt-3 text-sm leading-7 text-slate-500">Select this vacancy and upload your resume. Already applied? Within six months, we’ll open your existing application. After six months, you can start a new application. Submitted files and answers are final.</p><button type="button" disabled={applying!==null} onClick={()=>void apply(detail.id)} className={buttonClass({className:"mt-5 w-full"})}>{applying!==null?<Spinner/>:<ArrowRight aria-hidden/>}Apply / Upload resume</button><p className="mt-4 flex items-start gap-2 text-xs leading-6 text-slate-500"><ShieldCheck aria-hidden className="mt-1 size-4 shrink-0"/>Your application and files stay private to you and authorised recruitment staff.</p></>}</Reveal></div>:<>
        <div className="mb-5 mt-7 flex flex-wrap items-center justify-between gap-2"><h2 className="text-lg font-semibold">Open vacancies <span className="ml-2 text-sm font-normal text-slate-400">{list.total} {list.total===1?"role":"roles"}</span></h2><p className="text-xs text-slate-500">Approved roles · Direct application</p></div>
        {!list.items.length?<section className={cn(cardClass,"p-10 text-center")}><Search aria-hidden className="mx-auto size-9 text-brand-400"/><h3 className="mt-4 text-lg font-semibold">{query?"No matching vacancies":"No open vacancies right now"}</h3><p className="mx-auto mt-2 max-w-md text-sm leading-7 text-slate-500">{query?"Try a different job title or location.":"Please check back soon. Your saved resume uploads remain available."}</p></section>:<Stagger className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">{list.items.map(item=><Item key={item.id} className={cn(cardClass,"flex min-w-0 flex-col p-6 transition-shadow hover:shadow-lift")}><div className="flex items-center justify-between gap-2"><span aria-hidden className="grid size-11 place-items-center rounded-xl bg-brand-50 text-brand-600"><BriefcaseBusiness className="size-5"/></span><Badge tone="brand">{levelsTitle(item)}</Badge></div><h3 className="mt-5 break-words text-xl font-semibold tracking-tight"><Link href={`/candidate/vacancies/${item.id}`} className="hover:text-brand-600">{item.title}</Link></h3><div className="mt-3">{metadata(item)}</div><p className="mt-4 line-clamp-3 break-words text-sm leading-7 text-slate-500">{item.jd}</p><div className="mt-auto flex flex-wrap items-center gap-2 pt-6"><Link href={`/candidate/vacancies/${item.id}`} className={buttonClass({variant:"secondary",size:"sm"})}>View role</Link><button type="button" disabled={applying!==null} onClick={()=>void apply(item.id)} className={buttonClass({size:"sm"})}>{applying===item.id?<Spinner/>:<ArrowRight aria-hidden/>}Apply / Upload resume</button></div></Item>)}</Stagger>}
        {list.total>list.limit&&<nav aria-label="Vacancy pages" className="mt-7 flex items-center justify-center gap-4"><button disabled={offset===0} onClick={()=>setOffset(Math.max(0,offset-list.limit))} className={buttonClass({variant:"secondary",size:"sm"})}><ChevronLeft aria-hidden/>Previous</button><span className="text-xs text-slate-500">{offset+1}–{Math.min(offset+list.limit,list.total)} of {list.total}</span><button disabled={offset+list.limit>=list.total} onClick={()=>setOffset(offset+list.limit)} className={buttonClass({variant:"secondary",size:"sm"})}>Next<ChevronRight aria-hidden/></button></nav>}
      </>}
    </main>
  </div>;
}
