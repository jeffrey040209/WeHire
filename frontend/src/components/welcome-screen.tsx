"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { motion } from "motion/react";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { PointerEvent as ReactPointerEvent, WheelEvent as ReactWheelEvent } from "react";
import { PLACE, STOPS } from "@/components/landing/stops";
import { Brand } from "@/components/ui/brand";
import { cn } from "@/components/ui/styles";

const LandingCanvas = dynamic(() => import("@/components/landing/landing-canvas"), { ssr: false });

const COPY: { title: string; body: string }[] = [
  { title: "Hiring decisions, backed by evidence.", body: "Follow one hire through WeHire, from the vacancy your team proposes to the offer your new colleague signs." },
  { title: "It starts with an approved vacancy.", body: "A hiring manager proposes the role. WeHire drafts the job description, scorecard and salary range, and HR approves it before it opens." },
  { title: "Every application, read against the role.", body: "Each resume is screened on the scorecard's criteria, and every score points back to the lines in the resume that earned it." },
  { title: "The strongest candidates rise.", body: "Rubric scores sort the whole pool at once. Open any score to see the evidence behind it, then shortlist with confidence." },
  { title: "The invite goes out from WeHire.", body: "HR books the panel and sends the invitation from their own Gmail, with the Google Meet link and the calendar event in it." },
  { title: "Hiring managers rate. HR sees it all.", body: "After the call, each hiring manager rates the candidate through a personal link. No one sees the others' ratings until they submit their own." },
  { title: "One offer, signed and on record.", body: "Send the offer from WeHire, follow the reply, and move your new hire to the Hired lane with every step on record." },
  { title: "Your whole hiring road, in one place.", body: "Sign in to your company's workspace, or create a candidate account to apply and follow your application." },
];

const REDUCED = "(prefers-reduced-motion: reduce)";
function watchMotion(onChange: () => void) {
  const query = window.matchMedia(REDUCED);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

const ring = "focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#c4b5fd]";
const primary = cn("inline-flex h-12 items-center rounded-full bg-white px-8 text-[1rem] font-semibold text-[#1b1030] shadow-[0_0_0_1px_rgb(255_255_255/0.6),0_18px_40px_-14px_rgb(196_181_253/0.8)] transition duration-300 hover:-translate-y-0.5 hover:shadow-[0_0_0_1px_rgb(255_255_255/0.8),0_24px_50px_-14px_rgb(196_181_253/0.95)]", ring);
const secondary = cn("inline-flex h-12 items-center rounded-full px-6 text-[1rem] font-medium text-white/85 ring-1 ring-inset ring-white/20 backdrop-blur-sm transition duration-300 hover:bg-white/[0.07] hover:text-white hover:ring-white/35", ring);

function Actions() {
  return <div className="mt-9 flex flex-col items-start gap-3 sm:flex-row sm:items-center">
    <Link href="/sign-in" className={primary}>Sign in</Link>
    <Link href="/sign-up" className={secondary}>Create a candidate account</Link>
  </div>;
}

const where = {
  left: "lg:inset-x-auto lg:bottom-auto lg:left-16 lg:top-1/2 lg:w-[34rem] lg:-translate-y-1/2",
  right: "lg:inset-x-auto lg:bottom-auto lg:right-40 lg:top-1/2 lg:w-[29rem] lg:-translate-y-1/2 xl:right-48",
};

/** The copy for the stop the camera is at: plain type over the scene, on the side away from its station. */
function StopCopy({ stop, still, onTravel, onStart }: { stop: number; still: boolean; onTravel: () => void; onStart: () => void }) {
  const copy = COPY[stop];
  const last = STOPS.length - 1;
  const Heading = stop === 0 ? "h1" : "h2";
  const rise = (order: number) => ({
    initial: still ? { opacity: 0 } : { opacity: 0, y: 26, filter: "blur(8px)" },
    animate: still ? { opacity: 1 } : { opacity: 1, y: 0, filter: "blur(0px)" },
    transition: { duration: still ? 0.2 : 0.85, delay: still ? 0 : 0.05 + order * 0.09, ease: [0.16, 1, 0.3, 1] as const },
  });
  return <div className={cn("pointer-events-none absolute inset-x-6 bottom-[max(3rem,8svh)] sm:inset-x-10", where[PLACE[stop]])}>
    <div className="pointer-events-auto">
      <motion.div {...rise(0)}>
        <Heading className={cn("text-balance font-semibold tracking-[-0.045em] text-white",
          stop === 0 ? "text-[clamp(2.75rem,6.2vw,5.6rem)] leading-[0.98]" : "text-[clamp(2.2rem,4.4vw,4rem)] leading-[1.02]")}>
          {copy.title}
        </Heading>
      </motion.div>
      <motion.p {...rise(1)} className="mt-6 max-w-[30rem] text-pretty text-[1.075rem] leading-[1.7] text-white/70 sm:text-[1.15rem]">
        {copy.body}
      </motion.p>
      {(stop === 0 || stop === last) && <motion.div {...rise(2)}>
        <Actions />
        {stop === 0 && <button type="button" onClick={onTravel} className={cn("mt-7 hidden items-center gap-3 rounded-full py-1 pr-2 text-[0.85rem] text-white/60 transition hover:text-white lg:inline-flex", ring)}>
          <span aria-hidden className="relative block h-px w-10 overflow-hidden bg-white/20">
            {!still && <motion.span className="absolute inset-y-0 left-0 w-3 bg-[#c4b5fd]" animate={{ x: [-12, 40] }} transition={{ duration: 1.8, repeat: Infinity, ease: "easeInOut" }} />}
          </span>
          Scroll to travel the road, move the pointer to look around
        </button>}
        {stop === last && <>
          <p className="mt-6 text-[0.85rem] text-white/60">Staff accounts are created by your company administrator.</p>
          <button type="button" onClick={onStart} className={cn("mt-5 inline-flex items-center gap-2.5 rounded-full py-1 pr-2 text-[0.9rem] font-medium text-white/75 transition hover:text-white", ring)}>
            <span aria-hidden className="size-2 rounded-full bg-[#ffc4a3] shadow-[0_0_10px_2px_rgb(255_196_163/0.6)]" />
            Back to the start
          </button>
        </>}
      </motion.div>}
    </div>
  </div>;
}

export function WelcomeScreen() {
  // Server and first client render assume motion, so hydration matches; then the real preference applies.
  const still = useSyncExternalStore(watchMotion, () => window.matchMedia(REDUCED).matches, () => false);
  const scroller = useRef<HTMLElement>(null);
  const [active, setActive] = useState(0);
  // The stop the camera has reached (null while travelling); undefined until the 3D scene reports, or if it can't run.
  const [arrived, setArrived] = useState<number | null | undefined>(undefined);
  const shown = arrived === undefined ? active : arrived;
  const wheelAt = useRef(0);
  const swipe = useRef<{ x: number; y: number } | null>(null);

  const go = useCallback((index: number) => {
    const element = scroller.current;
    if (!element) return;
    const target = Math.min(STOPS.length - 1, Math.max(0, index));
    element.scrollTo({ top: target * element.clientHeight, behavior: window.matchMedia(REDUCED).matches ? "auto" : "smooth" });
  }, []);
  const here = useCallback(() => {
    const element = scroller.current;
    return element ? Math.round(element.scrollTop / Math.max(1, element.clientHeight)) : 0;
  }, []);

  // Travel the road from the keyboard, wherever focus is (except in controls that use the keys).
  useEffect(() => {
    function travel(event: KeyboardEvent) {
      if (event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable]")) return;
      if (event.key === " " && target?.closest("button, a")) return;
      const step = ["ArrowDown", "ArrowRight", "PageDown"].includes(event.key) || (event.key === " " && !event.shiftKey) ? 1
        : ["ArrowUp", "ArrowLeft", "PageUp"].includes(event.key) || (event.key === " " && event.shiftKey) ? -1 : 0;
      if (step) { event.preventDefault(); go(here() + step); return; }
      if (event.key === "Home" || event.key === "End") { event.preventDefault(); go(event.key === "Home" ? 0 : STOPS.length - 1); }
    }
    window.addEventListener("keydown", travel);
    return () => window.removeEventListener("keydown", travel);
  }, [go, here]);

  function track() {
    const next = Math.min(STOPS.length - 1, here());
    if (next !== active) setActive(next);
  }
  // Sideways wheels and swipes travel the road too.
  function wheel(event: ReactWheelEvent) {
    if (Math.abs(event.deltaX) < 24 || Math.abs(event.deltaX) < Math.abs(event.deltaY) || Date.now() - wheelAt.current < 700) return;
    wheelAt.current = Date.now();
    go(here() + (event.deltaX > 0 ? 1 : -1));
  }
  function down(event: ReactPointerEvent) { if (event.pointerType === "touch") swipe.current = { x: event.clientX, y: event.clientY }; }
  function up(event: ReactPointerEvent) {
    const start = swipe.current;
    swipe.current = null;
    if (!start) return;
    const dx = event.clientX - start.x, dy = event.clientY - start.y;
    if (Math.abs(dx) > 60 && Math.abs(dx) > Math.abs(dy) * 1.4) go(here() + (dx < 0 ? 1 : -1));
  }

  const side = shown === null ? null : PLACE[shown];
  return <main id="main" ref={scroller} onScroll={track} onWheel={wheel} onPointerDown={down} onPointerUp={up}
    className="fixed inset-0 z-10 snap-y snap-mandatory overflow-y-auto overflow-x-hidden bg-[#0d0820] text-white [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
    <div aria-hidden className="pointer-events-none fixed inset-0 bg-[radial-gradient(70%_50%_at_60%_30%,rgb(124_58_237/0.22),transparent_70%),radial-gradient(40%_35%_at_92%_4%,rgb(246_217_200/0.08),transparent_70%)]" />
    <LandingCanvas scroller={scroller} still={still} onSelect={go} onStop={setArrived} />

    {/* One snap point per stop: scrolling drives the journey along the road. */}
    {STOPS.map(name => <div key={name} aria-hidden className="pointer-events-none h-svh snap-start snap-always" />)}

    {/* Shade behind the copy (below it on small screens, beside it on wide ones), so it reads over the scene without a box. */}
    <div aria-hidden className={cn("pointer-events-none fixed inset-0 z-10 bg-[linear-gradient(0deg,rgb(13_8_32/0.92)_0%,rgb(13_8_32/0.55)_32%,transparent_58%)] transition-opacity duration-700 lg:hidden", side ? "opacity-100" : "opacity-0")} />
    <div aria-hidden className={cn("pointer-events-none fixed inset-0 z-10 hidden bg-[linear-gradient(90deg,rgb(13_8_32/0.85)_0%,rgb(13_8_32/0.5)_34%,transparent_56%)] transition-opacity duration-700 lg:block", side === "left" ? "opacity-100" : "opacity-0")} />
    <div aria-hidden className={cn("pointer-events-none fixed inset-0 z-10 hidden bg-[linear-gradient(270deg,rgb(13_8_32/0.85)_0%,rgb(13_8_32/0.5)_34%,transparent_56%)] transition-opacity duration-700 lg:block", side === "right" ? "opacity-100" : "opacity-0")} />

    <div className="pointer-events-none fixed inset-0 z-10">
      {shown !== null && <StopCopy key={shown} stop={shown} still={still} onTravel={() => go(1)} onStart={() => go(0)} />}
    </div>

    <header className="fixed inset-x-0 top-0 z-20 flex items-center justify-between px-6 py-5 sm:px-10 lg:px-16">
      <button type="button" onClick={() => go(0)} aria-label="WeHire, back to the start" className={cn("rounded-xl", ring)}>
        <Brand inverted />
      </button>
      <Link href="/sign-in" className={cn("inline-flex h-10 items-center rounded-full px-5 text-[0.95rem] font-medium text-white/85 ring-1 ring-inset ring-white/20 backdrop-blur-md transition hover:bg-white/[0.07] hover:text-white", ring)}>
        Sign in
      </Link>
    </header>

    {/* The roadmap rail: where you are on the road, and a way to jump to any stage. */}
    <nav aria-label="Hiring roadmap" className="fixed right-6 top-1/2 z-20 hidden -translate-y-1/2 lg:block xl:right-10">
      <ol className="flex flex-col gap-1">
        {STOPS.map((name, index) => <li key={name}>
          <button type="button" onClick={() => go(index)} aria-current={index === active ? "step" : undefined}
            className="group flex h-8 w-full items-center justify-end gap-3 rounded-full pl-3 text-right focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#c4b5fd]">
            <span className={cn("text-[0.82rem] transition duration-300", index === active ? "text-white" : "text-white/0 group-hover:text-white/60 group-focus-visible:text-white/60")}>{name}</span>
            <span className={cn("h-px rounded-full transition-all duration-500", index === active ? "w-10 bg-[#c4b5fd]" : "w-4 bg-white/30 group-hover:w-6 group-hover:bg-white/60")} />
          </button>
        </li>)}
      </ol>
    </nav>
  </main>;
}
