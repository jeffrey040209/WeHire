import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { PageSkeleton, StatePanel } from "@/components/app-frame";
import { StaffFrame } from "@/components/staff-frame";
import { PipelineView } from "@/components/pipeline-view";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";

async function Content() {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
  } catch {
    return <StatePanel icon={<CloudOff />} title="Pipeline unavailable" message="Please try again shortly." retryHref="/staff/pipeline" />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref="/staff/pipeline" />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");

  return <StaffFrame stamp="inline">
    <main id="main" className="mx-auto w-full max-w-[120rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">Pipeline</h1>
      <p className="mt-1.5 text-[0.95rem] text-slate-500">Every application on your live vacancies, from upload to interview. Move a candidate forward by dragging their card.</p>
      <PipelineView />
    </main>
  </StaffFrame>;
}

export default function StaffPipelinePage() {
  return <Suspense fallback={<PageSkeleton label="Loading the pipeline…" variant="staff" />}><Content /></Suspense>;
}
