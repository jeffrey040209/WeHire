"use client";

import { AnimatePresence, animate, motion, useMotionValue, useReducedMotion, type AnimationPlaybackControls } from "motion/react";
import { useEffect, useRef, type FocusEvent } from "react";
import { BellOff, History, X } from "lucide-react";

export type DecisionOutcome = "shortlist" | "hold" | "reject";
export type DecisionNotice = { id: number; outcome: DecisionOutcome; candidate: string; remark?: string | null };

const DURATION = 6000;
const tones: Record<DecisionOutcome, { title: string; label: string; from: string; to: string; glow: string; glyph: string[]; chip: string; quote: string }> = {
  shortlist: { title: "Candidate shortlisted", label: "Shortlist", from: "#10b981", to: "#0d9488", glow: "rgb(16 185 129 / 0.42)", glyph: ["M6.5 12.5l3.6 3.6L17.5 8.5"], chip: "bg-emerald-50 text-emerald-700 ring-emerald-200/80", quote: "border-emerald-400" },
  hold: { title: "Candidate placed on hold", label: "Hold", from: "#f59e0b", to: "#ea580c", glow: "rgb(245 158 11 / 0.42)", glyph: ["M9.5 8v8", "M14.5 8v8"], chip: "bg-amber-50 text-amber-800 ring-amber-200/80", quote: "border-amber-400" },
  reject: { title: "Candidate rejected", label: "Reject", from: "#f43f5e", to: "#db2777", glow: "rgb(244 63 94 / 0.4)", glyph: ["M8 8l8 8", "M16 8l-8 8"], chip: "bg-red-50 text-red-700 ring-red-200/80", quote: "border-red-400" },
};
// Fixed burst geometry keeps rendering pure (no randomness during render).
const SPARKS = Array.from({ length: 14 }, (_, i) => {
  const angle = (i / 14) * Math.PI * 2 + (i % 2 ? 0.2 : -0.1);
  const distance = 34 + (i % 3) * 10;
  return { x: Math.cos(angle) * distance, y: Math.sin(angle) * distance, size: i % 3 === 0 ? 7 : 5, round: i % 2 === 0, delay: 0.22 + (i % 4) * 0.025 };
});

/** Acknowledges a saved human decision. The live region stays mounted so screen readers announce it. */
export function DecisionToast({ notice, onDismiss }: { notice: DecisionNotice | null; onDismiss: () => void }) {
  return <div role="status" aria-live="polite" className="pointer-events-none fixed inset-x-0 bottom-[5.5rem] z-[70] flex justify-end px-4 sm:inset-x-auto sm:bottom-24 sm:right-6 sm:w-[26rem] sm:px-0">
    <AnimatePresence>{notice && <Toast key={notice.id} notice={notice} onDismiss={onDismiss} />}</AnimatePresence>
  </div>;
}

function Toast({ notice, onDismiss }: { notice: DecisionNotice; onDismiss: () => void }) {
  const reduce = useReducedMotion();
  const tone = tones[notice.outcome];
  const remaining = useMotionValue(1);
  const timer = useRef<AnimationPlaybackControls | null>(null);

  // The countdown drives auto-dismiss, so pausing it on hover or focus also pauses dismissal.
  useEffect(() => {
    const controls = animate(remaining, 0, { duration: DURATION / 1000, ease: "linear", onComplete: onDismiss });
    timer.current = controls;
    return () => controls.stop();
  }, [remaining, onDismiss]);
  const pause = () => timer.current?.pause();
  const resume = () => timer.current?.play();
  const blur = (event: FocusEvent<HTMLDivElement>) => { if (!event.currentTarget.contains(event.relatedTarget)) resume(); };

  return <motion.div
    initial={{ opacity: 0, x: 48, y: 24, scale: 0.9, filter: "blur(10px)" }}
    animate={{ opacity: 1, x: 0, y: 0, scale: 1, filter: "blur(0px)" }}
    exit={{ opacity: 0, x: 40, scale: 0.94, filter: "blur(6px)", transition: { duration: 0.22, ease: "easeIn" } }}
    transition={{ type: "spring", stiffness: 420, damping: 30, mass: 0.9 }}
    onMouseEnter={pause} onMouseLeave={resume} onFocus={pause} onBlur={blur}
    className="glass-solid pointer-events-auto relative w-full max-w-[26rem] overflow-hidden rounded-3xl ring-1 ring-slate-200/80"
    style={{ boxShadow: `0 28px 60px -22px ${tone.glow}, 0 12px 28px -18px rgb(15 23 42 / 0.35)` }}>
    {/* Outcome-coloured aura and top hairline. */}
    <span aria-hidden className="pointer-events-none absolute -left-16 -top-20 size-56 rounded-full opacity-70 blur-2xl" style={{ background: `radial-gradient(circle, ${tone.glow}, transparent 68%)` }} />
    <motion.span aria-hidden className="absolute inset-x-6 top-0 h-px origin-center" style={{ backgroundImage: `linear-gradient(90deg, transparent, ${tone.from}, ${tone.to}, transparent)` }}
      initial={{ scaleX: 0 }} animate={{ scaleX: 1 }} transition={{ delay: 0.15, duration: 0.6, ease: [0.22, 1, 0.36, 1] }} />
    {!reduce && <motion.span aria-hidden className="pointer-events-none absolute inset-y-0 left-0 w-1/3 -skew-x-12 bg-gradient-to-r from-transparent via-white/60 to-transparent dark:via-white/10"
      initial={{ x: "-140%" }} animate={{ x: "420%" }} transition={{ delay: 0.35, duration: 1.1, ease: "easeInOut" }} />}

    <div className="relative flex items-start gap-4 p-5 pr-14">
      <OutcomeBadge tone={tone} burst={notice.outcome === "shortlist"} reduce={!!reduce} />
      <motion.div className="min-w-0 flex-1" initial="hidden" animate="shown" variants={{ shown: { transition: { staggerChildren: 0.06, delayChildren: 0.16 } } }}>
        <motion.div variants={item} className="flex flex-wrap items-center gap-2">
          <p className="text-[0.95rem] font-semibold tracking-tight text-slate-900">{tone.title}</p>
          <span className={`rounded-full px-2 py-px text-[0.68rem] font-semibold uppercase tracking-wider ring-1 ring-inset ${tone.chip}`}>{tone.label}</span>
        </motion.div>
        <motion.p variants={item} className="mt-0.5 truncate text-sm text-slate-500" title={notice.candidate}>{notice.candidate}</motion.p>
        {notice.remark && <motion.p variants={item} className={`mt-3 line-clamp-2 rounded-r-xl border-l-2 bg-slate-50/80 px-3 py-2 text-sm leading-5 text-slate-700 ${tone.quote}`}>
          <span className="sr-only">Reason: </span>“{notice.remark}”</motion.p>}
        <motion.div variants={item} className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-slate-500">
          <span className="inline-flex items-center gap-1.5"><History aria-hidden className="size-3.5" />Saved to decision history</span>
          <span className="inline-flex items-center gap-1.5"><BellOff aria-hidden className="size-3.5" />Candidate not notified</span>
        </motion.div>
      </motion.div>
    </div>

    <button type="button" onClick={onDismiss} aria-label="Dismiss notification" className="absolute right-3 top-3 grid size-9 place-items-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500">
      <svg aria-hidden viewBox="0 0 36 36" className="absolute inset-0 -rotate-90">
        <circle cx="18" cy="18" r="16" fill="none" strokeWidth="2" className="stroke-slate-200" />
        <motion.circle cx="18" cy="18" r="16" fill="none" strokeWidth="2" strokeLinecap="round" stroke={tone.from} style={{ pathLength: remaining }} />
      </svg>
      <X aria-hidden className="relative size-4" />
    </button>
  </motion.div>;
}

const item = { hidden: { opacity: 0, y: 6 }, shown: { opacity: 1, y: 0, transition: { duration: 0.28, ease: [0.22, 1, 0.36, 1] as const } } };

function OutcomeBadge({ tone, burst, reduce }: { tone: (typeof tones)[DecisionOutcome]; burst: boolean; reduce: boolean }) {
  return <span aria-hidden className="relative grid size-12 shrink-0 place-items-center">
    {!reduce && [0, 0.22].map(delay => <motion.span key={delay} className="absolute inset-0 rounded-2xl border-2" style={{ borderColor: tone.from }}
      initial={{ scale: 0.8, opacity: 0.7 }} animate={{ scale: 2, opacity: 0 }} transition={{ delay: 0.2 + delay, duration: 1, ease: "easeOut" }} />)}
    {!reduce && burst && SPARKS.map((spark, i) => <motion.span key={i} className={spark.round ? "absolute rounded-full" : "absolute rounded-[2px]"}
      style={{ width: spark.size, height: spark.size, background: i % 3 ? tone.from : "#a78bfa" }}
      initial={{ x: 0, y: 0, scale: 0, opacity: 1, rotate: 0 }} animate={{ x: spark.x, y: spark.y, scale: [0, 1.1, 0.4], opacity: [1, 1, 0], rotate: spark.round ? 0 : 160 }}
      transition={{ delay: spark.delay, duration: 0.85, ease: [0.16, 1, 0.3, 1] }} />)}
    <motion.span className="relative grid size-12 place-items-center rounded-2xl ring-1 ring-inset ring-white/25"
      style={{ backgroundImage: `linear-gradient(135deg, ${tone.from}, ${tone.to})`, boxShadow: `0 12px 24px -10px ${tone.glow}, inset 0 1px 0 rgb(255 255 255 / 0.35)` }}
      initial={{ scale: 0, rotate: -35 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", stiffness: 520, damping: 17, delay: 0.08 }}>
      <svg viewBox="0 0 24 24" className="size-7" fill="none" stroke="white" strokeWidth={2.6} strokeLinecap="round" strokeLinejoin="round">
        {tone.glyph.map((d, i) => <motion.path key={d} d={d} initial={{ pathLength: reduce ? 1 : 0 }} animate={{ pathLength: 1 }} transition={{ delay: 0.28 + i * 0.12, duration: 0.38, ease: "easeOut" }} />)}
      </svg>
    </motion.span>
  </span>;
}
