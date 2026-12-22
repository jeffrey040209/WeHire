import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { BriefcaseBusiness, CalendarClock, ClipboardCheck, CloudOff, FileSearch, FileText, LayoutDashboard, ShieldCheck, UsersRound } from "lucide-react";
import { AppHeader, PageSkeleton, StatePanel } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { cardClass, cn } from "@/components/ui/styles";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";

/** What the Interviews tab will hold, in the order it is planned. Nothing here is built yet. */
const planned = [
  { icon: CalendarClock, title: "Schedule interviews", text: "Set a time and interviewers for shortlisted candidates, with the question set already drafted for the vacancy." },
  { icon: ClipboardCheck, title: "Feedback scorecards", text: "Interviewers rate each candidate on the same criteria and 0–4 scale as resume screening, with notes." },
  { icon: FileText, title: "Transcript and AI summary", text: "With the candidate's consent, the interview transcript is matched to the scorecard, with quotes for every suggested rating." },
  { icon: UsersRound, title: "Debrief and final decision", text: "All interviewers' ratings side by side, disagreements flagged, then Offer, Next round or Reject." },
];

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

  return <div className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user} />} nav={[
      { href: "/staff", label: "Workspace", icon: <LayoutDashboard /> },
      { href: "/staff/vacancies", label: "Vacancies", icon: <BriefcaseBusiness /> },
      { href: "/staff/resumes", label: "Applications", icon: <FileSearch /> },
      { href: "/staff/interviews", label: "Interviews", icon: <CalendarClock />, current: true },
      ...(user.is_admin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []),
    ]} />
    <main id="main" className="mx-auto w-full max-w-[96rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">Interviews</h1>
          <p className="mt-1.5 text-[0.95rem] text-slate-500">Schedule interviews, collect feedback on the scorecard, then make the final decision.</p>
        </div>
      </div>

      <section aria-labelledby="interviews-soon" className={cn(cardClass, "mt-6 p-6 sm:p-10")}>
        <div className="mx-auto max-w-2xl text-center">
          <span className="inline-flex items-center gap-2 rounded-full bg-brand-50 px-3 py-1 text-xs font-medium text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-[#a594ff]/15 dark:text-[#cfc6ff] dark:ring-[#a594ff]/25">
            <span aria-hidden className="size-1.5 rounded-full bg-current opacity-80" />Coming soon
          </span>
          <h2 id="interviews-soon" className="mt-4 text-xl font-semibold tracking-tight sm:text-2xl">The next stage after the shortlist</h2>
          <p className="mx-auto mt-2 max-w-xl text-sm leading-6 text-slate-500">Screening ends with Shortlist, Hold or Reject. This tab will carry shortlisted candidates through their interviews to the final decision. Until then, record screening decisions in Applications.</p>
        </div>
        <ul className="mx-auto mt-8 grid max-w-4xl gap-3 sm:grid-cols-2">
          {planned.map(({ icon: Icon, title, text }) => <li key={title} className="flex gap-3.5 rounded-2xl border border-slate-200/70 bg-white/50 p-4 dark:border-white/10 dark:bg-white/[0.03]">
            <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-200/70 dark:bg-white/[0.06] dark:text-white/70 dark:ring-white/10"><Icon className="size-4" /></span>
            <div className="min-w-0"><p className="text-sm font-semibold">{title}</p><p className="mt-1 text-sm leading-6 text-slate-500">{text}</p></div>
          </li>)}
        </ul>
      </section>
    </main>
  </div>;
}

export default function StaffInterviewsPage() {
  return <Suspense fallback={<PageSkeleton label="Loading interviews…" />}><Content /></Suspense>;
}
