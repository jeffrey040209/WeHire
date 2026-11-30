import {Suspense} from "react";
import {PageSkeleton} from "@/components/app-frame";
import {VacanciesScreen} from "@/components/candidate-vacancies-screen";

export default function VacanciesPage(){
  return <Suspense fallback={<PageSkeleton theme="candidate" label="Loading opportunities…"/>}><VacanciesScreen/></Suspense>;
}
