import { Suspense } from "react";
import { cookies } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, BriefcaseBusiness, Check, CloudOff } from "lucide-react";
import { AppHeader, PageSkeleton, StatePanel } from "@/components/app-frame";
import { Badge } from "@/components/ui/feedback";
import { Item, Stagger } from "@/components/ui/motion";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { UserMenu } from "@/components/user-menu";
import type { Identity } from "@/lib/api";
import { progressSummary, type ApplicationProgress } from "@/lib/application-progress";
import { formatDateTime } from "@/lib/datetime";
import { SERVER_API_URL } from "@/lib/server-api";

type Application = { application_id: number; role_title: string; applied_at: string; has_resume: boolean; progress: ApplicationProgress };
const path = "/candidate/applications";

async function CandidateApplications() {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");

  const options = { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" } as const;
  const unavailable = <StatePanel theme="candidate" icon={<CloudOff />} title="Applications unavailable" message="Please try again shortly." retryHref={path} />;
  const identityResponse = await fetch(`${SERVER_API_URL}/auth/me`, options).catch(() => null);
  if (!identityResponse) return unavailable;
  if (identityResponse.status === 401) redirect("/sign-in");
  if (!identityResponse.ok) return unavailable;
  const user: Identity = await identityResponse.json();
  if (user.roles.length !== 1 || user.roles[0] !== "candidate") redirect("/access-denied");

  const response = await fetch(`${SERVER_API_URL}/candidate/resume-contexts`, options).catch(() => null);
  if (response?.status === 401) redirect("/sign-in");
  if (!response?.ok) return unavailable;
  const { items }: { items: Application[] } = await response.json();
  const applications = items.sort((a, b) => (b.applied_at ?? "").localeCompare(a.applied_at ?? "") || b.application_id - a.application_id);
  const open = applications.filter(application => !application.progress.complete).length;

  return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <AppHeader caption="My applications" account={<UserMenu user={user} />} />
    <main id="main" className="mx-auto max-w-5xl px-4 pb-16 pt-8 sm:px-6 sm:pt-10">
      <Link href="/candidate" className={buttonClass({ variant: "ghost", size: "sm" })}><ArrowLeft aria-hidden />Home</Link>
      <div className="mt-5 flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">My applications</h1>
          <p className="mt-2 text-sm text-slate-500">
            {!applications.length ? "Roles you apply for will appear here."
              : open ? `${open === 1 ? "1 application still needs" : `${open} applications still need`} items from you.`
              : "Every application has all its items submitted."}
          </p>
        </div>
        <Link href="/candidate/vacancies" className={buttonClass({ variant: "secondary", size: "sm" })}>Explore vacancies</Link>
      </div>

      {applications.length ? <Stagger as="ul" className="mt-7 grid gap-4" gap={0.07}>
        {applications.map(application => {
          const summary = progressSummary(application.progress);
          const href = `/candidate/resume?application_id=${application.application_id}`;
          return <Item as="li" key={application.application_id} className={cn(cardClass, "p-5 sm:p-6")}>
            <div className="flex flex-wrap items-start justify-between gap-x-4 gap-y-3">
              <div className="flex min-w-0 items-start gap-4">
                <span aria-hidden className="grid size-11 shrink-0 place-items-center rounded-2xl bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-[#7c3aed]/20 dark:text-[#c4b5fd] dark:ring-[#a78bfa]/25"><BriefcaseBusiness className="size-5" /></span>
                <div className="min-w-0">
                  <h2 className="break-words text-base font-semibold tracking-tight sm:text-lg">{application.role_title}</h2>
                  <p className="mt-0.5 text-xs text-slate-500">Application #{application.application_id}, applied {formatDateTime(application.applied_at)}</p>
                </div>
              </div>
              <Badge tone={summary.complete ? "success" : "brand"} dot>{summary.label}</Badge>
            </div>

            <ol aria-label={`Items for ${application.role_title}`} className={cn("mt-5 grid grid-cols-2 gap-2", summary.total === 4 ? "md:grid-cols-4" : "md:grid-cols-3")}>
              {summary.steps.map(step => <li key={step.key} className={cn("flex items-center gap-2.5 rounded-xl px-3 py-2.5 ring-1 ring-inset",
                step.done ? "bg-emerald-50/70 ring-emerald-200/70 dark:bg-emerald-400/10 dark:ring-emerald-400/20" : "bg-white/50 ring-slate-200/80 dark:bg-white/5 dark:ring-white/10")}>
                <span aria-hidden className={cn("grid size-5 shrink-0 place-items-center rounded-full",
                  step.done ? "bg-emerald-500 text-white" : "border-[1.5px] border-dashed border-slate-300 dark:border-white/30")}>{step.done && <Check className="size-3" strokeWidth={3} />}</span>
                <span className="min-w-0">
                  <span className="block text-xs font-semibold leading-snug text-slate-800 dark:text-white/90">{step.label}</span>
                  <span className={cn("block text-[0.7rem]", step.done ? "text-emerald-700 dark:text-emerald-300" : "text-slate-500")}>{step.done ? "Submitted" : "To do"}</span>
                </span>
              </li>)}
            </ol>

            <div className="mt-5 flex flex-wrap items-center justify-between gap-4 border-t border-slate-200/70 pt-4 dark:border-white/10">
              <div aria-hidden className="h-1.5 min-w-32 max-w-xs flex-1 overflow-hidden rounded-full bg-slate-200/70 dark:bg-white/10">
                <div className={cn("h-full rounded-full", summary.complete ? "bg-emerald-500" : "bg-gradient-to-r from-brand-500 to-brand-400")} style={{ width: `${(summary.done / summary.total) * 100}%` }} />
              </div>
              <Link href={href} aria-label={`${summary.complete ? "View" : "Continue"} application ${application.application_id} for ${application.role_title}`}
                className={buttonClass({ variant: summary.complete ? "secondary" : "primary", size: "sm" })}>{summary.complete ? "View application" : "Continue application"}</Link>
            </div>
          </Item>;
        })}
      </Stagger> : <section className={cn(cardClass, "mt-7 px-6 py-12 text-center")}>
        <span aria-hidden className="mx-auto grid size-12 place-items-center rounded-2xl bg-brand-50 text-brand-700 dark:bg-[#7c3aed]/20 dark:text-[#c4b5fd]"><BriefcaseBusiness className="size-5" /></span>
        <h2 className="mt-4 font-semibold">No applications yet</h2>
        <p className="mt-1.5 text-sm text-slate-500">Find a role that fits you and apply. Its checklist will appear here.</p>
        <Link href="/candidate/vacancies" className={cn(buttonClass({ variant: "primary", size: "sm" }), "mt-5")}>Explore vacancies</Link>
      </section>}
    </main>
  </div>;
}

export default function ApplicationsPage() {
  return <Suspense fallback={<PageSkeleton theme="candidate" label="Loading your applications…" />}><CandidateApplications /></Suspense>;
}
