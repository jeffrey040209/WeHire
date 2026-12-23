import { Suspense } from "react";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { AppHeader, PageSkeleton, StatePanel } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { CandidateProfilePage } from "@/components/candidate-profile";
import { SERVER_API_URL } from "@/lib/server-api";
import { staffNav } from "@/lib/staff-nav";
import type { Identity } from "@/lib/api";

type Params = Promise<{ applicationId: string }>;

async function Content({ params }: { params: Params }) {
  const { applicationId } = await params;
  if (!/^[1-9]\d*$/.test(applicationId) || !Number.isSafeInteger(Number(applicationId))) notFound();
  const here = `/staff/candidates/${applicationId}`;
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
  } catch {
    return <StatePanel icon={<CloudOff />} title="Profile unavailable" message="Please try again shortly." retryHref={here} />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref={here} />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");

  return <div className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user} />} nav={staffNav("candidates", user.is_admin)} />
    <main id="main" className="mx-auto w-full max-w-[84rem] px-4 pb-16 pt-6 sm:px-6 lg:px-10">
      <CandidateProfilePage id={Number(applicationId)} />
    </main>
  </div>;
}

export default function CandidateProfileRoute({ params }: { params: Params }) {
  return <Suspense fallback={<PageSkeleton label="Loading the profile…" />}><Content params={params} /></Suspense>;
}
