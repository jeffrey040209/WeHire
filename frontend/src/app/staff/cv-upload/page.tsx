import { Suspense } from "react";
import type { Metadata } from "next";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { PageSkeleton, StatePanel } from "@/components/app-frame";
import { CvUpload } from "@/components/cv-upload";
import { StaffFrame } from "@/components/staff-frame";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";

export const metadata: Metadata = { title: "CV Upload" };

type Search = Promise<Record<string, string | string[] | undefined>>;

async function Content({ searchParams }: { searchParams: Search }) {
  const picked = Number((await searchParams).vacancy);
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
  } catch {
    return <StatePanel icon={<CloudOff />} title="CV Upload unavailable" message="Please try again shortly." retryHref="/staff/cv-upload" />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref="/staff/cv-upload" />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");

  return <StaffFrame stamp="inline">
    <main id="main" className="mx-auto w-full max-w-[120rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">CV Upload</h1>
      <p className="mt-1.5 text-[0.95rem] text-slate-500">Pick an external vacancy, then upload the resumes you received for it and screen them against its scorecard.</p>
      <CvUpload initialVacancy={Number.isInteger(picked) && picked > 0 ? picked : undefined} />
    </main>
  </StaffFrame>;
}

export default function StaffCvUploadPage({ searchParams }: { searchParams: Search }) {
  return <Suspense fallback={<PageSkeleton label="Loading CV Upload…" variant="staff" />}><Content searchParams={searchParams} /></Suspense>;
}
