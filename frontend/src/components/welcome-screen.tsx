"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { motion } from "motion/react";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { ReactNode } from "react";
import { Brand } from "@/components/ui/brand";
import { cn } from "@/components/ui/styles";

const LandingCanvas = dynamic(() => import("@/components/landing/landing-canvas"), { ssr: false });

type Scene = { name: string; title: string; body: string };
const SCENES: Scene[] = [
  { name: "Overview", title: "Hiring decisions, backed by evidence.", body: "WeHire reads every application against the role, builds each interview from the scorecard, and keeps every rating on record until the offer is signed." },
  { name: "Screening", title: "Every application, read against the role.", body: "Resumes are screened on the criteria your hiring manager approved, and each score points back to the lines in the resume that earned it." },
  { name: "Scoring", title: "The strongest candidates rise.", body: "Rubric scores sort the whole pool at once. Open any score to see the evidence behind it, then decide who moves forward." },
  { name: "Interviews", title: "Interviews built from the scorecard.", body: "Questions are drafted from the approved scorecard. Hiring managers rate each candidate after the interview, and HR sees every rating in one place." },
  { name: "Pipeline", title: "One board, from application to offer.", body: "Every candidate sits in a lane: applied, screened, interviewing, offered, hired. Nothing moves without a record of why." },
  { name: "Get started", title: "Hire with the evidence in hand.", body: "Sign in to your company's workspace, or create a candidate account to apply and follow your application." },
];

const REDUCED = "(prefers-reduced-motion: reduce)";
function watchMotion(onChange: () => void) {
  const query = window.matchMedia(REDUCED);
  query.addEventListener("change", onChange);
  return () => query.removeEventListener("change", onChange);
}

const primary = "inline-flex h-12 items-center rounded-full bg-white px-8 text-[1rem] font-semibold text-[#1b1030] shadow-[0_0_0_1px_rgb(255_255_255/0.6),0_18px_40px_-14px_rgb(196_181_253/0.8)] transition duration-300 hover:-translate-y-0.5 hover:shadow-[0_0_0_1px_rgb(255_255_255/0.8),0_24px_50px_-14px_rgb(196_181_253/0.95)] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#c4b5fd]";
const secondary = "inline-flex h-12 items-center rounded-full px-6 text-[1rem] font-medium text-white/85 ring-1 ring-inset ring-white/20 backdrop-blur-sm transition duration-300 hover:bg-white/[0.07] hover:text-white hover:ring-white/35 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#c4b5fd]";

function Actions() {
  return <div className="mt-9 flex flex-col items-start gap-3 sm:flex-row sm:items-center">
    <Link href="/sign-in" className={primary}>Sign in</Link>
    <Link href="/sign-up" className={secondary}>Create a candidate account</Link>
  </div>;
}

/** One slide's copy: rises into place while its scene is on screen. */
function Copy({ index, active, still, children }: { index: number; active: boolean; still: boolean; children?: ReactNode }) {
  const scene = SCENES[index];
  const Heading = index === 0 ? "h1" : "h2";
  const shown = { opacity: 1, y: 0, filter: "blur(0px)" };
  const hidden = still ? { opacity: 0, y: 0, filter: "blur(0px)" } : { opacity: 0, y: 28, filter: "blur(8px)" };
  const step = (order: number) => ({ duration: still ? 0.2 : 0.9, delay: active && !still ? 0.12 + order * 0.09 : 0, ease: [0.16, 1, 0.3, 1] as const });
  return <div className="max-w-[34rem]">
    <motion.div initial={hidden} animate={active ? shown : hidden} transition={step(0)}>
      <Heading className={cn("text-balance font-semibold tracking-[-0.045em] text-white", index === 0 ? "text-[clamp(2.75rem,6.2vw,5.6rem)] leading-[0.98]" : "text-[clamp(2.2rem,4.6vw,4rem)] leading-[1.02]")}>
        {scene.title}
      </Heading>
    </motion.div>
    <motion.p className="mt-6 max-w-[30rem] text-pretty text-[1.075rem] leading-[1.7] text-white/70 sm:text-[1.15rem]" initial={hidden} animate={active ? shown : hidden} transition={step(1)}>
      {scene.body}
    </motion.p>
    {children && <motion.div initial={hidden} animate={active ? shown : hidden} transition={step(2)}>{children}</motion.div>}
  </div>;
}

export function WelcomeScreen() {
  // Server and first client render assume motion, so hydration matches; then the real preference applies.
  const still = useSyncExternalStore(watchMotion, () => window.matchMedia(REDUCED).matches, () => false);
  const scroller = useRef<HTMLElement>(null);
  const [active, setActive] = useState(0);

  // Page through the scenes from the keyboard, wherever focus is (except in controls that use the keys).
  useEffect(() => {
    function page(event: KeyboardEvent) {
      const element = scroller.current;
      if (!element || event.defaultPrevented || event.altKey || event.ctrlKey || event.metaKey) return;
      if ((event.target as HTMLElement | null)?.closest("input, textarea, select, [contenteditable]")) return;
      if (event.key === " " && (event.target as HTMLElement | null)?.closest("button, a")) return;
      const here = Math.round(element.scrollTop / Math.max(1, element.clientHeight));
      const next = ["ArrowDown", "PageDown", " "].includes(event.key) ? here + (event.shiftKey && event.key === " " ? -1 : 1)
        : ["ArrowUp", "PageUp"].includes(event.key) ? here - 1
        : event.key === "Home" ? 0 : event.key === "End" ? SCENES.length - 1 : null;
      if (next === null) return;
      event.preventDefault();
      const target = Math.min(SCENES.length - 1, Math.max(0, next));
      element.scrollTo({ top: target * element.clientHeight, behavior: window.matchMedia(REDUCED).matches ? "auto" : "smooth" });
    }
    window.addEventListener("keydown", page);
    return () => window.removeEventListener("keydown", page);
  }, []);

  function track() {
    const element = scroller.current;
    if (!element) return;
    const next = Math.min(SCENES.length - 1, Math.round(element.scrollTop / Math.max(1, element.clientHeight)));
    if (next !== active) setActive(next);
  }
  function go(index: number) {
    const element = scroller.current;
    element?.scrollTo({ top: index * element.clientHeight, behavior: still ? "auto" : "smooth" });
  }

  return <main id="main" ref={scroller} onScroll={track}
    className="fixed inset-0 z-10 snap-y snap-mandatory overflow-y-auto overflow-x-hidden bg-[#0d0820] text-white [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
    {/* Atmosphere behind the 3D layer: violet light from below, a faint warm glow top right. */}
    <div aria-hidden className="pointer-events-none fixed inset-0 bg-[radial-gradient(70%_55%_at_68%_72%,rgb(124_58_237/0.32),transparent_70%),radial-gradient(40%_35%_at_90%_4%,rgb(246_217_200/0.1),transparent_70%),radial-gradient(55%_45%_at_6%_8%,rgb(42_20_88/0.85),transparent_70%)]" />
    <LandingCanvas scroller={scroller} still={still} />

    <header className="fixed inset-x-0 top-0 z-20 flex items-center justify-between px-6 py-5 sm:px-10 lg:px-16">
      <button type="button" onClick={() => go(0)} aria-label="WeHire, back to the top" className="rounded-xl focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#c4b5fd]">
        <Brand inverted />
      </button>
      <Link href="/sign-in" className="inline-flex h-10 items-center rounded-full px-5 text-[0.95rem] font-medium text-white/85 ring-1 ring-inset ring-white/20 backdrop-blur-md transition hover:bg-white/[0.07] hover:text-white focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#c4b5fd]">
        Sign in
      </Link>
    </header>

    {/* Scene rail: where you are in the story, and a way to jump. */}
    <nav aria-label="Sections" className="fixed right-6 top-1/2 z-20 hidden -translate-y-1/2 lg:block xl:right-10">
      <ol className="flex flex-col gap-1">
        {SCENES.map((scene, index) => <li key={scene.name}>
          <button type="button" onClick={() => go(index)} aria-current={index === active ? "step" : undefined}
            className="group flex h-8 w-full items-center justify-end gap-3 rounded-full pl-3 text-right focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#c4b5fd]">
            <span className={cn("text-[0.82rem] transition duration-300", index === active ? "text-white" : "text-white/0 group-hover:text-white/60 group-focus-visible:text-white/60")}>{scene.name}</span>
            <span className={cn("h-px rounded-full transition-all duration-500", index === active ? "w-10 bg-[#c4b5fd]" : "w-4 bg-white/30 group-hover:w-6 group-hover:bg-white/60")} />
          </button>
        </li>)}
      </ol>
    </nav>

    {SCENES.map((scene, index) => <section key={scene.name} aria-label={index === 0 ? undefined : scene.name}
      className="relative z-10 flex h-svh snap-start snap-always items-end px-6 pb-[max(4.5rem,11svh)] sm:px-10 lg:items-center lg:px-16 lg:pb-0">
      <Copy index={index} active={index === active} still={still}>
        {index === 0 && <Actions />}
        {index === SCENES.length - 1 && <>
          <Actions />
          <p className="mt-6 text-[0.85rem] text-white/60">Staff accounts are created by your company administrator.</p>
        </>}
      </Copy>
      {index === 0 && <motion.button type="button" onClick={() => go(1)}
        className="absolute bottom-8 left-14 hidden flex-row-reverse items-center gap-3 rounded-full px-2 py-1 text-[0.8rem] text-white/60 transition hover:text-white focus-visible:outline-2 focus-visible:outline-[#c4b5fd] lg:flex"
        initial={still ? false : { opacity: 0 }} animate={{ opacity: active === 0 ? 1 : 0 }} transition={{ delay: still ? 0 : 1.4, duration: 0.8 }}>
        See how it works
        <span aria-hidden className="relative block h-9 w-px overflow-hidden bg-white/15">
          {!still && <motion.span className="absolute inset-x-0 top-0 h-3 bg-[#c4b5fd]" animate={{ y: [-12, 36] }} transition={{ duration: 1.8, repeat: Infinity, ease: "easeInOut" }} />}
        </span>
      </motion.button>}
    </section>)}
  </main>;
}
