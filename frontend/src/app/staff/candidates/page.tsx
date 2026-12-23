import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { AppHeader, PageSkeleton, StatePanel } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { CandidatesDirectory } from "@/components/candidates-directory";
import { SERVER_API_URL } from "@/lib/server-api";
import { staffNav } from "@/lib/staff-nav";
import type { Identity } from "@/lib/api";

async function Content() {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
  } catch {
    return <StatePanel icon={<CloudOff />} title="Candidates unavailable" message="Please try again shortly." retryHref="/staff/candidates" />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref="/staff/candidates" />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");

  return <div className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user} />} nav={staffNav("candidates", user.is_admin)} />
    <main id="main" className="mx-auto w-full max-w-[96rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">Candidates</h1>
      <p className="mt-1.5 text-[0.95rem] text-slate-500">People from external vacancies, with the jobs, education and skills read from their resumes.</p>
      <CandidatesDirectory />
    </main>
  </div>;
}

export default function StaffCandidatesPage() {
  return <Suspense fallback={<PageSkeleton label="Loading candidates…" />}><Content /></Suspense>;
}
