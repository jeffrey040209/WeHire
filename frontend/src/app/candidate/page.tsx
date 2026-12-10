import { ArrowUpRight, BadgeCheck, ClipboardList, CloudOff, ListChecks, LockKeyhole } from "lucide-react";
import Link from "next/link";
import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { AppHeader, PageSkeleton, StatePanel } from "@/components/app-frame";
import { HeroTrail } from "@/components/ui/hero-trail";
import { Item, Stagger } from "@/components/ui/motion";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { Avatar, UserMenu } from "@/components/user-menu";
import type { Identity } from "@/lib/api";
import { SERVER_API_URL } from "@/lib/server-api";

const serif = { fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' } as const;

const notes = [
  { icon: ListChecks, title: "Mandatory questions", text: "Answered together with your resume." },
  { icon: ClipboardList, title: "DISC and IQ results", text: "Required to complete each application." },
  { icon: LockKeyhole, title: "Private to you", text: "Only you can see your application." },
];

type TestLinks = Record<"disc" | "iq", { name: string; url: string }[]>;

const steps: { label: string; tag: string; text: string; actions: { href: string; label: string }[]; kind?: keyof TestLinks }[] = [
  { label: "Resume submission", tag: "Start here", text: "Explore approved vacancies, choose a role and upload your PDF or DOCX resume.",
    actions: [{ href: "/candidate/vacancies", label: "Explore vacancies" }, { href: "/candidate/resume", label: "Your uploads" }] },
  { label: "DISC result", tag: "After your resume", text: "Take a DISC test, then upload screenshots of your completed result for the same application.",
    actions: [{ href: "/candidate/assessments/disc", label: "Upload DISC result" }], kind: "disc" },
  { label: "IQ test result", tag: "After your resume", text: "Complete an IQ test, then upload screenshots of your result for the same application.",
    actions: [{ href: "/candidate/assessments/iq", label: "Upload IQ result" }], kind: "iq" },
];

async function CandidateAccount() {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
  } catch { return <StatePanel theme="candidate" icon={<CloudOff />} title="Account unavailable" message="Your account is temporarily unavailable. Please try again shortly." retryHref="/candidate" />; }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel theme="candidate" icon={<CloudOff />} title="Account unavailable" message="Unable to verify your account. Please try again." retryHref="/candidate" />;
  const user: Identity = await response.json();
  if (user.roles.length !== 1 || user.roles[0] !== "candidate") redirect("/access-denied");
  // Administrator-managed test links; the page still works (without links) if they cannot be loaded.
  let links: TestLinks = { disc: [], iq: [] };
  try {
    const result = await fetch(`${SERVER_API_URL}/candidate/assessment-links`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
    if (result.ok) links = await result.json();
  } catch { /* keep empty links */ }
  const rows = steps.map(step => ({ ...step, tests: step.kind && links[step.kind]?.length ? links[step.kind] : undefined }));

  return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <AppHeader caption="Candidate account" account={<UserMenu user={user} />} />
    <main id="main" className="mx-auto max-w-4xl px-4 pb-16 pt-8 sm:px-6 sm:pt-10">
      <Stagger as="section" aria-labelledby="candidate-heading" className="feature-panel relative overflow-hidden rounded-[2rem] p-6 text-white shadow-lift ring-1 ring-white/10 sm:p-9">
        <div aria-hidden className="grid-fade absolute inset-0" />
        <HeroTrail />
        <div className="relative flex flex-col gap-6 sm:flex-row sm:items-center">
          <Item className="relative w-fit">
            <Avatar email={user.email} size="lg" className="size-16 text-xl ring-white/25" />
            <span aria-hidden className="absolute -bottom-1 -right-1 grid size-7 place-items-center rounded-full bg-white shadow-sm"><BadgeCheck className="size-5 text-[#4f46e5]" /></span>
          </Item>
          <div className="min-w-0">
            <Item><p className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] text-white/85 backdrop-blur"><span aria-hidden className="size-1.5 rounded-full bg-white shadow-[0_0_10px_white]" />Candidate account</p></Item>
            <Item><h1 id="candidate-heading" className="mt-4 text-3xl font-semibold tracking-tight sm:text-4xl">You’re signed in</h1></Item>
            <Item><p className="mt-2 break-all text-white/70">{user.email}</p></Item>
          </div>
        </div>
      </Stagger>

      <Stagger as="section" aria-labelledby="ready-heading" className={cn(cardClass, "mt-5 p-6 sm:p-10")} delay={0.25}>
        <Item>
          <div className="max-w-xl">
            <p className="flex items-center gap-1.5 text-sm font-medium text-brand-600"><BadgeCheck aria-hidden className="size-4" strokeWidth={1.8} />Account verified</p>
            <h2 id="ready-heading" className="mt-2 text-[1.65rem] font-semibold leading-tight tracking-tight text-slate-900">Your account is ready</h2>
            <p className="mt-2 text-[0.95rem] leading-7 text-slate-500">Three steps complete an application. Start with your resume for an approved vacancy, then add your DISC and IQ results to the same application.</p>
          </div>
        </Item>
        <Item as="ul" className="mt-6 grid gap-3 sm:grid-cols-3" aria-label="Before you start">
          {notes.map(({ icon: Icon, title, text }) => <li key={title} className="group relative overflow-hidden rounded-2xl border border-slate-200/70 bg-white/70 p-4 shadow-[inset_0_1px_0_rgba(255,255,255,0.8),0_1px_2px_rgba(15,23,42,0.04)] backdrop-blur-sm transition duration-300 hover:-translate-y-0.5 hover:border-slate-300/80 hover:shadow-[inset_0_1px_0_rgba(255,255,255,0.8),0_12px_28px_-14px_rgba(15,23,42,0.22)] motion-reduce:transition-none motion-reduce:hover:translate-y-0 dark:bg-white/[0.04] dark:shadow-none">
            <span aria-hidden className="pointer-events-none absolute inset-x-5 top-0 h-px bg-gradient-to-r from-transparent via-slate-300 to-transparent opacity-70" />
            <div className="flex items-center gap-3">
              <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-xl bg-[#14121c] text-white shadow-[0_6px_14px_-6px_rgba(15,23,42,0.45)] ring-1 ring-inset ring-white/10 transition dark:bg-white dark:text-[#14121c] dark:shadow-none duration-300 group-hover:scale-105 motion-reduce:transition-none"><Icon className="size-4" strokeWidth={1.75} /></span>
              <p className="text-[0.9rem] font-semibold tracking-tight text-slate-900">{title}</p>
            </div>
            <p className="mt-3 text-[0.8rem] leading-5 text-slate-500">{text}</p>
          </li>)}
        </Item>
        <Stagger as="ol" className="mt-8 border-b border-slate-200/80 dark:border-white/10" delay={0.4} gap={0.08}>
          {rows.map((step, index) => <Item as="li" key={step.label} className="grid gap-x-6 gap-y-4 border-t border-slate-200/80 py-7 sm:grid-cols-[3.25rem_1fr_auto] sm:items-start dark:border-white/10">
            <span aria-hidden style={serif} className="text-[2rem] leading-none text-brand-700 dark:text-[#cfc6ff]">{String(index + 1).padStart(2, "0")}</span>
            <div className="min-w-0">
              <h3 className="flex flex-wrap items-baseline gap-x-3 gap-y-1 text-base font-semibold text-slate-900">{step.label}<span className="text-xs font-normal text-slate-400">{step.tag}</span></h3>
              <p className="mt-1.5 max-w-lg text-sm leading-6 text-slate-500">{step.text}</p>
              {step.tests && <p className="mt-3 flex flex-wrap items-center gap-x-1 gap-y-1 text-[0.8rem] text-slate-400">Free tests:{step.tests.map((link, i) => <span key={link.url} className="inline-flex items-center">
                <a href={link.url} target="_blank" rel="noopener noreferrer" className="ml-1 inline-flex items-center gap-0.5 font-medium text-slate-600 underline decoration-slate-300 underline-offset-[3px] transition hover:text-slate-900 hover:decoration-slate-500 dark:decoration-white/20">{link.name}<ArrowUpRight aria-hidden className="size-3" /><span className="sr-only"> (opens in a new tab)</span></a>{i < step.tests!.length - 1 && <span aria-hidden className="ml-1">·</span>}
              </span>)}</p>}
            </div>
            <div className="flex flex-wrap gap-2 sm:w-44 sm:flex-col sm:items-stretch">
              {step.actions.map((action, i) => <Link key={action.href} href={action.href} className={buttonClass({ size: "sm", variant: index === 0 && i === 0 ? "primary" : "secondary", className: "justify-center" })}>{action.label}</Link>)}
            </div>
          </Item>)}
        </Stagger>
      </Stagger>
    </main>
  </div>;
}

export default function CandidatePage() {
  return <Suspense fallback={<PageSkeleton theme="candidate" label="Loading your account…" />}><CandidateAccount /></Suspense>;
}
