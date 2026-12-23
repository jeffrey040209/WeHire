import { Suspense } from "react";
import Link from "next/link";
import { cookies } from "next/headers";
import { notFound, redirect } from "next/navigation";
import { ArrowLeft, CloudOff } from "lucide-react";
import { AppHeader, PageSkeleton, StatePanel } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { InterviewPrep } from "@/components/interview-prep";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";
import { staffNav } from "@/lib/staff-nav";

type Params = Promise<{ interviewId: string }>;

async function Content({ params }: { params: Params }) {
  const { interviewId } = await params;
  if (!/^[1-9]\d*$/.test(interviewId) || !Number.isSafeInteger(Number(interviewId))) notFound();
  const here = `/staff/interviews/${interviewId}/prep`;
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
  } catch {
    return <StatePanel icon={<CloudOff />} title="Prep sheet unavailable" message="Please try again shortly." retryHref={here} />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref={here} />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");

  return <div className="interview-prep-page min-h-dvh text-slate-900">
    <div className="print:hidden">
      <AppHeader account={<UserMenu user={user} />} nav={staffNav("interviews", user.is_admin)} />
    </div>
    <main id="main" className="mx-auto w-full max-w-[84rem] px-4 pb-16 pt-6 sm:px-6 lg:px-10 print:max-w-none print:p-0">
      <Link href="/staff/interviews" className="inline-flex items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900 dark:text-white/70 dark:hover:text-white print:hidden"><ArrowLeft aria-hidden className="size-4" />Interviews</Link>
      <InterviewPrep interviewId={Number(interviewId)} />
    </main>
  </div>;
}

export default function InterviewPrepPage({ params }: { params: Params }) {
  return <Suspense fallback={<PageSkeleton label="Loading the prep sheet…" />}><Content params={params} /></Suspense>;
}
