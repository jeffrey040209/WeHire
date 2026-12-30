"use client";

import { useSyncExternalStore } from "react";
import { cn } from "@/components/ui/styles";

/** The parts of an application review staff jump to most, in page order. The review marks them with data-review
 * (DISC and IQ are the assessment cards, marked data-artifact); a part the application doesn't have is left out. */
const PARTS = [
  { key: "recommendation", label: "AI recommendation", selector: '[data-review="recommendation"]' },
  { key: "disc", label: "DISC", selector: '[data-artifact="disc"]' },
  { key: "iq", label: "IQ test", selector: '[data-artifact="iq"]' },
  { key: "interview", label: "Interview", selector: '[data-review="interview"]' },
];

const scope = () => document.querySelector<HTMLElement>("[data-review-scope]");

/** Where the content starts under the sticky decision bar, so a part lands just below it. */
function offset() {
  const bar = document.querySelector('[aria-label="Application decision"]');
  return (bar ? bar.getBoundingClientRect().bottom : 0) + 16;
}

function subscribe(changed: () => void) {
  // The review loads in parts and its cards open and close, so watch the page as well as the scroll.
  const observer = new MutationObserver(changed);
  observer.observe(document.body, { childList: true, subtree: true });
  addEventListener("scroll", changed, { passive: true });
  addEventListener("resize", changed);
  return () => { observer.disconnect(); removeEventListener("scroll", changed); removeEventListener("resize", changed); };
}

/** "present,keys|active": the parts on the page, and the one being read (the last whose top has passed the bar). */
function snapshot() {
  const root = scope();
  if (!root) return "";
  const present = PARTS.filter(part => root.querySelector(part.selector)?.getClientRects().length);
  const line = offset() + 48;
  const active = present.filter(part => root.querySelector(part.selector)!.getBoundingClientRect().top <= line).at(-1);
  return `${present.map(part => part.key).join(",")}|${active?.key ?? ""}`;
}

function jump(selector: string) {
  const target = scope()?.querySelector(selector);
  if (!target) return;
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  scrollTo({ top: target.getBoundingClientRect().top + scrollY - offset(), behavior: reduce ? "auto" : "smooth" });
}

/** Under Applications in the sidebar while an application is open: jump to its recommendation, DISC, IQ or interview. */
export function ReviewSubnav() {
  const state = useSyncExternalStore(subscribe, snapshot, () => "");
  const [list, active] = state.split("|");
  const present = PARTS.filter(part => list?.split(",").includes(part.key));
  if (!present.length) return null;
  return <ul aria-label="Application sections" className="mt-1 mb-1.5 ml-[1.65rem] space-y-0.5 border-l border-[#e2dbf3] pl-2.5 [[data-sidebar=rail]_&]:hidden dark:border-white/10">
    {present.map(part => {
      const on = part.key === active;
      return <li key={part.key}>
        <button type="button" onClick={() => jump(part.selector)} aria-current={on ? "location" : undefined}
          className={cn("relative flex w-full items-center rounded-xl px-2.5 py-1.5 text-left text-[13.5px] transition-colors outline-none focus-visible:ring-2 focus-visible:ring-brand-400",
            on ? "bg-white/70 font-semibold text-[#4527b0] shadow-[0_1px_3px_rgb(40_10_90/0.08)] dark:bg-white/[0.07] dark:text-[#e2dbff]"
              : "text-slate-600 hover:bg-slate-100/80 hover:text-slate-900 dark:text-slate-500 dark:hover:bg-white/[0.05] dark:hover:text-white")}>
          <span aria-hidden className={cn("absolute -left-[0.72rem] top-1/2 h-4 w-[2px] -translate-y-1/2 rounded-full transition-colors", on ? "bg-[#6d4ae0] dark:bg-[#a594ff]" : "bg-transparent")} />
          {part.label}
        </button>
      </li>;
    })}
  </ul>;
}
