"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Check, CircleAlert, Copy } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { AssistantAction, ChatMessage, Reference } from "@/components/assistant/contracts";
import { ActionCards } from "./action-card";
import { parseMessage, type Block } from "./message-format";
import { AttachmentCards } from "./attachment-cards";
import { ResultCharts } from "./result-charts";
import { LogoGlyph } from "@/components/ui/brand";
import { RevealIn, RevealScope, TypedText, revealPlan } from "@/components/ui/typing-reveal";
import { cn } from "@/components/ui/styles";
import type { Thinking } from "./thinking";

const enter = { type: "spring", stiffness: 420, damping: 30, mass: 0.7 } as const;

/** Older saved application links only named the vacancy; add the application so the page opens on it. */
function referenceHref(ref: Reference) {
  const id = ref.id.match(/^application:([1-9]\d*)$/)?.[1];
  return id && /^\/staff\/resumes\?vacancy_id=\d+$/.test(ref.url) ? `${ref.url}&application_id=${id}` : ref.url;
}

/** Plain-text renderer (see message-format.ts). No HTML or links are interpreted. Inside an active
 *  RevealScope each paragraph, label and list item types in, in reading order. */
function MessageText({ text }: { text: string }) {
  const blocks = parseMessage(text);
  // Same order as rendering below: a label's list renders with the label, before later blocks.
  const plan = revealPlan(blocks.flatMap(block => block.kind === "list" ? block.items.map(item => item.text) : [block.text]));
  let slot = 0;
  const nextSlot = () => plan[slot++];
  const list = (block: Extract<Block, { kind: "list" }>, key: number) => {
    const Tag = block.ordered ? "ol" : "ul";
    return <Tag key={key} className="space-y-1.5">{block.items.map((item, i) => { const at = nextSlot(); return <RevealIn as="li" key={i} at={at} className={cn("flex gap-2.5", item.depth === 1 && "pl-5")}>
      {block.ordered && item.depth === 0
        ? <span aria-hidden className="mt-[0.2rem] grid h-[1.15rem] min-w-[1.15rem] shrink-0 place-items-center rounded-full bg-brand-50 px-1 text-[0.7rem] font-semibold tabular-nums text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-brand-500/10 dark:text-[#ddd3ff] dark:ring-brand-400/20">{item.marker || i + 1}</span>
        : <span aria-hidden className={cn("mt-[0.6rem] size-1.5 shrink-0 rounded-full", item.depth === 1 ? "ring-1 ring-inset ring-slate-400 dark:ring-white/40" : "bg-brand-400 dark:bg-[#b9a5ff]")} />}
      <span className="min-w-0"><TypedText text={item.text} slot={at}/></span>
    </RevealIn>; })}</Tag>;
  };
  const out: ReactNode[] = [];
  blocks.forEach((block, index) => {
    if (block.kind === "list") {
      // A list directly under its label renders in the label's section.
      if (blocks[index - 1]?.kind !== "label") out.push(list(block, index));
      return;
    }
    if (block.kind === "label") {
      const next = blocks[index + 1];
      out.push(<section key={index} className="space-y-1.5">
        <p className="text-[0.88rem] font-semibold text-slate-900"><TypedText text={block.text} slot={nextSlot()}/></p>
        {next?.kind === "list" && list(next, index + 1)}
      </section>);
      return;
    }
    out.push(<p key={index}><TypedText text={block.text} slot={nextSlot()}/></p>);
  });
  return <div className="space-y-3">{out}</div>;
}

export function AssistantAvatar({ className }: { className?: string }) {
  return <span aria-hidden className={cn("logo-violet relative grid size-7 shrink-0 place-items-center rounded-full text-white shadow-[0_4px_12px_-4px_rgb(0_0_0/0.5)] ring-2 ring-white dark:ring-white/10", className)}>
    <LogoGlyph className="size-7" />
  </span>;
}

function CopyButton({ text, onCopied }: { text: string; onCopied: (message: string) => void }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  async function copy() {
    try { await navigator.clipboard.writeText(text); setState("copied"); onCopied("Response copied to clipboard."); }
    catch { setState("failed"); onCopied("Copy failed. Select the text to copy it manually."); }
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setState("idle"), 1600);
  }
  return <motion.button type="button" onClick={() => void copy()} whileTap={{ scale: 0.9 }} aria-label={state === "copied" ? "Response copied" : "Copy response"} title="Copy response"
    className={cn("inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-[0.76rem] font-medium ring-1 ring-inset transition-colors",
      state === "copied" ? "bg-emerald-50 text-emerald-700 ring-emerald-200/70" : state === "failed" ? "bg-red-50 text-red-700 ring-red-200/70" : "bg-white/70 text-slate-500 ring-slate-200/80 hover:text-slate-800 hover:ring-slate-300 dark:bg-white/[0.04]")}>
    <span className="relative grid size-3.5 place-items-center">
      <AnimatePresence initial={false} mode="popLayout">
        <motion.span key={state === "copied" ? "check" : "copy"} initial={{ opacity: 0, scale: 0.5, rotate: -30 }} animate={{ opacity: 1, scale: 1, rotate: 0 }} exit={{ opacity: 0, scale: 0.5, rotate: 30 }} transition={enter} className="absolute inset-0 grid place-items-center">
          {state === "copied" ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}
        </motion.span>
      </AnimatePresence>
    </span>
    {state === "copied" ? "Copied" : state === "failed" ? "Copy failed" : "Copy"}
  </motion.button>;
}

/** Codex-style send time: "10:58 AM" today, "Yesterday 10:58 AM", otherwise "16 Dec, 10:58 AM". */
function MessageTime({ value, className }: { value?: string; className?: string }) {
  if (!value) return null;
  const date = new Date(value.includes("T") ? value : value.replace(" ", "T"));
  if (Number.isNaN(date.getTime())) return null;
  const time = date.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  const day = new Date(date); day.setHours(0, 0, 0, 0);
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const diff = Math.round((today.getTime() - day.getTime()) / 86_400_000);
  const label = diff === 0 ? time : diff === 1 ? `Yesterday ${time}`
    : `${date.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(date.getFullYear() !== today.getFullYear() ? { year: "numeric" } : {}) })}, ${time}`;
  return <time dateTime={value.replace(" ", "T")} title={date.toLocaleString("en-GB", { dateStyle: "full", timeStyle: "short" })}
    className={cn("text-[0.76rem] tabular-nums text-slate-400 dark:text-slate-400", className)}>{label}</time>;
}

export function MessageBubble({ message, delay = 0, onAnnounce, onActionChange }: { message: ChatMessage; delay?: number; onAnnounce: (text: string) => void; onActionChange: (action: AssistantAction) => void }) {
  const user = message.role === "user";
  // Type in only an answer that arrived moments ago; reopening the panel later shows it at once.
  const [reveal] = useState(() => message.arrivedAt !== undefined && Date.now() - message.arrivedAt < 4000);
  const transition = { ...enter, delay, opacity: { duration: 0.25, delay } };

  if (user) return <motion.li initial={{ opacity: 0, y: 14, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={transition}
    className="flex flex-col" style={{ transformOrigin: "100% 100%" }}>
    <p className="btn-ink ml-12 max-w-full self-end whitespace-pre-wrap break-words rounded-[1.3rem] rounded-br-md px-4 py-2.5 text-sm leading-6 text-white shadow-[0_10px_24px_-14px_rgb(0_0_0/0.55),inset_0_1px_0_rgb(255_255_255/0.12)] ring-1 ring-inset ring-[rgb(217_186_127/0.22)]">{message.text}</p>
    <MessageTime value={message.at} className="mt-1.5 self-end pr-1" />
    {message.stopped && <p className="mt-3 flex items-center gap-3 text-xs italic text-slate-500 dark:text-slate-400">
      <span aria-hidden className="h-px flex-1 bg-slate-200 dark:bg-white/10" />You stopped this response<span aria-hidden className="h-px flex-1 bg-slate-200 dark:bg-white/10" />
    </p>}
  </motion.li>;

  // Assistant replies read as a document rather than a bubble: avatar + name line, then text.
  return <motion.li initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={transition} className="group/message">
    <div className="flex items-center gap-2">
      <AssistantAvatar />
      <span className="text-[0.86rem] font-semibold text-slate-800">Assistant</span>
    </div>
    <div className="mt-2 break-words pl-9 pr-2 text-[0.9rem] leading-[1.65] text-slate-700">
      <RevealScope active={reveal} revealKey={message.id}><MessageText text={message.text} /></RevealScope>
      {!!message.results?.length && <ResultCharts results={message.results} />}
      {!!message.attachments?.length && <AttachmentCards attachments={message.attachments} />}
      {!!message.actions?.length && <ActionCards actions={message.actions} onChange={onActionChange} />}
      {!!message.references?.length&&<ul aria-label="Answer sources" className="mt-3 flex flex-wrap gap-2">{message.references.map(ref=><li key={ref.id}>{/^\/staff(?:[/?]|$)/.test(ref.url)&&!ref.url.includes("\\")&&<a href={referenceHref(ref)} className="rounded-lg bg-slate-100 px-2 py-1 text-xs font-medium text-slate-800 underline decoration-slate-300 underline-offset-2 dark:bg-white/10 dark:text-slate-800">{ref.label}</a>}</li>)}</ul>}
      {message.status === "streaming" && <span aria-hidden className="ml-0.5 inline-block h-4 w-[3px] translate-y-[3px] rounded-full bg-slate-800 motion-safe:animate-pulse dark:bg-white/80" />}
    </div>
    {message.status !== "streaming" && <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, delay: 0.05 }}
      className="mt-2.5 flex items-center gap-2 pl-9">
      <CopyButton text={message.text} onCopied={onAnnounce} />
      <MessageTime value={message.at} />
      {message.status === "stopped" && <span className="text-[0.76rem] text-slate-400">Response stopped</span>}
    </motion.div>}
  </motion.li>;
}

/** Seconds since the indicator appeared, like "Working · 6s". */
function useElapsed() {
  const [seconds, setSeconds] = useState(0);
  useEffect(() => { const start = Date.now(); const timer = setInterval(() => setSeconds(Math.floor((Date.now() - start) / 1000)), 1000); return () => clearInterval(timer); }, []);
  return seconds;
}

/**
 * What the assistant is doing right now, then the steps it has finished (checked vacancies,
 * read the application, prepared a card…). Steps come from the backend's own audit trail.
 */
export function ThinkingIndicator({ thinking }: { thinking: Thinking | null }) {
  const reduce = useReducedMotion();
  const seconds = useElapsed();
  const current = thinking?.current ?? "Understanding your request";
  const done = thinking?.done ?? [];
  return <motion.li initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 4, transition: { duration: 0.15 } }} transition={enter} className="flex items-start gap-2.5">
    <AssistantAvatar />
    <div className="min-w-0 pt-1">
      <p role="status" className="flex items-baseline gap-2 text-[0.84rem]">
        <span className={cn("font-medium", reduce ? "text-slate-600 dark:text-slate-600"
          : "bg-[linear-gradient(90deg,#64748b_0%,#64748b_35%,#a78bfa_50%,#64748b_65%,#64748b_100%)] bg-[length:200%_100%] bg-clip-text text-transparent animate-shimmer dark:bg-[linear-gradient(90deg,#cbd5e1_0%,#cbd5e1_35%,#ddd3ff_50%,#cbd5e1_65%,#cbd5e1_100%)]")}>{current}…</span>
        {seconds >= 2 && <span aria-hidden className="text-[0.76rem] tabular-nums text-slate-400">{seconds}s</span>}
      </p>
      {done.length > 0 && <ol aria-label="Steps completed" className="mt-2 space-y-1 border-l border-slate-200/80 pl-3 dark:border-white/10">
        <AnimatePresence initial={false}>{done.map((step, index) => <motion.li key={`${index}-${step.label}`} layout={!reduce}
          initial={reduce ? false : { opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.2 }}
          className={cn("flex items-center gap-1.5 text-[0.75rem] leading-5", step.failed ? "text-amber-700 dark:text-amber-300" : "text-slate-500 dark:text-slate-400")}>
          {step.failed ? <CircleAlert aria-hidden className="size-3 shrink-0" /> : <Check aria-hidden strokeWidth={2.5} className="size-3 shrink-0 text-brand-500 dark:text-[#b9a5ff]" />}
          {step.label}{step.count > 1 && <span className="tabular-nums text-slate-400"> ×{step.count}</span>}
        </motion.li>)}</AnimatePresence>
      </ol>}
    </div>
  </motion.li>;
}
