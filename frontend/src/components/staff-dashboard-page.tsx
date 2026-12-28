import { CloudOff } from "lucide-react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { StatePanel } from "@/components/app-frame";
import { SignOut } from "@/components/sign-out";
import { StaffFrame } from "@/components/staff-frame";
import { WorkspaceDashboard } from "@/components/workspace-dashboard";
import type { Identity } from "@/lib/api";
import { displayName } from "@/lib/display-name";
import { SERVER_API_URL } from "@/lib/server-api";

/** Home and Analytics: the signed-in staff member, their active vacancies, then the dashboard in the chosen view. */
export async function StaffDashboardPage({ view }: { view: "home" | "analytics" }) {
  const here = view === "home" ? "/staff" : "/staff/analytics";
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let identityResponse: Response;
  let accessResponse: Response;
  try {
    const options = { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" as const };
    [identityResponse, accessResponse] = await Promise.all([
      fetch(`${SERVER_API_URL}/auth/me`, options), fetch(`${SERVER_API_URL}/staff/access`, options),
    ]);
  } catch {
    return <StatePanel icon={<CloudOff />} title="Workspace temporarily unavailable" message="Please try again shortly." retryHref={here}><SignOut variant="ghost" /></StatePanel>;
  }
  if (identityResponse.status === 401 || accessResponse.status === 401) redirect("/sign-in");
  if (accessResponse.status === 403) redirect("/access-denied");
  if (!identityResponse.ok || !accessResponse.ok) return <StatePanel icon={<CloudOff />} title="Workspace unavailable" message="Unable to load your workspace. Please try again." retryHref={here} />;
  const user: Identity = await identityResponse.json();
  const { vacancies: assigned }: { vacancies: { id: number; title: string; status: string; is_external?: boolean }[] } = await accessResponse.json();
  // Only approved (active) vacancies are shown here; drafts and archived ones stay under Vacancies.
  const vacancies = assigned.filter(v => v.status === "approved");
  const hidden = assigned.length - vacancies.length;

  return <StaffFrame stamp="inline">
    <main id="main" className="mx-auto w-full max-w-[120rem] px-4 pb-16 pt-6 sm:px-6 lg:px-10 lg:pt-8">
      <WorkspaceDashboard view={view} name={displayName(user).split(" ")[0]} vacancies={vacancies} note={{ assigned: assigned.length, hidden, admin: user.is_admin }} />
    </main>
  </StaffFrame>;
}
