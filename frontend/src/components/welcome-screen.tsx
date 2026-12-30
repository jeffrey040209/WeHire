"use client";

import Link from "next/link";
import { motion, useMotionValue, useReducedMotion, useSpring, useTransform } from "motion/react";
import type { PointerEvent } from "react";
import { EvidenceField, SCAN } from "@/components/ui/evidence-field";

/* Same 32×32 chevron geometry as the app's LogoGlyph (components/ui/brand.tsx). */
const REAR = "M12.5 9H16.1L19.5 18.15L22.9 9H26.5L21.3 23H17.7Z";
const FRONT = "M5.5 9H9.1L12.5 18.15L15.9 9H19.5L14.3 23H10.7Z";

/** The W mark: drawn stroke by stroke, then filled, in a glass tile that tilts toward the pointer. */
function Mark({ still, tiltX, tiltY }: { still: boolean; tiltX: ReturnType<typeof useSpring>; tiltY: ReturnType<typeof useSpring> }) {
  const start = SCAN.delay + SCAN.duration * 0.55;
  const draw = (delay: number) => still ? {} : {
    initial: { pathLength: 0, fillOpacity: 0 },
    animate: { pathLength: 1, fillOpacity: 1 },
    transition: { pathLength: { delay, duration: 0.9, ease: [0.65, 0, 0.35, 1] as const }, fillOpacity: { delay: delay + 0.7, duration: 0.5 } },
  };
  return <motion.div className="relative" style={{ rotateX: tiltX, rotateY: tiltY, transformPerspective: 700 }}
    initial={still ? false : { opacity: 0, scale: 0.84, filter: "blur(12px)" }}
    animate={{ opacity: 1, scale: 1, filter: "blur(0px)" }}
    transition={{ delay: start - 0.25, duration: 0.9, ease: [0.16, 1, 0.3, 1] }}>
    {/* Halo that breathes slowly behind the tile. */}
    <motion.span aria-hidden className="absolute -inset-16 rounded-full bg-[radial-gradient(circle,rgb(124_58_237/0.55),transparent_65%)] blur-2xl"
      animate={still ? undefined : { opacity: [0.55, 0.85, 0.55], scale: [0.96, 1.04, 0.96] }}
      transition={{ duration: 7, repeat: Infinity, ease: "easeInOut" }} />
    <div className="relative grid size-28 place-items-center overflow-hidden rounded-[2rem] bg-[linear-gradient(150deg,#8B5CF6_0%,#6D28D9_45%,#2A1458_100%)] shadow-[inset_0_1px_0_rgb(255_255_255/0.35),inset_0_-1px_0_rgb(0_0_0/0.3),0_0_0_1px_rgb(196_181_253/0.25),0_30px_60px_-20px_rgb(124_58_237/0.7)] sm:size-32">
      <span aria-hidden className="absolute inset-0 bg-[radial-gradient(120%_70%_at_30%_0%,rgb(255_255_255/0.32),transparent_55%)]" />
      <svg aria-hidden viewBox="0 0 32 32" className="relative size-full">
        <motion.path d={REAR} fill="white" stroke="white" strokeWidth={0.35} strokeLinejoin="round" style={{ opacity: 0.55 }} {...draw(start + 0.15)} />
        <motion.path d={FRONT} fill="white" stroke="white" strokeWidth={0.35} strokeLinejoin="round" {...draw(start)} />
      </svg>
    </div>
  </motion.div>;
}

export function WelcomeScreen() {
  const still = useReducedMotion() ?? false;
  const pointerX = useMotionValue(0);
  const pointerY = useMotionValue(0);
  const tiltY = useSpring(useTransform(pointerX, [-1, 1], [-9, 9]), { stiffness: 120, damping: 18 });
  const tiltX = useSpring(useTransform(pointerY, [-1, 1], [7, -7]), { stiffness: 120, damping: 18 });
  function follow(event: PointerEvent<HTMLElement>) {
    if (still || event.pointerType !== "mouse") return;
    pointerX.set((event.clientX / window.innerWidth) * 2 - 1);
    pointerY.set((event.clientY / window.innerHeight) * 2 - 1);
  }
  const reveal = SCAN.delay + SCAN.duration * 0.55 + 0.6;
  const rise = (delay: number) => still ? {} : {
    initial: { opacity: 0, y: 18, filter: "blur(8px)" },
    animate: { opacity: 1, y: 0, filter: "blur(0px)" },
    transition: { delay, duration: 0.8, ease: [0.16, 1, 0.3, 1] as const },
  };

  return <main id="main" onPointerMove={follow} onPointerLeave={() => { pointerX.set(0); pointerY.set(0); }}
    className="fixed inset-0 z-10 flex flex-col overflow-hidden bg-[#120B22] text-white">
    {/* Atmosphere: violet light rising from the field, a faint warm glow from the top right. */}
    <div aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(60%_45%_at_50%_78%,rgb(124_58_237/0.38),transparent_70%),radial-gradient(40%_35%_at_88%_6%,rgb(246_217_200/0.12),transparent_70%),radial-gradient(50%_40%_at_8%_10%,rgb(42_20_88/0.9),transparent_70%)]" />
    <EvidenceField still={still} className="h-[40vh]" />

    <div className="relative flex flex-1 flex-col items-center justify-center px-6 pb-[18vh] text-center">
      <Mark still={still} tiltX={tiltX} tiltY={tiltY} />

      <h1 className="mt-10 text-[clamp(3.5rem,11vw,7.5rem)] font-semibold leading-[0.95] tracking-[-0.055em]">
        <span className="sr-only">WeHire</span>
        <span aria-hidden className="inline-flex overflow-hidden pb-[0.08em]">
          {"WeHire".split("").map((letter, index) => <motion.span key={index} className={index < 2 ? "text-white" : "text-[#C4B5FD]"}
            initial={still ? false : { y: "105%" }} animate={{ y: "0%" }}
            transition={{ delay: reveal + index * 0.055, duration: 0.85, ease: [0.16, 1, 0.3, 1] }}>{letter}</motion.span>)}
        </span>
      </h1>

      <motion.p className="mt-5 max-w-md text-lg leading-8 text-white/70 sm:text-xl" {...rise(reveal + 0.45)}>
        Hiring decisions, backed by evidence.
      </motion.p>

      <motion.div className="mt-10 flex flex-col items-center gap-3 sm:flex-row" {...rise(reveal + 0.65)}>
        <Link href="/sign-in" className="inline-flex h-12 items-center rounded-full bg-white px-8 text-[1rem] font-semibold text-[#1B1030] shadow-[0_0_0_1px_rgb(255_255_255/0.6),0_18px_40px_-14px_rgb(196_181_253/0.8)] transition duration-300 hover:-translate-y-0.5 hover:shadow-[0_0_0_1px_rgb(255_255_255/0.8),0_24px_50px_-14px_rgb(196_181_253/0.95)] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#C4B5FD]">
          Sign in
        </Link>
        <Link href="/sign-up" className="inline-flex h-12 items-center rounded-full px-6 text-[1rem] font-medium text-white/80 ring-1 ring-inset ring-white/15 backdrop-blur-sm transition duration-300 hover:bg-white/[0.06] hover:text-white hover:ring-white/30 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#C4B5FD]">
          Create a candidate account
        </Link>
      </motion.div>
    </div>

    <motion.p className="relative pb-7 text-center text-xs text-white/90 dark:text-slate-400" {...rise(reveal + 0.9)}>
      Staff accounts are created by your company administrator.
    </motion.p>
  </main>;
}
