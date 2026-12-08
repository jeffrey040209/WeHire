import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { PageSkeleton, StatePanel } from "@/components/app-frame";
import { StaffResumeWorkspace } from "@/components/staff-resume-workspace";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";

type Search = Promise<{ vacancy_id?: string; recommendation?:string; decision?:string }>;
async function Content({ searchParams }: { searchParams: Search }) {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, {
      headers: { Cookie: `wehire_session=${token}` }, cache: "no-store",
    });
  } catch {
    return <StatePanel icon={<CloudOff />} title="Resume review unavailable" message="Please try again shortly." retryHref="/staff/resumes" />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref="/staff/resumes" />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");
  const { vacancy_id, recommendation, decision } = await searchParams;
  const initialVacancy = vacancy_id && /^[1-9]\d*$/.test(vacancy_id) && Number.isSafeInteger(Number(vacancy_id)) ? Number(vacancy_id) : null;
  return <StaffResumeWorkspace user={user} initialVacancy={initialVacancy} initialRecommendation={recommendation} initialDecision={decision} />;
}
export default function StaffResumesPage(props: { searchParams: Search }) {
  return <Suspense fallback={<PageSkeleton label="Loading resume review…" />}><Content {...props} /></Suspense>;
}
