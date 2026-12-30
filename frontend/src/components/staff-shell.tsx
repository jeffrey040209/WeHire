"use client";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Suspense, createContext, useCallback, useContext, useEffect, useState, useSyncExternalStore, type MouseEvent, type ReactNode } from "react";
import { InterviewSubnav, SectionSubnav } from "@/components/section-subnav";
import { UserMenu } from "@/components/user-menu";
import { Brand, LogoMark } from "@/components/ui/brand";
import { cn } from "@/components/ui/styles";
import { ThemeButton } from "@/components/ui/theme-toggle";
import type { Identity } from "@/lib/api";
import { isRail, setRail, subscribeRail } from "@/lib/sidebar";
import { ADMIN_LINK, sectionFor, staffGroups, type Section, type StaffLink } from "@/lib/staff-nav";

const SLIDE = { type: "spring", stiffness: 520, damping: 40, mass: 0.8 } as const;

type Pending = { href: string; from: string } | null;
type Go = (event: MouseEvent<HTMLAnchorElement>, href: string) => void;
/** Bumped when the open tab is clicked again, so the page beside the sidebar mounts afresh. */
const RoundContext = createContext(0);
/** In the collapsed rail, tabs show their name in a tooltip beside the rail. */
type Tip = { label: string; top: number; left: number } | null;
const TipContext = createContext<{ rail: boolean; show: (label: string, element: HTMLElement) => void; hide: () => void }>({ rail: false, show: () => {}, hide: () => {} });

/**
 * The staff workspace shell, kept by the /staff layout so it stays put while pages change. From lg, a floating
 * glass sidebar holds the brand, the grouped tabs and the account; on smaller screens it is a top bar with the
 * tabs as a scrolling row. Clicking a tab moves its highlight straight away and swaps only the page beside it
 * (see PageEnter). Clicking the open tab reloads just that page. The sidebar collapses to an icon rail; the choice
 * is remembered and applied before first paint (lib/sidebar.ts), and the `[[data-sidebar=rail]_&]:` variant styles the narrow version.
 */
export function StaffShell({ account, mobileAccount, children }: { account: ReactNode; mobileAccount: ReactNode; children: ReactNode }) {
  const router = useRouter();
  // The tab clicked last, valid until the address changes, so the highlight moves before the page arrives.
  const [pending, setPending] = useState<Pending>(null);
  const [round, setRound] = useState(0);
  const settle = useCallback(() => setPending(null), []);
  const rail = useSyncExternalStore(subscribeRail, isRail, () => false);
  const [tip, setTip] = useState<Tip>(null);
  const show = useCallback((label: string, element: HTMLElement) => {
    if (!isRail()) return;
    const box = element.getBoundingClientRect();
    setTip({ label, top: box.top + box.height / 2, left: box.right + 14 });
  }, []);
  const hide = useCallback(() => setTip(null), []);

  const go: Go = (event, href) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (href === window.location.pathname) {
      event.preventDefault();
      setRound(n => n + 1);
      router.refresh();
      return;
    }
    setPending({ href, from: window.location.pathname });
  };
  // The tabs read the address, which a page with an id in its path only knows at request time; until then
  // they show without a highlight instead of holding up the rest of the page.
  const tabs = (mobile: boolean) => <Suspense fallback={<Tabs mobile={mobile} current={null} go={go} />}><LiveTabs mobile={mobile} pending={pending} settle={settle} go={go} /></Suspense>;

  return <div className="min-h-dvh text-slate-900 transition-[grid-template-columns] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)] motion-reduce:transition-none lg:grid lg:grid-cols-[18.5rem_minmax(0,1fr)] lg:[[data-sidebar=rail]_&]:grid-cols-[6.75rem_minmax(0,1fr)] print:block">
    <TipContext.Provider value={{ rail, show, hide }}>
    <aside aria-label="Workspace" className="sticky top-0 z-40 hidden h-dvh p-4 pr-0 lg:block print:hidden">
      <div className="glass flex h-full flex-col rounded-[1.75rem] px-3.5 pb-3.5 pt-5 [[data-sidebar=rail]_&]:px-2.5 [@media(max-height:820px)]:pt-4">
        <div className="flex items-center justify-between gap-2 pl-2 [[data-sidebar=rail]_&]:flex-col [[data-sidebar=rail]_&]:gap-3 [[data-sidebar=rail]_&]:pl-0">
          <Link href="/staff" onClick={e => go(e, "/staff")} aria-label="WeHire, Home" className="flex min-w-0 items-center gap-3 overflow-hidden rounded-xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-brand-500">
            <LogoMark />
            <span className="whitespace-nowrap text-[1.6445rem] font-bold leading-none tracking-[-0.03em] text-slate-900 [[data-sidebar=rail]_&]:hidden">We<span className="text-brand-600">Hire</span></span>
          </Link>
          <button type="button" onClick={() => { hide(); setRail(!rail); }} aria-label={rail ? "Expand sidebar" : "Collapse sidebar"} aria-expanded={!rail}
            onMouseEnter={e => show("Expand sidebar", e.currentTarget)} onMouseLeave={hide}
            className="grid size-8 shrink-0 place-items-center rounded-xl text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 active:scale-95 focus-visible:outline-2 focus-visible:outline-brand-500 dark:hover:bg-white/[0.06] dark:hover:text-white">
            <PanelLeftClose aria-hidden className="size-[18px] [[data-sidebar=rail]_&]:hidden" strokeWidth={1.8} />
            <PanelLeftOpen aria-hidden className="hidden size-[18px] [[data-sidebar=rail]_&]:block" strokeWidth={1.8} />
          </button>
        </div>
        {tabs(false)}
        <div className="mt-3 space-y-2 border-t border-slate-200/70 pt-3 [@media(max-height:820px)]:space-y-1.5 [@media(max-height:820px)]:pt-2 dark:border-white/[0.07]">{account}</div>
      </div>
    </aside>
    {/* Outside the glass card: its backdrop filter would otherwise pin this fixed tooltip to the card. */}
    <AnimatePresence>
      {rail && tip && <motion.span key={tip.label} role="tooltip" initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, transition: { duration: 0.08 } }}
        transition={{ duration: 0.14, ease: "easeOut" }} style={{ top: tip.top, left: tip.left }}
        className="pointer-events-none fixed z-50 hidden -translate-y-1/2 whitespace-nowrap rounded-xl bg-slate-900 px-2.5 py-1.5 text-[13px] font-medium text-white shadow-lift lg:block dark:bg-[#2a2840] dark:text-[#ece9f7] dark:ring-1 dark:ring-white/10">
        {tip.label}
      </motion.span>}
    </AnimatePresence>
    </TipContext.Provider>

    <div className="min-w-0">
      <header className="glass glass-bar sticky top-0 z-30 rounded-none border-x-0 border-t-0 lg:hidden print:hidden">
        <div className="flex h-16 items-center justify-between gap-3 px-4 sm:px-6">
          <Link href="/staff" onClick={e => go(e, "/staff")} aria-label="WeHire, Home" className="block w-fit rounded-xl"><Brand /></Link>
          <div className="flex items-center gap-2">{mobileAccount}</div>
        </div>
        {tabs(true)}
      </header>
      <div className="pt-3 lg:pt-4 print:pt-0">
        <RoundContext.Provider value={round}>{children}</RoundContext.Provider>
      </div>
    </div>
  </div>;
}

function LiveTabs({ mobile, pending, settle, go }: { mobile: boolean; pending: Pending; settle: () => void; go: Go }) {
  const pathname = usePathname();
  // Once the address has moved on, forget the click, so going Back to that page doesn't revive it.
  useEffect(() => { if (pending && pending.from !== pathname) settle(); }, [pending, pathname, settle]);
  const clicked = pending && pending.from === pathname ? pending.href : null;
  return <Tabs mobile={mobile} current={sectionFor(clicked ?? pathname)} go={go} />;
}

function Tabs({ mobile, current, go }: { mobile: boolean; current: Section | null; go: Go }) {
  const reduce = useReducedMotion();
  const groups = staffGroups(current);
  if (mobile) return <nav aria-label="Primary" className="scrollbar-none flex gap-1 overflow-x-auto border-t border-slate-200/70 px-3 py-2">
    {groups.flatMap(g => g.items).map(item => <Link key={item.href} href={item.href} onClick={e => go(e, item.href)} aria-current={item.current ? "page" : undefined}
      className={cn("relative isolate inline-flex shrink-0 items-center gap-2 rounded-full px-3 py-1.5 text-sm font-medium transition-colors [&_svg]:size-4", item.current ? "text-brand-700" : "text-slate-600")}>
      {item.current && <motion.span layoutId="staff-chip-active" transition={reduce ? { duration: 0 } : SLIDE} aria-hidden className="absolute inset-0 -z-10 rounded-full bg-brand-50 ring-1 ring-brand-100" />}
      <item.icon aria-hidden strokeWidth={1.8} />{item.label}</Link>)}
  </nav>;
  return <nav aria-label="Primary" className="-mx-1 mt-5 min-h-0 flex-1 overflow-y-auto px-1 [scrollbar-width:thin] [[data-sidebar=rail]_&]:[scrollbar-width:none] [@media(max-height:820px)]:mt-3">
    {groups.map((group, index) => <div key={group.name ?? index} className={cn(index > 0 && "mt-4 [@media(max-height:820px)]:mt-2")}>
      {group.name && <p className="mb-1 whitespace-nowrap px-3 text-[12.5px] font-medium text-slate-400 [[data-sidebar=rail]_&]:hidden [@media(max-height:820px)]:mb-0.5 dark:text-slate-400">{group.name}</p>}
      {/* In the rail, a short rule stands in for the group's name. */}
      {group.name && <span aria-hidden className="mx-auto mb-2 hidden h-px w-6 bg-slate-200 [[data-sidebar=rail]_&]:block dark:bg-white/10" />}
      <ul className="space-y-0.5">{group.items.map(item => <li key={item.href}><SideLink item={item} onClick={e => go(e, item.href)} />
        {item.current && item.href === "/staff/resumes" && <SectionSubnav label="Application sections" />}
        {item.current && item.href === "/staff/candidates" && <SectionSubnav label="Profile sections" />}
        {item.current && item.href === "/staff/interviews" && <InterviewSubnav />}</li>)}</ul>
    </div>)}
  </nav>;
}

/**
 * A staff page's content. Next keeps visited pages mounted, so a page opened from a link would show the state it
 * had last time; keying on bfcacheId (new for each link or tab click, kept for back/forward) mounts it fresh
 * instead, and it fades up into place.
 */
export function PageEnter({ children }: { children: ReactNode }) {
  const { bfcacheId } = useRouter();
  const round = useContext(RoundContext);
  const reduce = useReducedMotion();
  return <motion.div key={`${bfcacheId}#${round}`} initial={reduce ? { opacity: 0 } : { opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}
    transition={{ duration: reduce ? 0.15 : 0.34, ease: [0.22, 1, 0.36, 1] }}>
    {children}
  </motion.div>;
}

/** One sidebar tab: an icon chip and the name. The open tab's lavender row and purple chip slide to the tab clicked. */
function SideLink({ item, onClick }: { item: StaffLink; onClick?: (event: MouseEvent<HTMLAnchorElement>) => void }) {
  const reduce = useReducedMotion();
  const slide = reduce ? { duration: 0 } : SLIDE;
  const tip = useContext(TipContext);
  return <Link href={item.href} aria-current={item.current ? "page" : undefined}
    onClick={event => { tip.hide(); onClick?.(event); }}
    onMouseEnter={event => tip.show(item.label, event.currentTarget)} onMouseLeave={tip.hide}
    onFocus={event => tip.show(item.label, event.currentTarget)} onBlur={tip.hide}
    className={cn("group relative isolate flex items-center gap-3 rounded-2xl px-1.5 py-1 [[data-sidebar=rail]_&]:justify-center [[data-sidebar=rail]_&]:px-0 text-[14.5px] font-medium transition-colors duration-200 [@media(max-height:820px)]:py-0.5 focus-visible:outline-2 focus-visible:outline-offset-1 focus-visible:outline-brand-500",
      item.current ? "font-semibold text-[#4527b0] dark:text-[#e2dbff]" : "text-slate-700 hover:bg-slate-100/80 hover:text-slate-900 dark:hover:bg-white/[0.05]")}>
    {item.current && <motion.span layoutId="staff-side-active" transition={slide} aria-hidden className="absolute inset-0 -z-10 rounded-2xl bg-[#f1ecff] dark:bg-[#a594ff]/15" />}
    <span aria-hidden className={cn("relative grid size-8 shrink-0 place-items-center rounded-[0.7rem] transition-colors duration-200 [&_svg]:size-[17px]",
      item.current ? "text-white" : "text-slate-500 group-hover:text-slate-800")}>
      {item.current && <motion.span layoutId="staff-side-chip" transition={slide} className="absolute inset-0 -z-10 rounded-[0.7rem] bg-[linear-gradient(150deg,#8a6cf5,#4a2bc0)] shadow-[0_8px_16px_-8px_rgb(74_43_192/0.8)]" />}
      <motion.span key={item.current ? "on" : "off"} initial={item.current && !reduce ? { scale: 0.7, rotate: -8 } : false} animate={{ scale: 1, rotate: 0 }}
        transition={{ type: "spring", stiffness: 600, damping: 18 }} className="grid place-items-center"><item.icon strokeWidth={1.9} /></motion.span>
    </span>
    <span className="truncate whitespace-nowrap [[data-sidebar=rail]_&]:sr-only">{item.label}</span>
  </Link>;
}

/** The sidebar's foot: Administration for admins, then the account card with a one-click theme switch beside it
 * (above it in the rail), shown at every screen height. */
export function SideAccount({ user }: { user: Identity }) {
  return <>
    {user.is_admin && <SideLink item={{ ...ADMIN_LINK, current: false }} />}
    <div className="flex items-center gap-2 [[data-sidebar=rail]_&]:flex-col-reverse">
      <div className="min-w-0 flex-1 [[data-sidebar=rail]_&]:w-full"><UserMenu user={user} variant="card" bell={false} /></div>
      <ThemeButton />
    </div>
  </>;
}

export function MobileAccount({ user }: { user: Identity }) {
  return <UserMenu user={user} links={user.is_admin ? [{ href: ADMIN_LINK.href, label: ADMIN_LINK.label, icon: <ADMIN_LINK.icon /> }] : []} />;
}
