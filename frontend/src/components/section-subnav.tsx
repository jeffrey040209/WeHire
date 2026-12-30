"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useSyncExternalStore, type ReactNode } from "react";
import { cn } from "@/components/ui/styles";

/*
 * Sub-tabs under the open sidebar tab: a jump list of the open page's parts. A page opts in by marking a container
 * with data-sections and each part inside it with data-section="Label", in page order. Optional marks on a part:
 *   data-section-child  indented under the part before it (a card inside that part),
 *   data-section-aside  in a side column: listed after the reading column's parts, and never marked as the part being read.
 * An element marked data-sections-offset (a sticky bar) keeps jumps landing below it. Parts that are empty or
 * hidden are left out.
 */

type Part = { label: string; child: boolean; aside: boolean };

const scope = () => document.querySelector<HTMLElement>("[data-sections]");

/** Where the content starts under a sticky bar, so a part lands just below it. */
function offset() {
  const bar = scope()?.querySelector("[data-sections-offset]");
  return (bar ? bar.getBoundingClientRect().bottom : 0) + 16;
}

/** The shown parts: the reading column in page order, then the side column's. */
function parts(root: HTMLElement) {
  const shown = [...root.querySelectorAll<HTMLElement>("[data-section]")].filter(element => element.getClientRects().length > 0 && element.childElementCount > 0);
  return [...shown.filter(element => !element.hasAttribute("data-section-aside")), ...shown.filter(element => element.hasAttribute("data-section-aside"))];
}

function subscribe(changed: () => void) {
  // Pages load in parts and their cards open and close, so watch the page as well as the scroll.
  const observer = new MutationObserver(changed);
  observer.observe(document.body, { childList: true, subtree: true });
  addEventListener("scroll", changed, { passive: true });
  addEventListener("resize", changed);
  return () => { observer.disconnect(); removeEventListener("scroll", changed); removeEventListener("resize", changed); };
}

/** The parts on the page and the index of the one being read (the last in the reading column whose top has passed
 * the bar), as a string so the store only changes when either does. */
function snapshot() {
  const root = scope();
  if (!root) return "";
  const found = parts(root);
  const line = offset() + 48;
  let active = -1;
  found.forEach((element, index) => { if (!element.hasAttribute("data-section-aside") && element.getBoundingClientRect().top <= line) active = index; });
  const list: Part[] = found.map(element => ({ label: element.dataset.section ?? "", child: element.hasAttribute("data-section-child"), aside: element.hasAttribute("data-section-aside") }));
  return JSON.stringify({ list, active });
}

function jump(index: number) {
  const root = scope();
  const target = root ? parts(root)[index] : undefined;
  if (!target) return;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  scrollTo({ top: target.getBoundingClientRect().top + scrollY - offset(), behavior: reduce ? "auto" : "smooth" });
}

export function SectionSubnav({ label }: { label: string }) {
  const state = useSyncExternalStore(subscribe, snapshot, () => "");
  if (!state) return null;
  const { list, active } = JSON.parse(state) as { list: Part[]; active: number };
  if (!list.length) return null;
  return <SubList label={label}>
    {list.map((part, index) => <li key={`${index}-${part.label}`}>
      <SubItem on={index === active} child={part.child} onClick={() => jump(index)}>{part.label}</SubItem>
    </li>)}
  </SubList>;
}

/** The indented list under a sidebar tab, hidden in the narrow rail. */
export function SubList({ label, children }: { label: string; children: ReactNode }) {
  return <ul aria-label={label} className="mt-1 mb-1.5 ml-[1.65rem] space-y-0.5 border-l border-[#e2dbf3] pl-2.5 [[data-sidebar=rail]_&]:hidden dark:border-white/10">{children}</ul>;
}

export const subItemClass = (on: boolean, child = false) => cn(
  "relative flex w-full items-center rounded-xl py-1.5 pr-2.5 text-left text-[13.5px] transition-colors outline-none focus-visible:ring-2 focus-visible:ring-brand-400 [@media(max-height:820px)]:py-1",
  child ? "pl-5 text-[13px]" : "pl-2.5",
  on ? "bg-white/70 font-semibold text-[#4527b0] shadow-[0_1px_3px_rgb(40_10_90/0.08)] dark:bg-white/[0.07] dark:text-[#e2dbff]"
    : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900 dark:text-slate-500 dark:hover:bg-white/[0.05] dark:hover:text-white");

/** The purple tick beside the current item. */
export function SubMark({ on }: { on: boolean }) {
  return <span aria-hidden className={cn("absolute -left-[0.72rem] top-1/2 h-4 w-[2px] -translate-y-1/2 rounded-full transition-colors", on ? "bg-[#6d4ae0] dark:bg-[#a594ff]" : "bg-transparent")} />;
}

function SubItem({ on, child, onClick, children }: { on: boolean; child: boolean; onClick: () => void; children: ReactNode }) {
  return <button type="button" onClick={onClick} aria-current={on ? "location" : undefined} className={subItemClass(on, child)}>
    <SubMark on={on} />{children}
  </button>;
}

/** Under Interviews while an interview is open: its two pages, the prep sheet and the panel's feedback. */
export function InterviewSubnav() {
  const match = usePathname().match(/^\/staff\/interviews\/(\d+)\/(prep|feedback)/);
  if (!match) return null;
  const [, id, page] = match;
  return <SubList label="Interview pages">
    {([["prep", "Prep sheet"], ["feedback", "Feedback"]] as const).map(([key, label]) => <li key={key}>
      <Link href={`/staff/interviews/${id}/${key}`} aria-current={page === key ? "page" : undefined} className={subItemClass(page === key)}>
        <SubMark on={page === key} />{label}
      </Link>
    </li>)}
  </SubList>;
}
