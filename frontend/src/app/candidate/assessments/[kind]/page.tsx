import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect,notFound } from "next/navigation";
import { CandidateDiscPage } from "@/components/candidate-disc-page";
import { CandidateIqPage } from "@/components/candidate-iq-page";
import { CandidateMandatoryPage } from "@/components/candidate-mandatory-page";
import { PageSkeleton } from "@/components/app-frame";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";
type Props={params:Promise<{kind:string}>;searchParams:Promise<{application_id?:string}>};
async function Content({params,searchParams}:Props){
 const {kind}=await params;if(kind!=="disc"&&kind!=="iq"&&kind!=="questions")notFound();
 const token=(await cookies()).get("wehire_session")?.value;if(!token)redirect("/sign-in");
 const response=await fetch(`${SERVER_API_URL}/auth/me`,{headers:{Cookie:`wehire_session=${token}`},cache:"no-store"});
 if(response.status===401)redirect("/sign-in");if(!response.ok)redirect("/access-denied");
 const user:Identity=await response.json();if(user.roles.length!==1||user.roles[0]!=="candidate")redirect("/access-denied");
 const initialApplicationId=(await searchParams).application_id;
 if(typeof initialApplicationId!=="string"||!/^\d+$/.test(initialApplicationId))redirect("/candidate/applications");
 // A visited page stays mounted (cacheComponents); a new key per application starts fresh state.
 const key=initialApplicationId;
 if(kind==="questions")return <CandidateMandatoryPage key={key} user={user} initialApplicationId={initialApplicationId}/>;
 return kind==="disc"?<CandidateDiscPage key={key} user={user} initialApplicationId={initialApplicationId}/>:<CandidateIqPage key={key} user={user} initialApplicationId={initialApplicationId}/>;
}
export default function Page({params,searchParams}:Props){return <Suspense fallback={<PageSkeleton theme="candidate" label="Loading assessment…"/>}><Content params={params} searchParams={searchParams}/></Suspense>;}
