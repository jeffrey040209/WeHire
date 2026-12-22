import { WorkspaceDashboard } from "@/components/workspace-dashboard";
import { BriefcaseBusiness, CalendarClock, CloudOff, FileSearch, LayoutDashboard, ShieldCheck } from "lucide-react";
import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { AppHeader, PageSkeleton, StatePanel } from "@/components/app-frame";
import { SignOut } from "@/components/sign-out";
import { UserMenu } from "@/components/user-menu";
import type { Identity } from "@/lib/api";
import { SERVER_API_URL } from "@/lib/server-api";

async function StaffWorkspace() {
  const jar = await cookies();
  const token = jar.get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let identityResponse: Response;
  let accessResponse: Response;
  try {
    const options = { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" as const };
    [identityResponse, accessResponse] = await Promise.all([
      fetch(`${SERVER_API_URL}/auth/me`, options), fetch(`${SERVER_API_URL}/staff/access`, options),
    ]);
  } catch {
    return <StatePanel icon={<CloudOff />} title="Workspace temporarily unavailable" message="Please try again shortly." retryHref="/staff"><SignOut variant="ghost" /></StatePanel>;
  }
  if (identityResponse.status === 401 || accessResponse.status === 401) redirect("/sign-in");
  if (accessResponse.status === 403) redirect("/access-denied");
  if (!identityResponse.ok || !accessResponse.ok) return <StatePanel icon={<CloudOff />} title="Workspace unavailable" message="Unable to load your workspace. Please try again." retryHref="/staff" />;
  const user: Identity = await identityResponse.json();
  const { vacancies: assigned }: { vacancies: { id: number; title: string; status: string; is_external?: boolean }[] } = await accessResponse.json();
  // Only approved (active) vacancies are shown here; drafts and archived ones stay under Vacancies.
  const vacancies = assigned.filter(v => v.status === "approved");
  const hidden = assigned.length - vacancies.length;

  const nav = [
    { href: "/staff", label: "Workspace", icon: <LayoutDashboard />, current: true },
    { href: "/staff/vacancies", label: "Vacancies", icon: <BriefcaseBusiness /> },
    { href: "/staff/resumes", label: "Applications", icon: <FileSearch /> },
    { href: "/staff/interviews", label: "Interviews", icon: <CalendarClock /> },
    ...(user.is_admin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []),
  ];
  return <div className="min-h-dvh text-slate-900">
    <AppHeader nav={nav} account={<UserMenu user={user} links={user.is_admin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []} />} />
    {/* Full width, lined up with the top bar's side padding. */}
    <main id="main" className="w-full px-4 pb-16 pt-6 sm:px-6 lg:px-8 lg:pt-8">
      <WorkspaceDashboard name={firstName(user.email)} vacancies={vacancies} note={{ assigned: assigned.length, hidden, admin: user.is_admin }} />
    </main>
  </div>;
}

export default function StaffPage() {
  return <Suspense fallback={<PageSkeleton label="Loading your workspace…" />}><StaffWorkspace /></Suspense>;
}

/** Greeting name from the account email: "alex.example@example.com" becomes "Alex". */
function firstName(email: string) {
  const part = email.split("@")[0].split(/[._+-]/)[0] || email.split("@")[0];
  return part.charAt(0).toUpperCase() + part.slice(1);
}
