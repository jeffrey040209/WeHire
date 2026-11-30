import {Suspense} from "react";
import {notFound} from "next/navigation";
import {PageSkeleton} from "@/components/app-frame";
import {VacanciesScreen} from "@/components/candidate-vacancies-screen";

type Params=Promise<{vacancyId:string}>;
async function Content({params}:{params:Params}){
  const {vacancyId}=await params;
  if(!/^[1-9]\d*$/.test(vacancyId)||!Number.isSafeInteger(Number(vacancyId)))notFound();
  return <VacanciesScreen vacancyId={Number(vacancyId)}/>;
}
export default function VacancyPage({params}:{params:Params}){
  return <Suspense fallback={<PageSkeleton theme="candidate" label="Loading vacancy…"/>}><Content params={params}/></Suspense>;
}
