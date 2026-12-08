"use client";

import { AnimatePresence, motion, useReducedMotion, type HTMLMotionProps, type MotionValue } from "motion/react";
import { ArrowRight, ArrowUp, ChartColumn, ChevronDown, FileText, GripVertical, Inbox, Info, ListChecks, Minus, RotateCcw, Square, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentProps, type ReactNode, type RefObject } from "react";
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
const SUGGESTION_ICONS: Record<string, ReactNode> = { summary: <FileText />, screening: <ListChecks />, pending: <Inbox />, workload: <ChartColumn /> };

function IconButton({ label, children, className, ...props }: ComponentProps<typeof motion.button> & { label: string }) {
  return <motion.button type="button" aria-label={label} title={label} whileHover={{ scale: 1.06 }} whileTap={{ scale: 0.9 }}
    className={cn("grid size-8 place-items-center rounded-full text-slate-500 transition-colors hover:bg-white hover:text-slate-900 hover:shadow-sm dark:hover:bg-white/10 [&_svg]:size-4", className)} {...props}>{children}</motion.button>;
}

function EmptyState({ onPick, disabled }: { onPick: (prompt: string) => void; disabled: boolean }) {
  return <motion.div initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.06, delayChildren: 0.06 } } }} className="flex min-h-full flex-col gap-5 pb-1 pt-3">
    {/* mt-auto (not justify-end) keeps the top reachable when the content is taller than the panel. */}
    <motion.div className="mt-auto flex flex-col items-center text-center" variants={{ hidden: { opacity: 0, y: 12, scale: 0.96 }, show: { opacity: 1, y: 0, scale: 1, transition: spring } }}>
      <span aria-hidden className="btn-accent grid size-14 place-items-center rounded-[1.1rem] text-white shadow-[0_14px_30px_-12px_var(--color-accent-glow)] ring-[6px] ring-brand-50"><LogoGlyph className="size-14" /></span>
      <h3 className="mt-4 text-lg font-semibold tracking-tight text-slate-900">How can I help today?</h3>
      <p className="mt-1 max-w-[17rem] text-[0.82rem] leading-5 text-slate-500">Applications, screening results, pending reviews and recruitment workload.</p>
    </motion.div>
    <ul className="space-y-1.5" aria-label="Suggested questions">
      {SUGGESTIONS.map(item => <motion.li key={item.id} variants={{ hidden: { opacity: 0, y: 12 }, show: { opacity: 1, y: 0, transition: spring } }}>
        <motion.button type="button" disabled={disabled} onClick={() => onPick(item.prompt)} whileTap={{ scale: 0.98 }}
          className="group flex w-full items-center gap-3 rounded-2xl border border-slate-200/70 bg-white/70 px-3 py-2.5 text-left shadow-[0_1px_2px_rgb(28_23_29/0.04)] transition-[border-color,box-shadow,background-color,transform] duration-200 hover:-translate-y-px hover:border-brand-200 hover:bg-white hover:shadow-[0_10px_24px_-16px_var(--color-accent-glow)] disabled:opacity-50 dark:bg-white/[0.04] dark:hover:bg-white/[0.07]">
          <span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600 transition-colors group-hover:bg-brand-100 [&_svg]:size-[18px]">{SUGGESTION_ICONS[item.id]}</span>
          <span className="min-w-0 flex-1"><span className="block truncate text-[0.84rem] font-semibold text-slate-800">{item.title}</span><span className="block truncate text-xs text-slate-500">{item.hint}</span></span>
          <ArrowRight aria-hidden className="size-4 shrink-0 -translate-x-1 text-slate-300 opacity-0 transition duration-200 group-hover:translate-x-0 group-hover:text-brand-500 group-hover:opacity-100" />
        </motion.button>
      </motion.li>)}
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
    <span aria-hidden className="pointer-events-none absolute inset-x-0 -top-6 h-6 bg-gradient-to-t from-[var(--color-surface-solid)] to-transparent" />
    <div className="flex items-end gap-2 rounded-[1.35rem] border border-slate-200/80 bg-white p-1.5 pl-4 shadow-[0_10px_30px_-14px_rgb(28_23_29/0.22),0_1px_2px_rgb(28_23_29/0.04)] transition focus-within:border-brand-300 focus-within:shadow-[0_12px_32px_-14px_var(--color-accent-glow),0_0_0_4px_var(--color-brand-100)] dark:bg-white/[0.06]">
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

      {/* Subtle accent wash behind the header; single soft gradient, no animation. */}
      <span aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-36 bg-[radial-gradient(120%_100%_at_0%_0%,color-mix(in_oklab,var(--color-accent)_13%,transparent),transparent_65%)]" />
      <header className="relative flex shrink-0 items-center gap-2 px-3 pb-2 pt-3">
        {sheet && <span aria-hidden className="absolute left-1/2 top-1.5 h-1 w-10 -translate-x-1/2 rounded-full bg-slate-300" />}
        {!sheet && <>
          <button type="button" aria-label="Move assistant panel" aria-describedby={moveHintId} {...drag}
            className={cn("grid h-9 w-6 shrink-0 touch-none place-items-center rounded-lg text-slate-300 transition-colors hover:bg-slate-100 hover:text-slate-600", dragging ? "cursor-grabbing bg-slate-100 text-slate-600" : "cursor-grab")}>
            <GripVertical className="size-4" />
          </button>
          <span id={moveHintId} className="sr-only">Drag to move, or use the arrow keys. Hold Shift to move faster.</span>
        </>}
        {/* The title area is also a pointer drag surface on desktop (the grip button is the keyboard handle). */}
        <div {...(sheet ? {} : { onPointerDown: drag.onPointerDown, onPointerMove: drag.onPointerMove, onPointerUp: drag.onPointerUp, onPointerCancel: drag.onPointerCancel })}
          className={cn("flex min-w-0 flex-1 select-none items-center gap-3", !sheet && "touch-none", !sheet && (dragging ? "cursor-grabbing" : "cursor-grab"), sheet && "pl-1 pt-2")}>
          <span aria-hidden className="relative shrink-0">
            <span className="btn-accent grid size-10 place-items-center rounded-[0.9rem] text-white shadow-[0_10px_22px_-10px_var(--color-accent-glow)] ring-1 ring-inset ring-white/20"><LogoGlyph className="size-10" /></span>
            <span className="absolute -bottom-0.5 -right-0.5 size-3 rounded-full bg-amber-400 ring-2 ring-[var(--color-surface-solid)]" />
          </span>
          <div className="min-w-0">
            <h2 id={titleId} className="truncate text-[0.95rem] font-semibold tracking-tight text-slate-900">WeHire Assistant</h2>
            <p className="truncate text-xs text-slate-500">Recruitment copilot · preview</p>
          </div>
        </div>
        <div className={cn("flex shrink-0 items-center gap-0.5 rounded-full bg-slate-100/80 p-0.5 ring-1 ring-inset ring-slate-200/60", sheet && "mt-2")}>
          <AnimatePresence initial={false}>
            {moved && <motion.span key="reset" initial={{ opacity: 0, scale: 0.6, width: 0 }} animate={{ opacity: 1, scale: 1, width: "auto" }} exit={{ opacity: 0, scale: 0.6, width: 0 }} transition={spring} className="overflow-hidden">
              <IconButton label="Reset position" onClick={onReset}><RotateCcw /></IconButton>
            </motion.span>}
          </AnimatePresence>
          <IconButton label="Minimise assistant" onClick={onMinimise}>{sheet ? <ChevronDown /> : <Minus />}</IconButton>
          <IconButton label="Close and clear conversation" onClick={onClose} className="hover:bg-red-50 hover:text-red-600"><X /></IconButton>
        </div>
      </header>

      <div role="note" title="Replies are synthetic examples. No recruitment records are read and nothing is sent or saved." className="relative mx-3 mb-0.5 flex shrink-0 items-center gap-2 rounded-full bg-amber-50/80 px-3 py-1.5 text-[0.7rem] leading-4 text-amber-900 ring-1 ring-inset ring-amber-200/70">
        <Info aria-hidden className="size-3.5 shrink-0" />
        <p className="min-w-0"><span className="font-semibold">UI preview — backend not connected.</span> <span className="text-amber-800/80">Synthetic replies only.</span></p>
      </div>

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
    </motion.section>
  </>;
}
