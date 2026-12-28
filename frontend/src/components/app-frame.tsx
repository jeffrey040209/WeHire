import { BriefcaseBusiness, FileUser, House, RotateCw, ShieldUser, type LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Brand } from "@/components/ui/brand";
import { Skeleton } from "@/components/ui/feedback";
import { Reveal } from "@/components/ui/motion";
import { ReloadLink } from "@/components/ui/reload-link";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { TodayStamp } from "@/components/ui/today-stamp";

type NavItem = { href: string; label: string; icon: ReactNode; current?: boolean };

/** One icon per section everywhere, whatever icon a page passes (pages differed). */
const NAV_ICONS: Record<string, LucideIcon> = { Workspace: House, Vacancies: BriefcaseBusiness, Applications: FileUser, Administration: ShieldUser };
function NavIcon({ item }: { item: NavItem }) {
  const Icon = NAV_ICONS[item.label];
  return Icon ? <Icon aria-hidden strokeWidth={1.8} /> : item.icon;
}

/** Full-width glass top bar: brand on the left, primary tabs centred, today's date and account on the right. */
export function AppHeader({ nav = [], account }: { nav?: NavItem[]; account: ReactNode }) {
  return <header className="glass glass-bar sticky top-0 z-30 rounded-none border-x-0 border-t-0">
    <div className={cn("grid h-[4.75rem] grid-cols-[1fr_auto] items-center gap-3 px-4 sm:px-6 lg:px-8", nav.length > 0 && "lg:grid-cols-[1fr_auto_1fr]")}>
      <div className="ml-2 w-fit sm:ml-3">
        {nav[0] ? <ReloadLink href={nav[0].href} aria-label={`WeHire, ${nav[0].label}`} className="block w-fit rounded-xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand-500"><Brand largeWordmark /></ReloadLink> : <Brand largeWordmark />}
      </div>
      {/* Icon-only tabs; the name shows as a tooltip on hover or keyboard focus and is the link's accessible name. */}
      {nav.length > 0 && <nav aria-label="Primary" className="hidden items-center gap-1 rounded-full bg-slate-100 p-1 ring-1 ring-inset ring-slate-200/60 lg:flex dark:ring-white/[0.06]">
        {nav.map(item => <ReloadLink key={item.href} href={item.href} aria-label={item.label} aria-current={item.current ? "page" : undefined}
          className={cn("group relative grid size-11 place-items-center rounded-full transition duration-200 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 active:scale-95 [&_svg]:size-[19px]",
            item.current ? "bg-[#1c171d] text-white shadow-[0_8px_18px_-8px_rgb(28_23_29/0.7),inset_0_1px_0_rgb(255_255_255/0.12)] dark:bg-white dark:text-[#17121f]" : "text-slate-500 hover:bg-white hover:text-slate-900 hover:shadow-sm dark:hover:bg-white/10 dark:hover:text-white")}>
          <NavIcon item={item} />
          <span aria-hidden className="pointer-events-none absolute left-1/2 top-full z-40 mt-2.5 -translate-x-1/2 -translate-y-1 whitespace-nowrap rounded-lg bg-[#1c171d] px-2.5 py-1 text-xs font-medium text-white opacity-0 shadow-[0_8px_20px_-8px_rgb(28_23_29/0.6)] transition duration-150 group-hover:translate-y-0 group-hover:opacity-100 group-focus-visible:translate-y-0 group-focus-visible:opacity-100 dark:bg-white dark:text-[#17121f]">{item.label}</span>
        </ReloadLink>)}
      </nav>}
      <div className="flex items-center justify-end gap-2">
        {/* From xl there is room for the date beside the centred tabs. */}
        <TodayStamp className="hidden pr-2 xl:flex" />
        <span aria-hidden className="mr-1 hidden h-7 w-px bg-slate-200 xl:block dark:bg-white/10" />
        <span className="hidden sm:contents"><ThemeToggle /></span>
        {account}
      </div>
    </div>
    {nav.length > 1 && <nav aria-label="Primary" className="scrollbar-none flex gap-1 overflow-x-auto border-t border-slate-200/70 px-3 py-2 lg:hidden">
      {nav.map(item => <ReloadLink key={item.href} href={item.href} aria-current={item.current ? "page" : undefined} className={cn("inline-flex shrink-0 items-center gap-2 rounded-full px-3 py-1.5 text-sm font-medium [&_svg]:size-4", item.current ? "bg-brand-50 text-brand-700 ring-1 ring-brand-100" : "text-slate-600")}><NavIcon item={item} />{item.label}</ReloadLink>)}
    </nav>}
  </header>;
}

/** Full-page state for unavailable/error conditions on server-rendered pages. */
export function StatePanel({ icon, title, message, retryHref, children, theme }: { icon: ReactNode; title: string; message: string; retryHref?: string; children?: ReactNode; theme?: "candidate" }) {
  return <main data-theme={theme} className="relative flex min-h-dvh items-center justify-center px-5 py-12 text-slate-900">
    <ThemeToggle className="absolute right-4 top-4" />
    <Reveal className={cn(cardClass, "w-full max-w-md p-8 text-center sm:p-10")}>
      <span aria-hidden className="mx-auto grid size-14 place-items-center rounded-2xl bg-brand-50 text-brand-600 ring-1 ring-brand-100 [&_svg]:size-6">{icon}</span>
      <h1 className="mt-6 text-xl font-semibold tracking-tight">{title}</h1>
      <p role="alert" className="mt-2 text-sm leading-6 text-slate-600">{message}</p>
      <div className="mt-7 flex flex-col items-center gap-3">
        {retryHref && <a href={retryHref} className={buttonClass({ className: "w-full sm:w-auto" })}><RotateCw aria-hidden />Try again</a>}
        {children}
      </div>
    </Reveal>
  </main>;
}

/** Skeleton for server-rendered pages while identity/access loads (Suspense fallback). */
export function PageSkeleton({ label, theme, variant = "workspace" }: { label: string; theme?: "candidate"; variant?: "workspace" | "admin" | "staff" }) {
  return <div data-theme={theme} className="min-h-dvh" role="status" aria-live="polite">
    <span className="sr-only">{label}</span>
    {/* staff: the page body only, beside the sidebar the /staff layout keeps. */}
    {variant === "staff" ? <div aria-hidden className="mx-auto max-w-[120rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      <Skeleton className="h-9 w-64 max-w-full" /><Skeleton className="mt-3 h-4 w-96 max-w-full" />
      <div className="mt-8 grid gap-4 sm:grid-cols-3">{[0, 1, 2].map(i => <Skeleton key={i} className="h-28 rounded-3xl" />)}</div><Skeleton className="mt-6 h-80 rounded-3xl" />
    </div> : variant === "admin" ? <div aria-hidden className="lg:grid lg:min-h-dvh lg:grid-cols-[284px_1fr]">
      <div className="hidden p-4 lg:block"><div className={cn(cardClass, "h-full p-6")}><Skeleton className="h-9 w-32" /><div className="mt-10 space-y-3">{[0, 1, 2, 3].map(i => <Skeleton key={i} className="h-10 w-full rounded-xl" />)}</div></div></div>
      <div className="p-5 sm:p-8 lg:p-10"><Skeleton className="h-4 w-28" /><Skeleton className="mt-4 h-9 w-72 max-w-full" /><div className="mt-8 grid grid-cols-2 gap-4 xl:grid-cols-4">{[0, 1, 2, 3].map(i => <Skeleton key={i} className="h-28 rounded-3xl" />)}</div><Skeleton className="mt-6 h-96 rounded-3xl" /></div>
    </div> : <div aria-hidden>
      <div className="glass flex h-[4.75rem] items-center justify-between rounded-none border-x-0 border-t-0 px-4 sm:px-6 lg:px-8"><Skeleton className="h-9 w-32" /><Skeleton className="h-9 w-40 rounded-full" /></div>
      <div className="mx-auto max-w-6xl px-4 py-10 sm:px-6"><Skeleton className="h-52 rounded-3xl" /><div className="mt-6 grid gap-4 sm:grid-cols-3">{[0, 1, 2].map(i => <Skeleton key={i} className="h-28 rounded-3xl" />)}</div><Skeleton className="mt-6 h-72 rounded-3xl" /></div>
    </div>}
  </div>;
}
