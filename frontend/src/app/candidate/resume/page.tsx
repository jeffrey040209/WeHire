import {Suspense} from "react";
import {cookies} from "next/headers";
import {redirect} from "next/navigation";
import {CloudOff} from "lucide-react";
import {PageSkeleton,StatePanel} from "@/components/app-frame";
import {ResumeSubmission} from "@/components/resume-submission";
import {SERVER_API_URL} from "@/lib/server-api";
import type {Identity} from "@/lib/api";

type Search=Promise<{[key:string]:string|string[]|undefined}>;

async function Content({searchParams}:{searchParams:Search}){
  const application=(await searchParams).application_id;
  if(typeof application!=="string"||!/^\d+$/.test(application))redirect("/candidate/applications");
  const token=(await cookies()).get("wehire_session")?.value;
  if(!token)redirect("/sign-in");
  let response:Response;
  try{response=await fetch(`${SERVER_API_URL}/auth/me`,{headers:{Cookie:`wehire_session=${token}`},cache:"no-store"});}
  catch{return <StatePanel theme="candidate" icon={<CloudOff/>} title="Submission unavailable" message="Please try again shortly." retryHref={`/candidate/resume?application_id=${application}`}/>;}
  if(response.status===401)redirect("/sign-in");
  if(!response.ok)redirect("/access-denied");
  const user:Identity=await response.json();
  if(user.roles.length!==1||user.roles[0]!=="candidate")redirect("/access-denied");
  // A visited page stays mounted (cacheComponents); a new key per application starts fresh state.
  return <ResumeSubmission key={application} user={user} applicationId={application}/>;
}

export default function ResumePage({searchParams}:{searchParams:Search}){return <Suspense fallback={<PageSkeleton theme="candidate" label="Loading resume submission…"/>}><Content searchParams={searchParams}/></Suspense>;}
