import { ArrowRight, BriefcaseBusiness, ChevronRight, FileText, MapPin, Search } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";
import { AppHeader } from "@/components/app-frame";
import { HeroTrail } from "@/components/ui/hero-trail";
import { Item, Stagger } from "@/components/ui/motion";
import { cardClass, cn } from "@/components/ui/styles";
import { VerifiedBadge } from "@/components/ui/verified-badge";
import { Avatar, UserMenu } from "@/components/user-menu";
import type { Identity } from "@/lib/api";
import { progressSteps, progressSummary, stepHref, type ApplicationProgress, type ProgressStep } from "@/lib/application-progress";
import { formatDate } from "@/lib/datetime";
import { formatSalary, workModeLabel } from "@/lib/vacancies";

export type CandidateApplication = {
  application_id: number; role_title: string; applied_at: string; has_resume: boolean; progress: ApplicationProgress;
  can_submit?: boolean; can_submit_assessments?: Partial<Record<"disc" | "iq", boolean>>;
};
export type CandidateOpening = { id: number; title: string; location: string; work_mode: string; salary_min: number | null; salary_max: number | null; salary_currency: string; salary_period: string };

export const HOME_PREVIEW = 3;

const JOURNEY = [
  { title: "Apply for a role", text: "Pick an open vacancy and apply in one step." },
  { title: "Upload your resume", text: "Send a PDF or DOCX version of your latest resume." },
  { title: "Answer required questions", text: "Some roles ask a few must-have questions first." },
  { title: "Complete DISC and IQ", text: "A questionnaire and a timed test, both in your browser." },
  { title: "Hear from the team", text: "The hiring team reviews your application and gets in touch." },
];

/** The first item the candidate can still submit, newest application first. Closed submissions are skipped. */
function nextStep(applications: CandidateApplication[]) {
  for (const application of applications) {
    if (application.progress.complete) continue;
    const open = (step: ProgressStep) => step.key === "resume" ? application.can_submit !== false
      : step.key === "questions" || application.can_submit_assessments?.[step.key] !== false;
    const step = progressSteps(application.progress).find(item => !item.done && open(item));
    if (step) return { application, step, summary: progressSummary(application.progress) };
  }
  return null;
}

/** Candidate home: greeting with the next thing to do, previews of applications and open roles, and how hiring works.
 *  A null list means it could not be loaded; its panel says so and the rest of the page still works. */
export function CandidateHome({ user, applications, listing }: { user: Identity; applications: CandidateApplication[] | null; listing: { items: CandidateOpening[]; total: number } | null }) {
  const next = applications && nextStep(applications);
  return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user} />} />
    <main id="main" className="mx-auto max-w-6xl px-4 pb-20 pt-8 sm:px-6 sm:pt-10">
      <Stagger as="section" aria-labelledby="candidate-heading" className="feature-panel relative overflow-hidden rounded-[2rem] text-white shadow-lift ring-1 ring-white/10">
        <div aria-hidden className="pointer-events-none absolute inset-0 overflow-hidden">
          <span className="hero-aurora -right-24 -top-32 size-[26rem] bg-[#7c5cff]/45" />
          <span className="hero-aurora -bottom-40 left-[18%] size-[22rem] bg-[#c4b5fd]/25 [animation-delay:-9s] [animation-duration:28s]" />
        </div>
        <div aria-hidden className="grid-fade absolute inset-0" />
        <HeroTrail comet />
        <div className="relative grid gap-8 p-6 sm:p-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,25rem)] lg:items-center lg:gap-12">
          <div className="min-w-0">
            <Item className="relative w-fit">
              <Avatar email={user.email} size="lg" className="size-14 text-lg ring-white/25" />
              <VerifiedBadge className="absolute -bottom-0.5 -right-0.5 size-6 drop-shadow-[0_2px_4px_rgb(46_16_101/0.45)]" />
            </Item>
            <Item><h1 id="candidate-heading" className="mt-6 text-4xl font-semibold tracking-[-0.02em] sm:text-5xl">{user.first_name?.trim() ? `Hi, ${user.first_name.trim()}!` : "Welcome back"}</h1></Item>
            <Item><p className="mt-3 max-w-md text-[1rem] leading-7 text-white/70">Track your applications, finish what is still needed and find your next role.</p></Item>
            <Item className="mt-7 flex flex-wrap gap-3">
              <Link href="/candidate/vacancies" className={heroButton("solid")}><Search aria-hidden className="size-4" />Explore vacancies</Link>
              <Link href="/candidate/applications" className={heroButton("outline")}><FileText aria-hidden className="size-4" />My applications</Link>
            </Item>
          </div>
          {applications && <Item><NextStep next={next} hasApplications={applications.length > 0} /></Item>}
        </div>
      </Stagger>

      <Stagger className="mt-6 grid gap-5 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]" delay={0.25}>
        <Item className="min-w-0">
          <Panel title="Your applications" count={applications?.length} href="/candidate/applications" linkLabel="View all">
            {applications == null ? <Empty>Your applications could not be loaded. Please refresh to try again.</Empty>
              : applications.length === 0 ? <Empty action={<Link href="/candidate/vacancies" className="font-semibold text-brand-700 underline-offset-4 hover:underline dark:text-[#c4b5fd]">Find a role to apply for</Link>}>You have not applied to any vacancies yet.</Empty>
              : <ul className="divide-y divide-slate-200/70 dark:divide-white/10">
                {applications.slice(0, HOME_PREVIEW).map(application => {
                  const summary = progressSummary(application.progress);
                  return <li key={application.application_id}>
                    <Row href={`/candidate/resume?application_id=${application.application_id}`} icon={<BriefcaseBusiness />}
                      label={`Open application for ${application.role_title}, ${summary.label}`} title={application.role_title}
                      detail={`Applied ${formatDate(application.applied_at)}`}
                      aside={<Meter done={summary.done} total={summary.total} complete={summary.complete} />} />
                  </li>;
                })}
              </ul>}
          </Panel>
        </Item>
        <Item className="min-w-0">
          <Panel title="Open roles" count={listing?.total} href="/candidate/vacancies" linkLabel="Browse all">
            {listing == null ? <Empty>Open roles could not be loaded. Please refresh to try again.</Empty>
              : listing.items.length === 0 ? <Empty>There are no open roles right now. Check back soon.</Empty>
              : <ul className="divide-y divide-slate-200/70 dark:divide-white/10">
                {listing.items.map(vacancy => {
                  const where = [vacancy.location, workModeLabel(vacancy.work_mode)].filter(Boolean).join(", ");
                  const salary = formatSalary(vacancy);
                  return <li key={vacancy.id}>
                    <Row href={`/candidate/vacancies/${vacancy.id}`} icon={<MapPin />} label={`View ${vacancy.title}`} title={vacancy.title}
                      detail={where || "Location not specified"} sub={salary || undefined} />
                  </li>;
                })}
              </ul>}
          </Panel>
        </Item>
      </Stagger>

      <section aria-labelledby="journey-heading" className="mt-14">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 id="journey-heading" className="text-xl font-semibold tracking-tight sm:text-2xl">How hiring works</h2>
            <p className="mt-1.5 text-sm text-slate-500">Every application follows the same five stages.</p>
          </div>
        </div>
        <ol className="relative mt-6 grid gap-x-6 gap-y-5 sm:grid-cols-2 lg:grid-cols-5">
          <span aria-hidden className="absolute left-4 right-4 top-4 hidden h-px bg-gradient-to-r from-brand-300 via-brand-200 to-transparent lg:block dark:from-[#a78bfa]/50 dark:via-[#a78bfa]/20" />
          {JOURNEY.map((stage, index) => <li key={stage.title} className="relative flex gap-4 lg:block">
            <span aria-hidden className="relative grid size-8 shrink-0 place-items-center rounded-full bg-white text-sm font-semibold tabular-nums text-brand-700 shadow-sm ring-1 ring-brand-200 dark:bg-[#2a2140] dark:text-[#c4b5fd] dark:ring-[#a78bfa]/40">{index + 1}</span>
            <div className="lg:mt-4">
              <h3 className="text-sm font-semibold text-slate-900 dark:text-slate-800">{stage.title}</h3>
              <p className="mt-1 text-sm leading-6 text-slate-500">{stage.text}</p>
            </div>
          </li>)}
        </ol>
      </section>
    </main>
  </div>;
}

function heroButton(kind: "solid" | "outline") {
  return cn("inline-flex h-11 items-center gap-2 rounded-full px-5 text-sm font-semibold transition hover:-translate-y-px focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white active:scale-[0.97]",
    kind === "solid" ? "bg-white text-[#1e1442] shadow-[0_10px_30px_-12px_rgb(0_0_0/0.6)] hover:bg-[#f3efff]" : "text-white ring-1 ring-inset ring-white/25 backdrop-blur hover:bg-white/10");
}

function NextStep({ next, hasApplications }: { next: ReturnType<typeof nextStep>; hasApplications: boolean }) {
  const shell = "hero-rim relative rounded-3xl bg-white/[0.07] p-6 ring-1 ring-inset ring-white/15 backdrop-blur-md";
  if (!next) return <div className="hero-float"><div className={shell}>
    <p className="text-sm font-medium text-[#c4b5fd]">{hasApplications ? "You are all set" : "Get started"}</p>
    <h2 className="mt-2 text-xl font-semibold tracking-tight">{hasApplications ? "Everything has been submitted" : "Start your first application"}</h2>
    <p className="mt-2 text-sm leading-6 text-white/65">{hasApplications ? "The hiring team will review your applications. You can still apply for other roles." : "Find a role that fits you. Applying takes a minute, and your checklist will appear here."}</p>
    <Link href="/candidate/vacancies" className={cn(heroButton("solid"), "group mt-5 h-10")}>{hasApplications ? "Browse more roles" : "Explore vacancies"}<ArrowRight aria-hidden className="size-4 transition-transform group-hover:translate-x-0.5" /></Link>
  </div></div>;
  const { application, step, summary } = next;
  return <div className="hero-float"><div className={shell}>
    <p className="flex items-center gap-2 text-sm font-medium text-[#c4b5fd]"><span aria-hidden className="relative flex size-2"><span className="absolute inline-flex size-full animate-ping rounded-full bg-[#c4b5fd] opacity-60 motion-reduce:hidden" /><span className="relative inline-flex size-2 rounded-full bg-[#c4b5fd]" /></span>Your next step</p>
    <h2 className="mt-2 text-xl font-semibold tracking-tight">{step.key === "questions" ? "Answer the mandatory questions" : step.key === "resume" ? "Upload your resume" : `Complete the ${step.label}`}</h2>
    <p className="mt-1 truncate text-sm text-white/65" title={application.role_title}>For {application.role_title}</p>
    <div className="mt-5 flex items-center gap-3">
      <div aria-hidden className="h-1.5 flex-1 overflow-hidden rounded-full bg-white/15">
        <div className="progress-grow relative h-full overflow-hidden rounded-full bg-gradient-to-r from-[#a78bfa] to-white" style={{ width: `${(summary.done / summary.total) * 100}%` }}>
          <span className="progress-sheen absolute inset-y-0 left-0 w-1/3 bg-gradient-to-r from-transparent via-white/90 to-transparent" />
        </div>
      </div>
      <span className="text-xs font-medium tabular-nums text-white/70">{summary.label}</span>
    </div>
    <Link href={stepHref(application.application_id, step.key)} className={cn(heroButton("solid"), "group mt-5 h-10")}>Continue<ArrowRight aria-hidden className="size-4 transition-transform group-hover:translate-x-0.5" /></Link>
  </div></div>;
}

function Meter({ done, total, complete }: { done: number; total: number; complete: boolean }) {
  return <span className="flex items-center gap-2.5">
    <span aria-hidden className="hidden h-1.5 w-16 overflow-hidden sm:block rounded-full bg-slate-200/80 dark:bg-white/10">
      <span className={cn("block h-full rounded-full", complete ? "bg-emerald-500" : "bg-gradient-to-r from-brand-500 to-brand-400")} style={{ width: `${(done / total) * 100}%` }} />
    </span>
    <span className={cn("w-8 text-xs font-medium tabular-nums", complete ? "text-emerald-700 dark:text-emerald-300" : "text-slate-600 dark:text-slate-500")}>{done}/{total}</span>
  </span>;
}

function Panel({ title, count, href, linkLabel, children }: { title: string; count?: number; href: string; linkLabel: string; children: ReactNode }) {
  return <section aria-label={title} className={cn(cardClass, "flex h-full flex-col overflow-hidden")}>
    <header className="flex items-center justify-between gap-3 px-5 pb-3 pt-5 sm:px-6">
      <h2 className="flex items-center gap-2 font-semibold tracking-tight">
        {title}
        {count != null && count > 0 && <span className="rounded-full bg-brand-50 px-2 py-0.5 text-xs font-medium tabular-nums text-brand-700 dark:bg-label-neutral dark:text-slate-600">{count}</span>}
      </h2>
      <Link href={href} className="rounded-full px-2.5 py-1 text-xs font-semibold text-brand-700 transition hover:bg-brand-50 dark:text-[#c4b5fd] dark:hover:bg-white/10">{linkLabel}</Link>
    </header>
    <div className="flex-1 px-2 pb-2">{children}</div>
  </section>;
}

function Row({ href, icon, label, title, detail, sub, aside }: { href: string; icon: ReactNode; label: string; title: string; detail: string; sub?: string; aside?: ReactNode }) {
  return <Link href={href} aria-label={label} className="group flex items-center gap-4 rounded-2xl px-3 py-3.5 transition-colors hover:bg-brand-50/60 focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-brand-500 dark:hover:bg-white/5 sm:px-4">
    <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-[#7c3aed]/20 dark:text-[#c4b5fd] dark:ring-[#a78bfa]/25 [&_svg]:size-[1.125rem]">{icon}</span>
    <span className="min-w-0 flex-1">
      <span className="block truncate text-sm font-semibold text-slate-900 dark:text-slate-800">{title}</span>
      <span className="mt-0.5 block truncate text-xs text-slate-500">{detail}</span>
      {sub && <span className="mt-0.5 block truncate text-xs font-medium text-slate-600 dark:text-slate-500">{sub}</span>}
    </span>
    {aside && <span className="shrink-0">{aside}</span>}
    <ChevronRight aria-hidden className="size-4 shrink-0 text-slate-400 transition-transform group-hover:translate-x-0.5 group-hover:text-brand-600" />
  </Link>;
}

function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return <div className="m-3 rounded-2xl border border-dashed border-slate-200 px-5 py-8 text-center text-sm text-slate-500 dark:border-white/10">
    <p>{children}</p>
    {action && <p className="mt-2">{action}</p>}
  </div>;
}
