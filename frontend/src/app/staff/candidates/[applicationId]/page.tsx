import { Suspense } from "react";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { PageSkeleton, StatePanel } from "@/components/app-frame";
import { StaffFrame } from "@/components/staff-frame";
import { CandidateProfilePage } from "@/components/candidate-profile";
import { SERVER_API_URL } from "@/lib/server-api";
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

  return <StaffFrame>
    <main id="main" className="mx-auto w-full max-w-[84rem] px-4 pb-16 pt-6 sm:px-6 lg:px-10">
      <CandidateProfilePage id={Number(applicationId)} />
    </main>
  </StaffFrame>;
}

export default function CandidateProfileRoute({ params }: { params: Params }) {
  return <Suspense fallback={<PageSkeleton label="Loading the profile…" variant="staff" />}><Content params={params} /></Suspense>;
}
