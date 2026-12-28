import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { PageSkeleton, StatePanel } from "@/components/app-frame";
import { StaffResumeWorkspace } from "@/components/staff-resume-workspace";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";

type Search = Promise<{ vacancy_id?: string; application_id?: string; recommendation?:string; decision?:string; level?: string; below?: string; q?: string; compare?: string }>;
async function Content({ searchParams }: { searchParams: Search }) {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, {
      headers: { Cookie: `wehire_session=${token}` }, cache: "no-store",
    });
  } catch {
    return <StatePanel icon={<CloudOff />} title="Application review unavailable" message="Please try again shortly." retryHref="/staff/resumes" />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref="/staff/resumes" />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");
  const { vacancy_id, application_id, recommendation, decision, level, below, q, compare } = await searchParams;
  const id = (value?: string) => value && /^[1-9]\d*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;
  const initialVacancy = id(vacancy_id), initialApplication = initialVacancy ? id(application_id) : null;
  // ?compare=95,98: two or three application ids, shown side by side when the queue loads.
  const compared = (value?: string) => { const ids = [...new Set((value ?? "").split(",").map(part => id(part)).filter((n): n is number => n !== null))].slice(0, 3); return ids.length >= 2 ? ids : undefined; };
  // cacheComponents keeps a visited page mounted and reuses it on the next visit, so its state would
  // ignore new links (e.g. a dashboard filter). A new key per link starts a fresh workspace.
  return <StaffResumeWorkspace key={[initialVacancy, initialApplication, recommendation, decision].join("|")}
    initialVacancy={initialVacancy} initialApplication={initialApplication}
    initialRecommendation={recommendation} initialDecision={decision} initialFilters={{ level, below: below === "1", query: q?.slice(0, 200), compare: initialVacancy ? compared(compare) : undefined }} />;
}
export default function StaffResumesPage(props: { searchParams: Search }) {
  return <Suspense fallback={<PageSkeleton label="Loading application review…" variant="staff" />}><Content {...props} /></Suspense>;
}
