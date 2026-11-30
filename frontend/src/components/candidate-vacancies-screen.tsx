import {cookies} from "next/headers";
import {redirect} from "next/navigation";
import {CloudOff} from "lucide-react";
import {StatePanel} from "@/components/app-frame";
import {CandidateVacancies} from "@/components/candidate-vacancies";
import {SERVER_API_URL} from "@/lib/server-api";
import type {Identity} from "@/lib/api";

export async function VacanciesScreen({vacancyId}:{vacancyId?:number}){
  const token=(await cookies()).get("wehire_session")?.value;
  if(!token)redirect("/sign-in");
  let response:Response;
  try{response=await fetch(`${SERVER_API_URL}/auth/me`,{headers:{Cookie:`wehire_session=${token}`},cache:"no-store"});}
  catch{return <StatePanel theme="candidate" icon={<CloudOff/>} title="Vacancies unavailable" message="Please try again shortly." retryHref="/candidate/vacancies"/>;}
  if(response.status===401)redirect("/sign-in");
  if(!response.ok)redirect("/access-denied");
  const user:Identity=await response.json();
  if(user.roles.length!==1||user.roles[0]!=="candidate")redirect("/access-denied");
  return <CandidateVacancies user={user} vacancyId={vacancyId}/>;
}
