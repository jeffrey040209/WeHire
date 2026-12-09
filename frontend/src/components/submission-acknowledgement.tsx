"use client";

import Link from "next/link";
import { useEffect, useId, useRef } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Brain, Check, FileText, Fingerprint, X } from "lucide-react";
import { buttonClass } from "@/components/ui/styles";

const serif = { fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' } as const;
const ease = [0.22, 1, 0.36, 1] as const;
const ITEMS = [
  { label: "Resume", icon: FileText, status: "Received" },
  { label: "DISC result", icon: Fingerprint, status: "Processed" },
  { label: "IQ result", icon: Brain, status: "Processed" },
];

/** Remembers per browser that the candidate has seen the acknowledgement for an application. */
export const acknowledgementKey = (applicationId: number) => `wehire.acknowledged.${applicationId}`;

/**
 * Centred confirmation shown once every required document is uploaded and the DISC and IQ
 * screenshots have been interpreted successfully. Staff review happens afterwards.
 */
export function SubmissionAcknowledgement({ open, onClose, applicationId, roleTitle }: {
  open: boolean; onClose: () => void; applicationId: number; roleTitle?: string;
}) {
  return <AnimatePresence>{open && <Surface onClose={onClose} applicationId={applicationId} roleTitle={roleTitle} />}</AnimatePresence>;
}

function Surface({ onClose, applicationId, roleTitle }: {
  onClose: () => void; applicationId: number; roleTitle?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId(), bodyId = useId();
  const reduce = useReducedMotion();
  const received = new Date().toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });

  useEffect(() => {
    const dialog = ref.current; if (!dialog) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!dialog.open) dialog.showModal();
    // Land on the heading rather than the close button, so nothing looks pre-selected and the title is announced.
    dialog.querySelector<HTMLElement>("[data-initial-focus]")?.focus();
    const root = document.documentElement, overflow = root.style.overflow;
    root.style.overflow = "hidden";
    return () => { if (dialog.open) dialog.close(); root.style.overflow = overflow; previous?.focus(); };
  }, []);

  const step = (delay: number) => ({ initial: { opacity: 0, y: reduce ? 0 : 10 }, animate: { opacity: 1, y: 0 }, transition: { duration: reduce ? 0 : 0.5, delay: reduce ? 0 : delay, ease } });

  return <dialog ref={ref} aria-labelledby={titleId} aria-describedby={bodyId} onCancel={e => { e.preventDefault(); onClose(); }}
    className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-y-auto bg-transparent p-0 text-slate-900">
    <motion.div aria-hidden onClick={onClose} className="fixed inset-0 bg-[rgb(12_8_14/0.5)] backdrop-blur-md"
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }} />
    <div className="pointer-events-none relative grid min-h-full place-items-center p-4 sm:p-6">
      <motion.section
        initial={{ opacity: 0, y: 24, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 10, scale: 0.98, transition: { duration: 0.18 } }}
        transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 320, damping: 30 }}
        className="glass-solid pointer-events-auto relative w-full max-w-[30rem] overflow-hidden rounded-[2rem] text-center">
        {/* Hairline accent along the top edge. */}
        <div aria-hidden className="absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-brand-500 via-brand-400 to-emerald-500" />
        <button type="button" onClick={onClose} aria-label="Close" className="absolute right-4 top-4 grid size-9 place-items-center rounded-xl text-slate-400 transition hover:bg-slate-100 hover:text-slate-700">
          <X aria-hidden className="size-5" />
        </button>

        <div className="px-7 pb-7 pt-10 sm:px-10 sm:pb-9 sm:pt-12">
          <Seal reduce={!!reduce} />

          <motion.p {...step(0.35)} className="mt-6 text-[11px] font-semibold uppercase tracking-[0.22em] text-emerald-700 dark:text-emerald-300">Application received</motion.p>
          <motion.h2 {...step(0.42)} id={titleId} tabIndex={-1} data-initial-focus style={serif} className="mt-2 outline-none text-[1.9rem] leading-tight tracking-tight text-slate-900">Thank you for applying</motion.h2>
          <motion.p {...step(0.5)} id={bodyId} className="mx-auto mt-3 max-w-sm text-sm leading-6 text-slate-600">
            All of your documents{roleTitle ? <> for <span className="font-semibold text-slate-800">{roleTitle}</span></> : null} have been received and processed.
            Our recruitment team will review your application and contact you about the next step.
          </motion.p>

          <motion.div {...step(0.6)} className="mt-7 rounded-2xl border border-slate-200/80 bg-white/60 text-left dark:bg-white/[0.03]">
            <ul className="divide-y divide-slate-200/70">
              {ITEMS.map(({ label, icon: Icon, status }, i) => (
                <li key={label} className="flex items-center gap-3 px-4 py-3">
                  <Icon aria-hidden strokeWidth={1.6} className="size-4 shrink-0 text-slate-400" />
                  <span className="flex-1 text-sm font-medium text-slate-700">{label}</span>
                  <motion.span initial={{ opacity: 0, scale: reduce ? 1 : 0.6 }} animate={{ opacity: 1, scale: 1 }}
                    transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 420, damping: 20, delay: 0.75 + i * 0.12 }}
                    className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-0.5 text-[11px] font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-200/70 dark:bg-emerald-400/10 dark:text-emerald-300 dark:ring-emerald-400/20">
                    <Check aria-hidden strokeWidth={3} className="size-3" />{status}
                  </motion.span>
                </li>
              ))}
            </ul>
            <div className="flex items-center justify-between gap-3 border-t border-dashed border-slate-300/80 px-4 py-3 text-xs text-slate-500">
              <span>Reference <span className="font-semibold tabular-nums text-slate-700">#{String(applicationId).padStart(5, "0")}</span></span>
              <span suppressHydrationWarning className="tabular-nums">{received}</span>
            </div>
          </motion.div>

          <motion.div {...step(0.9)} className="mt-7 flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-center">
            <button type="button" onClick={onClose} className={buttonClass({ variant: "secondary", className: "h-11 rounded-xl px-5" })}>Stay on this page</button>
            <Link href="/candidate" onClick={onClose} className={buttonClass({ className: "h-11 rounded-xl px-5" })}>Back to my applications</Link>
          </motion.div>
        </div>
      </motion.section>
    </div>
  </dialog>;
}

/** Check mark drawn inside a double ring, with one soft ripple. */
export function Seal({ reduce }: { reduce: boolean }) {
  return <div aria-hidden className="relative mx-auto grid size-20 place-items-center">
    {!reduce && <motion.span className="absolute inset-0 rounded-full ring-2 ring-emerald-400/50"
      initial={{ scale: 0.8, opacity: 0.8 }} animate={{ scale: 1.6, opacity: 0 }} transition={{ duration: 1.4, delay: 0.45, ease: "easeOut" }} />}
    <motion.span className="absolute inset-0 rounded-full bg-gradient-to-b from-emerald-50 to-white ring-1 ring-emerald-200 dark:from-emerald-400/15 dark:to-transparent dark:ring-emerald-400/30"
      initial={{ scale: reduce ? 1 : 0.5, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 260, damping: 18, delay: 0.1 }} />
    <span className="absolute inset-[7px] rounded-full border border-dashed border-emerald-300/80 dark:border-emerald-400/30" />
    <motion.span className="relative grid size-12 place-items-center rounded-full bg-gradient-to-b from-emerald-500 to-emerald-600 shadow-[0_10px_24px_-8px_rgb(5_150_105/0.6)]"
      initial={{ scale: reduce ? 1 : 0 }} animate={{ scale: 1 }} transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 380, damping: 16, delay: 0.22 }}>
      <svg viewBox="0 0 24 24" className="size-6" fill="none" stroke="white" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round">
        <motion.path d="M5 12.5l4.5 4.5L19 7.5" initial={{ pathLength: reduce ? 1 : 0 }} animate={{ pathLength: 1 }} transition={{ duration: reduce ? 0 : 0.45, delay: reduce ? 0 : 0.42, ease }} />
      </svg>
    </motion.span>
  </div>;
}
