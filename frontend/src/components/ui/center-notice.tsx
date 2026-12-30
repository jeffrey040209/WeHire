"use client";

import { AnimatePresence, animate, motion, useMotionValue, useReducedMotion, type AnimationPlaybackControls } from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

const DURATION = 4500;

export type CenterMessage = { title: string; text?: string; sticky?: boolean };
type Shown = CenterMessage & { id: number };

/**
 * A confirmation shown in a small window in the middle of the screen (e.g. "Invitation sent").
 * Closes by itself after a few seconds unless sticky; hover or focus pauses it; Esc, the backdrop or Done closes it.
 * Returns [show, element]: render the element once, call show() after an action succeeds.
 */
export function useCenterNotice(initial: CenterMessage | null = null) {
  const [message, setMessage] = useState<Shown | null>(() => initial && { ...initial, id: 0 });
  const show = useCallback((next: CenterMessage) => setMessage({ ...next, id: Date.now() }), []);
  const close = useCallback(() => setMessage(null), []);
  const element = typeof document === "undefined" ? null : createPortal(
    <AnimatePresence>{message && <Window key={message.id} message={message} onClose={close} />}</AnimatePresence>, document.body);
  return [show, element] as const;
}

function Window({ message, onClose }: { message: Shown; onClose: () => void }) {
  const reduce = useReducedMotion();
  const remaining = useMotionValue(1);
  const timer = useRef<AnimationPlaybackControls | null>(null);
  const done = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    done.current?.focus({ preventScroll: true });
    const key = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [onClose]);
  useEffect(() => {
    if (message.sticky) return;
    const controls = animate(remaining, 0, { duration: DURATION / 1000, ease: "linear", onComplete: onClose });
    timer.current = controls;
    return () => controls.stop();
  }, [message.sticky, remaining, onClose]);
  const pause = () => timer.current?.pause();
  const resume = () => timer.current?.play();

  return <div className="fixed inset-0 z-[80] grid place-items-center p-4">
    <motion.div aria-hidden onClick={onClose} className="absolute inset-0 bg-[#1c171d]/25 backdrop-blur-[2px] dark:bg-black/45"
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0, transition: { duration: 0.18 } }} />
    <motion.div role="alertdialog" aria-modal="true" aria-labelledby={`notice-${message.id}`} aria-describedby={message.text ? `notice-text-${message.id}` : undefined}
      onMouseEnter={pause} onMouseLeave={resume} onFocus={pause}
      initial={reduce ? { opacity: 0 } : { opacity: 0, scale: 0.9, y: 12 }} animate={{ opacity: 1, scale: 1, y: 0 }}
      exit={{ opacity: 0, scale: 0.96, transition: { duration: 0.16, ease: "easeIn" } }}
      transition={{ type: "spring", stiffness: 420, damping: 30 }}
      className="glass-solid relative w-full max-w-sm overflow-hidden rounded-3xl px-6 pt-7 pb-5 text-center">
      <span aria-hidden className="relative mx-auto grid size-14 place-items-center">
        {!reduce && <motion.span className="absolute inset-0 rounded-full border-2 border-[#7b5cf0]"
          initial={{ scale: 0.8, opacity: 0.7 }} animate={{ scale: 1.8, opacity: 0 }} transition={{ delay: 0.15, duration: 0.9, ease: "easeOut" }} />}
        <motion.span className="relative grid size-14 place-items-center rounded-full bg-linear-135 from-[#7b5cf0] to-[#4c2fb8] shadow-[inset_0_1px_0_rgb(255_255_255/0.35)]"
          initial={reduce ? false : { scale: 0 }} animate={{ scale: 1 }} transition={{ type: "spring", stiffness: 520, damping: 18, delay: 0.05 }}>
          <svg viewBox="0 0 24 24" className="size-7" fill="none" stroke="white" strokeWidth={2.6} strokeLinecap="round" strokeLinejoin="round">
            <motion.path d="M6.5 12.5l3.6 3.6L17.5 8.5" initial={{ pathLength: reduce ? 1 : 0 }} animate={{ pathLength: 1 }} transition={{ delay: 0.22, duration: 0.36, ease: "easeOut" }} />
          </svg>
        </motion.span>
      </span>
      <p id={`notice-${message.id}`} className="mt-4 text-lg font-semibold tracking-tight text-slate-900 dark:text-white">{message.title}</p>
      {message.text && <p id={`notice-text-${message.id}`} className="mt-1.5 text-sm leading-6 text-slate-600 dark:text-slate-500">{message.text}</p>}
      <button ref={done} type="button" onClick={onClose}
        className="mt-5 inline-flex h-10 min-w-28 items-center justify-center rounded-full bg-[#1c171d] px-5 text-sm font-semibold text-white transition hover:bg-black focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:bg-white dark:text-[#1c171d] dark:hover:bg-white/90">Done</button>
      <button type="button" onClick={onClose} aria-label="Close" className="absolute top-3 right-3 grid size-9 place-items-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-white/10 dark:hover:text-white">
        {!message.sticky && <svg aria-hidden viewBox="0 0 36 36" className="absolute inset-0 -rotate-90">
          <circle cx="18" cy="18" r="16" fill="none" strokeWidth="2" className="stroke-slate-200 dark:stroke-white/10" />
          <motion.circle cx="18" cy="18" r="16" fill="none" strokeWidth="2" strokeLinecap="round" stroke="#7b5cf0" style={{ pathLength: remaining }} />
        </svg>}
        <X aria-hidden className="relative size-4" />
      </button>
    </motion.div>
  </div>;
}
