"use client";

import { AnimatePresence, motion } from "motion/react";
import { useEffect } from "react";
import { CheckCircle2, PauseCircle, X, XCircle } from "lucide-react";
import { cn } from "@/components/ui/styles";

export type DecisionOutcome = "shortlist" | "hold" | "reject";
export type DecisionNotice = { id: number; outcome: DecisionOutcome; candidate: string };

const DURATION = 5000;
const styles: Record<DecisionOutcome, { title: string; Icon: typeof CheckCircle2; icon: string; ring: string; bar: string }> = {
  shortlist: { title: "Candidate shortlisted", Icon: CheckCircle2, icon: "bg-emerald-500/15 text-emerald-400", ring: "bg-emerald-400/40", bar: "from-emerald-400 to-teal-300" },
  hold: { title: "Candidate placed on hold", Icon: PauseCircle, icon: "bg-amber-500/15 text-amber-400", ring: "bg-amber-400/40", bar: "from-amber-400 to-orange-300" },
  reject: { title: "Candidate rejected", Icon: XCircle, icon: "bg-rose-500/15 text-rose-400", ring: "bg-rose-400/40", bar: "from-rose-400 to-pink-300" },
};

/** Acknowledges a saved human decision. The live region stays mounted so screen readers announce it. */
export function DecisionToast({ notice, onDismiss }: { notice: DecisionNotice | null; onDismiss: () => void }) {
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(onDismiss, DURATION);
    return () => clearTimeout(timer);
  }, [notice, onDismiss]);

  return <div role="status" aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex justify-center sm:inset-x-auto sm:right-6 sm:bottom-6">
    <AnimatePresence>{notice && (() => {
      const { title, Icon, icon, ring, bar } = styles[notice.outcome];
      return <motion.div key={notice.id}
        initial={{ opacity: 0, y: 40, scale: 0.9, filter: "blur(8px)" }}
        animate={{ opacity: 1, y: 0, scale: 1, filter: "blur(0px)" }}
        exit={{ opacity: 0, y: 12, scale: 0.96, filter: "blur(4px)" }}
        transition={{ type: "spring", stiffness: 380, damping: 26 }}
        className="pointer-events-auto relative w-full max-w-sm overflow-hidden rounded-2xl bg-[#1c171d]/92 text-white shadow-2xl ring-1 ring-white/10 backdrop-blur-xl">
        <div className="flex items-start gap-3 p-4 pr-11">
          <span className="relative mt-0.5 grid size-10 shrink-0 place-items-center">
            <motion.span aria-hidden className={cn("absolute inset-0 rounded-full", ring)} initial={{ scale: 0.6, opacity: 0.9 }} animate={{ scale: 1.9, opacity: 0 }} transition={{ duration: 0.9, delay: 0.15, ease: "easeOut" }} />
            <motion.span className={cn("relative grid size-10 place-items-center rounded-full", icon)} initial={{ scale: 0, rotate: -90 }} animate={{ scale: 1, rotate: 0 }} transition={{ type: "spring", stiffness: 500, damping: 18, delay: 0.08 }}>
              <Icon aria-hidden className="size-5" />
            </motion.span>
          </span>
          <motion.div className="min-w-0" initial={{ opacity: 0, x: 8 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: 0.14, duration: 0.25 }}>
            <p className="text-sm font-semibold">{title}</p>
            <p className="mt-0.5 truncate text-xs text-white/70">{notice.candidate}</p>
            <p className="mt-1.5 text-xs leading-5 text-white/50">Decision and reason saved to history. The candidate is not notified.</p>
          </motion.div>
        </div>
        <button type="button" onClick={onDismiss} aria-label="Dismiss notification" className="absolute right-2.5 top-2.5 grid size-7 place-items-center rounded-lg text-white/50 transition hover:bg-white/10 hover:text-white"><X aria-hidden className="size-4" /></button>
        <motion.span aria-hidden className={cn("absolute inset-x-0 bottom-0 h-0.5 origin-left bg-gradient-to-r", bar)}
          initial={{ scaleX: 1 }} animate={{ scaleX: 0 }} transition={{ duration: DURATION / 1000, ease: "linear" }} />
      </motion.div>;
    })()}</AnimatePresence>
  </div>;
}
