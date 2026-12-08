"use client";

import { AnimatePresence, motion, useReducedMotion, type HTMLMotionProps, type MotionValue } from "motion/react";
import { ArrowRight, ArrowUp, ChartColumn, ChevronDown, FileText, GripVertical, Inbox, ListChecks, Minus, RotateCcw, Square, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentProps, type CSSProperties, type ReactNode, type RefObject } from "react";
import { MessageBubble, TypingIndicator } from "@/components/assistant/assistant-message";
import { MAX_PROMPT, SUGGESTIONS, type ChatMessage, type ChatPhase } from "@/components/assistant/demo-conversation";
import { LogoGlyph } from "@/components/ui/brand";
import { cn } from "@/components/ui/styles";

type DragBinding = ComponentProps<"div"> & ComponentProps<"button">;

export type PanelProps = {
  id: string;
  sheet: boolean;
  /** Desktop placement (motion values) and size; ignored for the mobile sheet. */
  x: MotionValue<number>;
  y: MotionValue<number>;
  width: number;
  height: number;
  /** Launcher centre relative to the panel, so it grows from and shrinks back into the launcher. */
  origin: string;
  dragging: boolean;
  drag: DragBinding;
  moved: boolean;
  messages: ChatMessage[];
  phase: ChatPhase;
  onSend: (text: string) => void;
  onStop: () => void;
  onMinimise: () => void;
  onClose: () => void;
  onReset: () => void;
  onAnnounce: (text: string) => void;
};

const spring = { type: "spring", stiffness: 380, damping: 32, mass: 0.9 } as const;
const SUGGESTION_STYLES: Record<string, { icon: ReactNode; tile: string; hex: string }> = {
  summary: { icon: <FileText />, tile: "from-violet-500 to-indigo-600", hex: "#8b5cf6" },
  screening: { icon: <ListChecks />, tile: "from-sky-400 to-blue-600", hex: "#0ea5e9" },
  pending: { icon: <Inbox />, tile: "from-amber-400 to-orange-600", hex: "#f59e0b" },
  workload: { icon: <ChartColumn />, tile: "from-emerald-400 to-teal-600", hex: "#10b981" },
};

function IconButton({ label, children, className, ...props }: ComponentProps<typeof motion.button> & { label: string }) {
  return <motion.button type="button" aria-label={label} title={label} whileHover={{ scale: 1.06 }} whileTap={{ scale: 0.9 }}
    className={cn("grid size-8 place-items-center rounded-full text-white/70 transition-colors hover:bg-white/15 hover:text-white [&_svg]:size-4", className)} {...props}>{children}</motion.button>;
}

function EmptyState({ onPick, disabled }: { onPick: (prompt: string) => void; disabled: boolean }) {
  return <motion.div initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.06, delayChildren: 0.06 } } }} className="flex min-h-full flex-col gap-4 pb-1 pt-1">
    {/* mt-auto (not justify-end) keeps the top reachable when the content is taller than the panel. */}
    <motion.div className="mt-auto flex flex-col items-center text-center" variants={{ hidden: { opacity: 0, y: 12, scale: 0.96 }, show: { opacity: 1, y: 0, scale: 1, transition: spring } }}>
      <span aria-hidden className="relative grid size-14 place-items-center">
        {/* Slow colour halo behind the mark. */}
        <span className="absolute -inset-2 rounded-[1.6rem] bg-[conic-gradient(from_0deg,#8b5cf6,#0ea5e9,#10b981,#f59e0b,#ec4899,#8b5cf6)] opacity-45 blur-lg motion-safe:animate-[spin_9s_linear_infinite]" />
        <span className="relative grid size-14 place-items-center rounded-[1.1rem] bg-[linear-gradient(145deg,#7c3aed,#4338ca)] text-white shadow-[0_16px_32px_-14px_rgb(79_70_229/0.8),inset_0_1px_0_rgb(255_255_255/0.3)] ring-1 ring-inset ring-white/20"><LogoGlyph className="size-14" /></span>
      </span>
      <h3 className="mt-4 text-lg font-semibold tracking-tight text-slate-900">How can I <span className="bg-gradient-to-r from-violet-600 via-indigo-500 to-sky-500 bg-clip-text text-transparent dark:from-violet-300 dark:via-indigo-300 dark:to-sky-300">help</span> today?</h3>
      <p className="mt-1 max-w-[17rem] text-[0.82rem] leading-5 text-slate-500">Applications, screening results, pending reviews and recruitment workload.</p>
    </motion.div>
    <ul className="space-y-1.5" aria-label="Suggested questions">
      {SUGGESTIONS.map(item => { const look = SUGGESTION_STYLES[item.id]; return <motion.li key={item.id} variants={{ hidden: { opacity: 0, y: 12 }, show: { opacity: 1, y: 0, transition: spring } }}>
        <motion.button type="button" disabled={disabled} onClick={() => onPick(item.prompt)} whileTap={{ scale: 0.98 }} style={{ "--c": look?.hex ?? "#8b5cf6" } as CSSProperties}
          className="group relative flex w-full items-center gap-3 overflow-hidden rounded-2xl border border-slate-200/70 bg-white px-3 py-2 text-left shadow-[0_1px_2px_rgb(28_23_29/0.04),0_6px_16px_-12px_rgb(28_23_29/0.18)] transition-[border-color,box-shadow,transform] duration-200 hover:-translate-y-px hover:border-[color-mix(in_oklab,var(--c)_45%,transparent)] hover:shadow-[0_14px_30px_-16px_var(--c)] disabled:opacity-50 dark:bg-white/[0.04]">
          <span aria-hidden className="pointer-events-none absolute inset-0 bg-[linear-gradient(100deg,color-mix(in_oklab,var(--c)_9%,transparent),transparent_60%)] opacity-0 transition-opacity duration-300 group-hover:opacity-100" />
          <span aria-hidden className={cn("relative grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br text-white shadow-[0_8px_18px_-10px_var(--c),inset_0_1px_0_rgb(255_255_255/0.35)] transition-transform duration-300 motion-safe:group-hover:-rotate-6 motion-safe:group-hover:scale-105 [&_svg]:size-[18px]", look?.tile)}>{look?.icon}</span>
          <span className="relative min-w-0 flex-1"><span className="block truncate text-[0.84rem] font-semibold text-slate-800">{item.title}</span><span className="block truncate text-xs text-slate-500">{item.hint}</span></span>
          <span aria-hidden className="relative grid size-7 shrink-0 place-items-center rounded-full text-slate-300 transition duration-200 group-hover:bg-[color-mix(in_oklab,var(--c)_14%,transparent)] group-hover:text-[var(--c)]"><ArrowRight className="size-4 transition-transform duration-200 group-hover:translate-x-0.5" /></span>
        </motion.button>
      </motion.li>; })}
    </ul>
  </motion.div>;
}

function Composer({ phase, onSend, onStop, autoFocus, field }: { phase: ChatPhase; onSend: (text: string) => void; onStop: () => void; autoFocus: boolean; field: RefObject<HTMLTextAreaElement | null> }) {
  const [draft, setDraft] = useState("");
  const hintId = useId();
  const busy = phase !== "idle";
  const ready = draft.trim().length > 0 && !busy;
  useEffect(() => { if (autoFocus) field.current?.focus({ preventScroll: true }); }, [autoFocus, field]);
  function submit() { if (!ready) return; onSend(draft); setDraft(""); }
  return <form onSubmit={event => { event.preventDefault(); submit(); }} className="relative shrink-0 px-3 pb-3">
    {/* Soft fade so the conversation slides under the floating composer. */}
    <span aria-hidden className="pointer-events-none absolute inset-x-0 -top-6 h-6 bg-gradient-to-t from-white to-transparent dark:from-[#1e1b28]" />
    <div className="rounded-[1.4rem] bg-slate-200/80 p-px shadow-[0_10px_30px_-14px_rgb(28_23_29/0.22),0_1px_2px_rgb(28_23_29/0.04)] transition-shadow focus-within:bg-[linear-gradient(120deg,#8b5cf6,#6366f1_45%,#0ea5e9)] focus-within:shadow-[0_14px_34px_-14px_rgb(99_102_241/0.55),0_0_0_4px_var(--color-brand-100)]">
    <div className="flex items-end gap-2 rounded-[calc(1.4rem-1px)] bg-white p-1.5 pl-4 dark:bg-[#1e1b28]">
      <label htmlFor={`${hintId}-field`} className="sr-only">Message the assistant</label>
      <textarea id={`${hintId}-field`} ref={field} rows={1} value={draft} maxLength={MAX_PROMPT} aria-describedby={hintId} placeholder="Ask about applications, screening…"
        onChange={event => setDraft(event.target.value)}
        onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }}
        className="field-sizing-content max-h-36 min-h-10 flex-1 resize-none bg-transparent !py-2 text-sm leading-6 text-slate-900 outline-none placeholder:text-slate-400 focus-visible:outline-none" />
      <motion.button type={busy ? "button" : "submit"} onClick={busy ? onStop : undefined} disabled={!busy && !ready} aria-label={busy ? "Stop response" : "Send message"}
        animate={{ scale: ready || busy ? 1 : 0.92 }} whileHover={ready || busy ? { scale: 1.06 } : undefined} whileTap={{ scale: 0.88 }} transition={spring}
        className={cn("relative grid size-10 shrink-0 place-items-center overflow-hidden rounded-full transition-[background-color,color,box-shadow] duration-200",
          ready || busy ? "btn-accent text-white shadow-brand" : "bg-slate-100 text-slate-400")}>
        <AnimatePresence initial={false} mode="popLayout">
          <motion.span key={busy ? "stop" : "send"} initial={{ opacity: 0, y: busy ? 0 : 10, scale: 0.6 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: busy ? 0 : -10, scale: 0.6 }} transition={spring} className="grid place-items-center">
            {busy ? <Square className="size-3.5 fill-current" /> : <ArrowUp className="size-4" strokeWidth={2.4} />}
          </motion.span>
        </AnimatePresence>
      </motion.button>
    </div>
    </div>
    <p id={hintId} className="mt-2 flex justify-center gap-2 px-1 text-[0.66rem] text-slate-400">
      <span className="hidden sm:inline">Enter to send · Shift + Enter for a new line</span>
      {draft.length > MAX_PROMPT - 200 && <span className="tabular-nums">{draft.length}/{MAX_PROMPT}</span>}
    </p>
  </form>;
}

export function AssistantPanel(props: PanelProps) {
  const { id, sheet, x, y, width, height, origin, dragging, drag, moved, messages, phase, onSend, onStop, onMinimise, onClose, onReset, onAnnounce } = props;
  const reduce = useReducedMotion();
  const titleId = useId(), moveHintId = useId();
  const log = useRef<HTMLDivElement>(null);
  const section = useRef<HTMLElement>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const pinned = useRef(true);
  // Messages already present when the panel opens stagger in; later ones animate individually.
  const [initialCount] = useState(messages.length);
  // The launcher unmounts on open; on the sheet (no auto-focused composer) focus the panel itself.
  useEffect(() => { if (sheet) section.current?.focus({ preventScroll: true }); }, [sheet]);
  const lastText = messages.at(-1)?.text.length ?? 0;

  useEffect(() => {
    const element = log.current;
    if (element && pinned.current && messages.length > 0) element.scrollTo({ top: element.scrollHeight, behavior: reduce || phase === "streaming" ? "auto" : "smooth" });
  }, [messages.length, lastText, phase, reduce]);

  const panelMotion: Pick<HTMLMotionProps<"section">, "initial" | "animate" | "exit"> = sheet
    ? { initial: { y: "100%" }, animate: { y: 0 }, exit: { y: "100%", transition: { type: "spring", stiffness: 420, damping: 40 } } }
    : { initial: { opacity: 0, scale: 0.4, filter: "blur(8px)" }, animate: { opacity: 1, scale: 1, filter: "blur(0px)", transitionEnd: { filter: "none" } }, exit: { opacity: 0, scale: 0.4, filter: "blur(6px)", transition: { duration: 0.22, ease: [0.4, 0, 1, 1] } } };

  return <>
    {sheet && <motion.div aria-hidden initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onMinimise} className="fixed inset-0 z-40 bg-[rgb(12_8_14/0.35)] backdrop-blur-[2px]" />}
    <motion.section ref={section} tabIndex={-1} id={id} role="dialog" aria-modal={false} aria-labelledby={titleId}
      {...panelMotion} transition={{ ...spring, opacity: { duration: 0.2 } }}
      onKeyDown={event => { if (event.key === "Escape") { event.stopPropagation(); onMinimise(); } }}
      style={sheet ? undefined : { x, y, width, height, transformOrigin: origin }}
      className={cn("glass-solid fixed z-50 flex flex-col overflow-hidden text-slate-900 shadow-[0_30px_70px_-28px_rgb(28_23_29/0.4),0_2px_8px_rgb(28_23_29/0.06)] focus:outline-none",
        sheet ? "inset-x-0 bottom-0 h-[min(88dvh,44rem)] rounded-t-[1.75rem] pb-[env(safe-area-inset-bottom)]" : "left-0 top-0 rounded-[1.6rem]",
        dragging && "shadow-[0_32px_80px_-24px_rgb(28_23_29/0.45)] ring-2 ring-brand-200")}>

      {/* Header banner: deep violet with a soft aurora; the chat body sits on top as a rounded sheet. */}
      <div className="relative shrink-0 overflow-hidden bg-[linear-gradient(135deg,#1e1452_0%,#3b1d8f_48%,#5b21b6_100%)] pb-6 text-white">
        <span aria-hidden className="pointer-events-none absolute -right-10 -top-16 size-48 rounded-full bg-fuchsia-500/40 blur-3xl" />
        <span aria-hidden className="pointer-events-none absolute -left-12 top-6 size-40 rounded-full bg-sky-500/30 blur-3xl" />
        <span aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(rgb(255_255_255/0.14)_1px,transparent_1px)] [background-size:16px_16px] [mask-image:linear-gradient(to_bottom,black,transparent_85%)]" />
        <header className="relative flex items-center gap-2 px-3 pb-3 pt-3">
          {sheet && <span aria-hidden className="absolute left-1/2 top-1.5 h-1 w-10 -translate-x-1/2 rounded-full bg-white/35" />}
          {!sheet && <>
            <button type="button" aria-label="Move assistant panel" aria-describedby={moveHintId} {...drag}
              className={cn("grid h-9 w-6 shrink-0 touch-none place-items-center rounded-lg text-white/40 transition-colors hover:bg-white/10 hover:text-white/80", dragging ? "cursor-grabbing bg-white/10 text-white/80" : "cursor-grab")}>
              <GripVertical className="size-4" />
            </button>
            <span id={moveHintId} className="sr-only">Drag to move, or use the arrow keys. Hold Shift to move faster.</span>
          </>}
          {/* The title area is also a pointer drag surface on desktop (the grip button is the keyboard handle). */}
          <div {...(sheet ? {} : { onPointerDown: drag.onPointerDown, onPointerMove: drag.onPointerMove, onPointerUp: drag.onPointerUp, onPointerCancel: drag.onPointerCancel })}
            className={cn("flex min-w-0 flex-1 select-none items-center gap-3", !sheet && "touch-none", !sheet && (dragging ? "cursor-grabbing" : "cursor-grab"), sheet && "pl-1 pt-2")}>
            <span aria-hidden className="relative shrink-0">
              <span className="grid size-11 place-items-center rounded-[0.95rem] bg-white/12 shadow-[0_10px_24px_-10px_rgb(0_0_0/0.5),inset_0_1px_0_rgb(255_255_255/0.25)] ring-1 ring-inset ring-white/20 backdrop-blur"><LogoGlyph className="size-10" /></span>
              <span className="absolute -bottom-0.5 -right-0.5 grid size-3.5 place-items-center rounded-full bg-[#2c1a72]"><span className="size-2 rounded-full bg-amber-300 shadow-[0_0_8px_rgb(252_211_77/0.9)]" /></span>
            </span>
            <div className="min-w-0">
              <h2 id={titleId} className="truncate text-[0.95rem] font-semibold tracking-tight text-white">WeHire Assistant</h2>
              <p className="truncate text-xs text-white/60">Recruitment copilot · preview</p>
            </div>
          </div>
          <div className={cn("flex shrink-0 items-center gap-0.5 rounded-full bg-white/10 p-0.5 ring-1 ring-inset ring-white/15 backdrop-blur", sheet && "mt-2")}>
            <AnimatePresence initial={false}>
              {moved && <motion.span key="reset" initial={{ opacity: 0, scale: 0.6, width: 0 }} animate={{ opacity: 1, scale: 1, width: "auto" }} exit={{ opacity: 0, scale: 0.6, width: 0 }} transition={spring} className="overflow-hidden">
                <IconButton label="Reset position" onClick={onReset}><RotateCcw /></IconButton>
              </motion.span>}
            </AnimatePresence>
            <IconButton label="Minimise assistant" onClick={onMinimise}>{sheet ? <ChevronDown /> : <Minus />}</IconButton>
            <IconButton label="Close and clear conversation" onClick={onClose} className="hover:bg-red-500/25 hover:text-white"><X /></IconButton>
          </div>
        </header>
        <div role="note" title="Replies are synthetic examples. No recruitment records are read and nothing is sent or saved." className="relative mx-3 flex items-center gap-2 rounded-full bg-white/[0.08] px-3 py-1.5 text-[0.7rem] leading-4 text-white/85 ring-1 ring-inset ring-white/15 backdrop-blur">
          <span aria-hidden className="relative grid size-2 shrink-0 place-items-center"><span className="absolute inset-0 rounded-full bg-amber-300/60 motion-safe:animate-ping" /><span className="size-1.5 rounded-full bg-amber-300" /></span>
          <p className="min-w-0"><span className="font-semibold text-white">UI preview — backend not connected.</span> <span className="text-white/60">Synthetic replies only.</span></p>
        </div>
      </div>

      {/* Chat body: a rounded sheet overlapping the banner. */}
      <div className="relative -mt-4 flex min-h-0 flex-1 flex-col rounded-t-[1.35rem] bg-white dark:bg-[#1e1b28] shadow-[0_-8px_24px_-12px_rgb(0_0_0/0.25)]">
        <span aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-40 rounded-b-[inherit] bg-[radial-gradient(80%_100%_at_0%_100%,color-mix(in_oklab,#0ea5e9_7%,transparent),transparent_70%)]" />
      <div ref={log} onScroll={event => { const el = event.currentTarget; pinned.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80; }}
        className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-4 pt-4 [mask-image:linear-gradient(to_bottom,transparent,black_18px)]">
        {messages.length === 0 && phase === "idle" ? <EmptyState onPick={prompt => { onSend(prompt); /* the suggestion unmounts: keep focus inside the panel */ (sheet ? section.current : field.current)?.focus({ preventScroll: true }); }} disabled={phase !== "idle"} /> :
          <ol role="log" aria-live="polite" aria-busy={phase !== "idle"} aria-label="Conversation" className="flex flex-col gap-5">
            <li aria-hidden className="flex items-center gap-3 text-[0.65rem] font-medium uppercase tracking-[0.14em] text-slate-400"><span className="h-px flex-1 bg-slate-200/80" />Today<span className="h-px flex-1 bg-slate-200/80" /></li>
            {messages.map((message, index) => <MessageBubble key={message.id} message={message} delay={index < initialCount ? Math.min(index, 8) * 0.05 : 0} onAnnounce={onAnnounce} />)}
            <AnimatePresence>{phase === "typing" && <TypingIndicator key="typing" />}</AnimatePresence>
          </ol>}
      </div>

      <Composer phase={phase} onSend={onSend} onStop={onStop} autoFocus={!sheet} field={field} />
      </div>
    </motion.section>
  </>;
}
