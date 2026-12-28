import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { PageSkeleton, StatePanel } from "@/components/app-frame";
import { StaffFrame } from "@/components/staff-frame";
import { InterviewsBoard } from "@/components/interviews-board";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";

async function Content() {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
  } catch {
    return <StatePanel icon={<CloudOff />} title="Interviews unavailable" message="Please try again shortly." retryHref="/staff/interviews" />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref="/staff/interviews" />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");

  return <StaffFrame stamp="inline">
    <main id="main" className="mx-auto w-full max-w-[120rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">Interviews</h1>
          <p className="mt-1.5 text-[0.95rem] text-slate-500">Interviews for shortlisted candidates, and the emails and documents still to follow up.</p>
        </div>
      </div>

      <Suspense fallback={null}><InterviewsBoard /></Suspense>
    </main>
  </StaffFrame>;
}

export default function StaffInterviewsPage() {
  return <Suspense fallback={<PageSkeleton label="Loading interviews…" variant="staff" />}><Content /></Suspense>;
}
