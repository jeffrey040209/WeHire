"use client";

import { AnimatePresence, motion, useReducedMotion, type HTMLMotionProps, type MotionValue } from "motion/react";
import { ArrowRight, ArrowUp, ChartColumn, Check, ChevronDown, FileText, GripVertical, Inbox, ListChecks, MessageSquareText, Minus, RotateCcw, Square, SquarePen, X } from "lucide-react";
import { useEffect, useId, useRef, useState, type ComponentProps, type CSSProperties, type ReactNode, type RefObject } from "react";
import { MessageBubble, ThinkingIndicator } from "@/components/assistant/assistant-message";
import type { Thinking } from "@/components/assistant/thinking";
import { MAX_PROMPT, SUGGESTIONS, type AssistantAction, type ChatMessage, type ChatPhase } from "@/components/assistant/contracts";
import { LogoGlyph } from "@/components/ui/brand";
import { cn } from "@/components/ui/styles";

type DragBinding = ComponentProps<"div"> & ComponentProps<"button">;

export type ConversationHistory = {
  items: { id: number; created_at: string; title?: string | null; last_at?: string | null }[];
  current: number | null;
  disabled: boolean;
  error: string;
  onSelect: (id: number) => void;
  onNew: () => void;
};

type HistoryItem = ConversationHistory["items"][number];

function parse(value: string) {
  const date = new Date(value.includes("T") ? value : value.replace(" ", "T"));
  return Number.isNaN(date.getTime()) ? null : date;
}
/** Whole days between the date and today (0 = today). */
function daysAgo(date: Date) {
  const day = new Date(date); day.setHours(0, 0, 0, 0);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  return Math.round((today.getTime() - day.getTime()) / 86_400_000);
}
const clock = (date: Date) => date.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
const dayMonth = (date: Date) => date.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(date.getFullYear() !== new Date().getFullYear() ? { year: "numeric" } : {}) });
const lastActive = (item: HistoryItem) => item.last_at ?? item.created_at;

/** "Today, 4:08 PM", "Yesterday, 9:12 AM" or "3 Dec, 2:30 PM"; falls back to the raw value. */
function when(value: string) {
  const date = parse(value);
  if (!date) return value;
  const diff = daysAgo(date);
  return `${diff === 0 ? "Today" : diff === 1 ? "Yesterday" : dayMonth(date)}, ${clock(date)}`;
}

/** The time beside a row, always with the clock: "4:18 PM" today and yesterday, "Mon, 4:18 PM" this week,
 * then "18 Dec, 4:18 PM". */
function shortWhen(value: string) {
  const date = parse(value);
  if (!date) return "";
  const diff = daysAgo(date);
  const day = diff <= 1 ? "" : date >= weekStart(0) ? date.toLocaleDateString("en-US", { weekday: "short" }) : dayMonth(date);
  return day ? `${day}, ${clock(date)}` : clock(date);
}

/** Monday 00:00 of this week (weeksBack 0) or of an earlier week. */
function weekStart(weeksBack: number) {
  const start = new Date(); start.setHours(0, 0, 0, 0);
  start.setDate(start.getDate() - ((start.getDay() + 6) % 7) - 7 * weeksBack);
  return start;
}

/** Sections by last activity: Today, Yesterday, This week, Last week, Earlier this month, then by month. */
function groupOf(value: string) {
  const date = parse(value);
  if (!date) return "Earlier";
  const diff = daysAgo(date);
  const now = new Date();
  if (diff <= 0) return "Today";
  if (diff === 1) return "Yesterday";
  if (date >= weekStart(0)) return "This week";
  if (date >= weekStart(1)) return "Last week";
  if (date.getFullYear() === now.getFullYear() && date.getMonth() === now.getMonth()) return "Earlier this month";
  return date.toLocaleDateString("en-GB", { month: "long", ...(date.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
}

function grouped(items: HistoryItem[]) {
  const groups: { label: string; items: HistoryItem[] }[] = [];
  for (const item of items) {
    const label = groupOf(lastActive(item));
    const last = groups.at(-1);
    if (last?.label === label) last.items.push(item); else groups.push({ label, items: [item] });
  }
  return groups;
}

function ConversationBar({ history }: { history: ConversationHistory }) {
  const [open, setOpen] = useState(false);
  const menuId = useId();
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const current = history.items.find(item => item.id === history.current);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", outside);
    root.current?.querySelector<HTMLButtonElement>("[data-current='true'], [role='menuitemradio']")?.focus({ preventScroll: true });
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  const closeMenu = () => { setOpen(false); trigger.current?.focus({ preventScroll: true }); };
  const onMenuKey = (event: React.KeyboardEvent<HTMLDivElement>) => {
    if (!open) return;
    if (event.key === "Escape") { event.stopPropagation(); closeMenu(); return; }
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    const items = [...(root.current?.querySelectorAll<HTMLButtonElement>("[role='menuitemradio']") ?? [])];
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    items[(index + (event.key === "ArrowDown" ? 1 : -1) + items.length) % items.length]?.focus();
  };
  return <div ref={root} onKeyDown={onMenuKey} className="relative z-20 shrink-0 px-3 pb-1 pt-3">
    <div className="flex items-center gap-2">
      <button ref={trigger} type="button" aria-haspopup="menu" aria-expanded={open} aria-controls={menuId} disabled={history.disabled || !history.items.length} onClick={() => setOpen(value => !value)}
        className={cn("group flex h-11 min-w-0 flex-1 items-center gap-2.5 rounded-2xl px-2 text-left transition-colors hover:bg-slate-100/80 disabled:cursor-default disabled:hover:bg-transparent dark:hover:bg-white/[0.05]", open && "bg-slate-100/80 dark:bg-white/[0.05]")}>
        <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-xl bg-slate-900/[0.04] text-slate-700 ring-1 ring-inset ring-slate-900/10 dark:bg-white/[0.06] dark:text-slate-600 dark:ring-white/10">
          {current ? <MessageSquareText className="size-4" /> : <SquarePen className="size-4" />}
        </span>
        <span className="min-w-0 flex-1">
          <span className="block truncate text-[0.88rem] font-semibold leading-5 text-slate-800">{current ? current.title ?? `Conversation ${current.id}` : "New conversation"}</span>
          <span className="block truncate text-[0.74rem] leading-4 text-slate-400">{current ? when(lastActive(current)) : history.items.length ? `${history.items.length} saved · open history` : "Ask anything to begin"}</span>
        </span>
        {history.items.length > 0 && <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-slate-400 transition-transform duration-200", open && "rotate-180 text-slate-600")} />}
      </button>
      <motion.button type="button" disabled={history.disabled} onClick={() => { setOpen(false); history.onNew(); }} whileTap={{ scale: 0.95 }}
        className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-full bg-[linear-gradient(160deg,#2c2c32,#0b0b0d)] pl-3 pr-3.5 text-xs font-medium text-white shadow-[0_8px_18px_-10px_rgb(0_0_0/0.7),inset_0_1px_0_rgb(255_255_255/0.14)] transition hover:-translate-y-px hover:shadow-[0_12px_24px_-12px_rgb(0_0_0/0.75),inset_0_1px_0_rgb(255_255_255/0.18)] disabled:pointer-events-none disabled:opacity-45 dark:bg-[linear-gradient(160deg,#ffffff,#e9e9ec)] dark:text-[#0b0b0d]">
        <SquarePen aria-hidden className="size-3.5" />New chat
      </motion.button>
    </div>
    <AnimatePresence>
      {open && <motion.div id={menuId} role="menu" aria-label="Conversation history"
        initial={{ opacity: 0, y: -6, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -4, scale: 0.98, transition: { duration: 0.12 } }} transition={spring}
        className="absolute inset-x-3 top-full mt-1 origin-top overflow-hidden rounded-2xl border border-slate-200/80 bg-[var(--color-surface-solid)] p-1.5 shadow-[0_24px_48px_-20px_rgb(28_23_29/0.45),0_2px_6px_rgb(28_23_29/0.06)] backdrop-blur-xl">
        <div className="max-h-72 overflow-y-auto overscroll-contain">
          {grouped(history.items).map(group => <div key={group.label} role="group" aria-label={group.label} className="pb-1">
            <p aria-hidden className="px-2.5 pb-1 pt-2 text-[0.72rem] font-medium text-slate-400">{group.label}</p>
            {group.items.map(item => { const selected = item.id === history.current; return <button key={item.id} type="button" role="menuitemradio" aria-checked={selected} data-current={selected}
              onClick={() => { closeMenu(); if (!selected) history.onSelect(item.id); }}
              className={cn("flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left outline-none transition-colors hover:bg-slate-100/80 focus-visible:bg-slate-100/80 dark:hover:bg-white/[0.06] dark:focus-visible:bg-white/[0.06]",
                selected && "bg-[#ede8fb] hover:bg-[#ede8fb] dark:bg-[#a594ff]/15 dark:hover:bg-[#a594ff]/15")}>
              <span className={cn("min-w-0 flex-1 truncate text-[0.86rem]", selected ? "font-semibold text-slate-900" : "text-slate-800", !item.title && "italic text-slate-400")}>{item.title ?? "New conversation"}</span>
              <span className="shrink-0 text-[0.72rem] text-slate-400">{shortWhen(lastActive(item))}</span>
              {selected && <Check aria-hidden className="size-4 shrink-0 text-[#6d4ee0] dark:text-[#c9bcff]" />}
            </button>; })}
          </div>)}
        </div>
      </motion.div>}
    </AnimatePresence>
    {history.error && <p role="alert" className="mx-1 mt-2 rounded-xl bg-red-50 px-3 py-2 text-xs leading-5 text-red-700 ring-1 ring-inset ring-red-100 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-500/20">{history.error}</p>}
  </div>;
}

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
  /** Live steps while a reply is being prepared. */
  thinking?: Thinking | null;
  history: ConversationHistory;
  diagnostics?: ReactNode;
  /** Desktop-only resize handles, rendered inside the panel frame. */
  resizeHandles?: ReactNode;
  onSend: (text: string) => void;
  onStop: () => void;
  onMinimise: () => void;
  onClose: () => void;
  onReset: () => void;
  onAnnounce: (text: string) => void;
  onActionChange: (action: AssistantAction) => void;
};

const spring = { type: "spring", stiffness: 380, damping: 32, mass: 0.9 } as const;
const SUGGESTION_STYLES: Record<string, { icon: ReactNode; tile: string; hex: string }> = {
  summary: { icon: <FileText />, tile: "from-zinc-600 to-zinc-900", hex: "#3f3f46" },
  screening: { icon: <ListChecks />, tile: "from-sky-400 to-blue-600", hex: "#0ea5e9" },
  pending: { icon: <Inbox />, tile: "from-amber-400 to-orange-600", hex: "#f59e0b" },
  workload: { icon: <ChartColumn />, tile: "from-emerald-400 to-teal-600", hex: "#10b981" },
};

function IconButton({ label, children, className, ...props }: ComponentProps<typeof motion.button> & { label: string }) {
  return <motion.button type="button" aria-label={label} title={label} whileHover={{ scale: 1.06 }} whileTap={{ scale: 0.9 }}
    className={cn("grid size-8 place-items-center rounded-full text-white/65 transition-colors hover:bg-white/10 hover:text-white [&_svg]:size-4", className)} {...props}>{children}</motion.button>;
}

function EmptyState({ onPick, disabled }: { onPick: (prompt: string) => void; disabled: boolean }) {
  return <motion.div initial="hidden" animate="show" variants={{ hidden: {}, show: { transition: { staggerChildren: 0.06, delayChildren: 0.06 } } }} className="flex min-h-full flex-col gap-4 pb-1 pt-1">
    {/* mt-auto (not justify-end) keeps the top reachable when the content is taller than the panel. */}
    <motion.div className="mt-auto flex flex-col items-center text-center" variants={{ hidden: { opacity: 0, y: 12, scale: 0.96 }, show: { opacity: 1, y: 0, scale: 1, transition: spring } }}>
      <span aria-hidden className="relative grid size-14 place-items-center">
        {/* Soft champagne halo behind an obsidian tile with a metallic rim. */}
        <span className="absolute -inset-3 rounded-[1.8rem] bg-[radial-gradient(closest-side,rgb(217_186_127/0.45),transparent)] blur-md" />
        <span className="logo-violet ink-rim relative grid size-14 place-items-center rounded-[1.1rem] text-white shadow-[0_18px_34px_-16px_rgb(0_0_0/0.65),inset_0_1px_0_rgb(255_255_255/0.18)]"><LogoGlyph className="size-14" /></span>
      </span>
      <h3 className="mt-4 text-lg font-semibold tracking-tight text-slate-900">How can I <span className="font-normal italic text-[#9a7540] dark:text-[#e4c891]" style={{ fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' }}>help</span> today?</h3>
      <p className="mt-1 max-w-[17rem] text-[0.88rem] leading-5 text-slate-500">Applications, screening results, pending reviews and recruitment workload.</p>
    </motion.div>
    <ul className="space-y-1.5" aria-label="Suggested questions">
      {SUGGESTIONS.map(item => { const look = SUGGESTION_STYLES[item.id]; return <motion.li key={item.id} variants={{ hidden: { opacity: 0, y: 12 }, show: { opacity: 1, y: 0, transition: spring } }}>
        <motion.button type="button" disabled={disabled} onClick={() => onPick(item.prompt)} whileTap={{ scale: 0.98 }} style={{ "--c": look?.hex ?? "#3f3f46" } as CSSProperties}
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
    <span aria-hidden className="pointer-events-none absolute inset-x-0 -top-6 h-6 bg-gradient-to-t from-white to-transparent dark:from-[#141417]" />
    <div className="rounded-[1.4rem] bg-slate-200/80 p-px shadow-[0_10px_30px_-14px_rgb(28_23_29/0.22),0_1px_2px_rgb(28_23_29/0.04)] transition-shadow focus-within:bg-[linear-gradient(120deg,#d9ba7f,#9a9aa4_50%,#d9ba7f)] focus-within:shadow-[0_14px_34px_-16px_rgb(169_131_75/0.45),0_0_0_4px_rgb(217_186_127/0.14)]">
    <div className="flex items-end gap-2 rounded-[calc(1.4rem-1px)] bg-white p-1.5 pl-4 dark:bg-[#141417]">
      <label htmlFor={`${hintId}-field`} className="sr-only">Message the assistant</label>
      <textarea id={`${hintId}-field`} ref={field} rows={1} value={draft} maxLength={MAX_PROMPT} aria-describedby={hintId} placeholder="Ask about applications, screening…"
        onChange={event => setDraft(event.target.value)}
        onKeyDown={event => { if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); submit(); } }}
        className="field-sizing-content max-h-36 min-h-10 flex-1 resize-none bg-transparent !py-2 text-sm leading-6 text-slate-900 outline-none placeholder:text-slate-400 focus-visible:outline-none" />
      <motion.button type={busy ? "button" : "submit"} onClick={busy ? onStop : undefined} disabled={!busy && !ready} aria-label={busy ? "Stop response" : "Send message"}
        animate={{ scale: ready || busy ? 1 : 0.92 }} whileHover={ready || busy ? { scale: 1.06 } : undefined} whileTap={{ scale: 0.88 }} transition={spring}
        className={cn("relative grid size-10 shrink-0 place-items-center overflow-hidden rounded-full transition-[background-color,color,box-shadow] duration-200",
          ready || busy ? "btn-champagne shadow-[0_8px_20px_-8px_rgb(169_131_75/0.7),inset_0_1px_0_rgb(255_255_255/0.6)] ring-1 ring-inset ring-[rgb(120_92_50/0.25)]" : "bg-slate-100 text-slate-400 dark:bg-white/[0.06]")}>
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
  const { id, sheet, x, y, width, height, origin, dragging, drag, moved, messages, phase, onSend, onStop, onMinimise, onClose, onReset, onAnnounce, onActionChange } = props;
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
  const lastRole = messages.at(-1)?.role;
  const empty = messages.length === 0 && phase === "idle";
  const lastTop = useRef(0);

  // Sending a message always brings the conversation back to the latest reply.
  useEffect(() => { if (lastRole === "user") pinned.current = true; }, [messages.length, lastRole]);

  // Thinking steps, cards and animations grow the log without a new message: follow them while pinned.
  useEffect(() => {
    const element = log.current, content = element?.firstElementChild;
    if (!element || !content || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(() => { if (pinned.current) element.scrollTo({ top: element.scrollHeight, behavior: "auto" }); });
    observer.observe(content);
    return () => observer.disconnect();
  }, [empty]);

  useEffect(() => {
    const element = log.current;
    if (element && pinned.current && messages.length > 0) element.scrollTo({ top: element.scrollHeight, behavior: reduce || phase === "streaming" ? "auto" : "smooth" });
  }, [messages.length, lastText, phase, reduce]);

  const panelMotion: Pick<HTMLMotionProps<"section">, "initial" | "animate" | "exit"> = sheet
    ? { initial: { y: "100%" }, animate: { y: 0 }, exit: { y: "100%", transition: { type: "spring", stiffness: 420, damping: 40 } } }
    : { initial: { opacity: 0, scale: 0.4, filter: "blur(8px)" }, animate: { opacity: 1, scale: 1, filter: "blur(0px)", transitionEnd: { filter: "none" } }, exit: { opacity: 0, scale: 0.4, filter: "blur(6px)", transition: { duration: 0.22, ease: [0.4, 0, 1, 1] } } };

  return <>
    {sheet && <motion.div aria-hidden initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={onMinimise} className="fixed inset-0 z-40 bg-[rgb(12_8_14/0.35)] backdrop-blur-[2px]" />}
    <motion.section data-assistant ref={section} tabIndex={-1} id={id} role="dialog" aria-modal={false} aria-labelledby={titleId}
      {...panelMotion} transition={{ ...spring, opacity: { duration: 0.2 } }}
      onKeyDown={event => { if (event.key === "Escape") { event.stopPropagation(); onMinimise(); } }}
      style={sheet ? undefined : { x, y, width, height, transformOrigin: origin }}
      className={cn("glass-solid fixed z-50 flex flex-col overflow-hidden text-slate-900 shadow-[0_30px_70px_-28px_rgb(28_23_29/0.4),0_2px_8px_rgb(28_23_29/0.06)] focus:outline-none",
        sheet ? "inset-x-0 bottom-0 h-[min(88dvh,44rem)] rounded-t-[1.75rem] pb-[env(safe-area-inset-bottom)]" : "left-0 top-0 rounded-[1.6rem]",
        dragging && "shadow-[0_32px_80px_-24px_rgb(0_0_0/0.45)] ring-2 ring-slate-300 dark:ring-white/20")}>

      {/* Header banner: obsidian with drifting champagne / teal light and film grain (.assistant-banner); the chat body sits on top as a rounded sheet. */}
      <div className="assistant-banner relative shrink-0 overflow-hidden pb-5 text-white">
        <span aria-hidden className="pointer-events-none absolute inset-x-0 top-0 h-px bg-gradient-to-r from-transparent via-[rgb(244_230_200/0.55)] to-transparent" />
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
              <span className="logo-violet ink-rim relative grid size-11 place-items-center rounded-[0.95rem] shadow-[0_12px_26px_-10px_rgb(0_0_0/0.7),inset_0_1px_0_rgb(255_255_255/0.2)]"><LogoGlyph className="size-10" /></span>
              <span className="absolute -bottom-0.5 -right-0.5 grid size-3.5 place-items-center rounded-full bg-[#111114]"><span className="size-2 rounded-full bg-emerald-400 shadow-[0_0_8px_rgb(52_211_153/0.9)]" /></span>
            </span>
            <div className="min-w-0">
              <h2 id={titleId} className="truncate text-[1rem] font-semibold tracking-tight text-white">WeHire Assistant</h2>
              <p className="truncate text-xs text-white/90 dark:text-slate-500">Recruitment assistant · you confirm every action</p>
            </div>
          </div>
          <div className={cn("flex shrink-0 items-center gap-0.5 rounded-full bg-white/[0.06] p-0.5 ring-1 ring-inset ring-white/10 backdrop-blur", sheet && "mt-2")}>
            <AnimatePresence initial={false}>
              {moved && <motion.span key="reset" initial={{ opacity: 0, scale: 0.6, width: 0 }} animate={{ opacity: 1, scale: 1, width: "auto" }} exit={{ opacity: 0, scale: 0.6, width: 0 }} transition={spring} className="overflow-hidden">
                <IconButton label="Reset position" onClick={onReset}><RotateCcw /></IconButton>
              </motion.span>}
            </AnimatePresence>
            <IconButton label="Minimise assistant" onClick={onMinimise}>{sheet ? <ChevronDown /> : <Minus />}</IconButton>
            <IconButton label="Close assistant" onClick={onClose} className="hover:bg-red-500/25 hover:text-white"><X /></IconButton>
          </div>
        </header>
      </div>

      {/* Chat body: a rounded sheet overlapping the banner; conversation controls sit at its top. */}
      <div className="relative -mt-4 flex min-h-0 flex-1 flex-col rounded-t-[1.35rem] bg-white dark:bg-[#141417] shadow-[0_-8px_24px_-12px_rgb(0_0_0/0.25)]">
        <ConversationBar history={props.history} />
        {props.diagnostics}
        <span aria-hidden className="mx-4 h-px shrink-0 bg-gradient-to-r from-transparent via-slate-200 to-transparent dark:via-white/10" />
      <div ref={log} onScroll={event => {
        // Only scrolling up unpins; a smooth scroll on its way down passes through "far from bottom" positions.
        const el = event.currentTarget;
        if (el.scrollHeight - el.scrollTop - el.clientHeight < 80) pinned.current = true;
        else if (el.scrollTop < lastTop.current - 2) pinned.current = false;
        lastTop.current = el.scrollTop;
      }}
        className="relative min-h-0 flex-1 overflow-y-auto overscroll-contain px-4 pb-4 pt-4 [mask-image:linear-gradient(to_bottom,transparent,black_18px)]">
        {messages.length === 0 && phase === "idle" ? <EmptyState onPick={prompt => { onSend(prompt); /* the suggestion unmounts: keep focus inside the panel */ (sheet ? section.current : field.current)?.focus({ preventScroll: true }); }} disabled={phase !== "idle"} /> :
          <ol role="log" aria-live="polite" aria-busy={phase !== "idle"} aria-label="Conversation" className="flex flex-col gap-5">
            <li aria-hidden className="flex items-center gap-3 text-[0.7rem] font-medium uppercase tracking-[0.14em] text-slate-400"><span className="h-px flex-1 bg-slate-200/80" />Today<span className="h-px flex-1 bg-slate-200/80" /></li>
            {messages.map((message, index) => <MessageBubble key={message.id} message={message} delay={index < initialCount ? Math.min(index, 8) * 0.05 : 0} onAnnounce={onAnnounce} onActionChange={onActionChange} />)}
            <AnimatePresence>{phase === "typing" && <ThinkingIndicator key="typing" thinking={props.thinking ?? null} />}</AnimatePresence>
          </ol>}
      </div>

      <Composer phase={phase} onSend={onSend} onStop={onStop} autoFocus={!sheet} field={field} />
      </div>
      {props.resizeHandles}
    </motion.section>
  </>;
}
