"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Check, Copy } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import type { AssistantAction, ChatMessage, Reference } from "@/components/assistant/contracts";
import { ActionCards } from "./action-card";
import { parseMessage, type Block } from "./message-format";
import { AttachmentCards } from "./attachment-cards";
import { LogoGlyph } from "@/components/ui/brand";
import { EmphasizedText } from "@/components/ui/emphasized-text";
import { cn } from "@/components/ui/styles";

const enter = { type: "spring", stiffness: 420, damping: 30, mass: 0.7 } as const;

/** Older saved application links only named the vacancy; add the application so the page opens on it. */
function referenceHref(ref: Reference) {
  const id = ref.id.match(/^application:([1-9]\d*)$/)?.[1];
  return id && /^\/staff\/resumes\?vacancy_id=\d+$/.test(ref.url) ? `${ref.url}&application_id=${id}` : ref.url;
}

/** Plain-text renderer (see message-format.ts). No HTML or links are interpreted. */
function MessageText({ text }: { text: string }) {
  const blocks = parseMessage(text);
  const list = (block: Extract<Block, { kind: "list" }>, key: number) => {
    const Tag = block.ordered ? "ol" : "ul";
    return <Tag key={key} className="space-y-1.5">{block.items.map((item, i) => <li key={i} className={cn("flex gap-2.5", item.depth === 1 && "pl-5")}>
      {block.ordered && item.depth === 0
        ? <span aria-hidden className="mt-[0.2rem] grid h-[1.15rem] min-w-[1.15rem] shrink-0 place-items-center rounded-full bg-brand-50 px-1 text-[0.65rem] font-semibold tabular-nums text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-brand-500/10 dark:text-[#ddd3ff] dark:ring-brand-400/20">{item.marker || i + 1}</span>
        : <span aria-hidden className={cn("mt-[0.6rem] size-1.5 shrink-0 rounded-full", item.depth === 1 ? "ring-1 ring-inset ring-slate-400 dark:ring-white/40" : "bg-brand-400 dark:bg-[#b9a5ff]")} />}
      <span className="min-w-0"><EmphasizedText text={item.text}/></span>
    </li>)}</Tag>;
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
        <p className="text-[0.82rem] font-semibold text-slate-900">{block.text}</p>
        {next?.kind === "list" && list(next, index + 1)}
      </section>);
      return;
    }
    out.push(<p key={index}><EmphasizedText text={block.text}/></p>);
  });
  return <div className="space-y-3">{out}</div>;
}

export function AssistantAvatar({ className }: { className?: string }) {
  return <span aria-hidden className={cn("btn-ink relative grid size-7 shrink-0 place-items-center rounded-full text-white shadow-[0_4px_12px_-4px_rgb(0_0_0/0.5)] ring-2 ring-white dark:ring-white/10", className)}>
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
    className={cn("inline-flex h-7 items-center gap-1.5 rounded-full px-2.5 text-[0.7rem] font-medium ring-1 ring-inset transition-colors",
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

export function MessageBubble({ message, delay = 0, onAnnounce, onActionChange }: { message: ChatMessage; delay?: number; onAnnounce: (text: string) => void; onActionChange: (action: AssistantAction) => void }) {
  const user = message.role === "user";
  const transition = { ...enter, delay, opacity: { duration: 0.25, delay } };

  if (user) return <motion.li initial={{ opacity: 0, y: 14, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={transition}
    className="flex justify-end pl-12" style={{ transformOrigin: "100% 100%" }}>
    <p className="btn-ink max-w-full whitespace-pre-wrap break-words rounded-[1.3rem] rounded-br-md px-4 py-2.5 text-sm leading-6 text-white shadow-[0_10px_24px_-14px_rgb(0_0_0/0.55),inset_0_1px_0_rgb(255_255_255/0.12)] ring-1 ring-inset ring-[rgb(217_186_127/0.22)]">{message.text}</p>
  </motion.li>;

  // Assistant replies read as a document rather than a bubble: avatar + name line, then text.
  return <motion.li initial={{ opacity: 0, y: 14 }} animate={{ opacity: 1, y: 0 }} transition={transition} className="group/message">
    <div className="flex items-center gap-2">
      <AssistantAvatar />
      <span className="text-[0.8rem] font-semibold text-slate-800">Assistant</span>
    </div>
    <div className="mt-2 break-words pl-9 pr-2 text-[0.9rem] leading-[1.65] text-slate-700">
      <MessageText text={message.text} />
      {!!message.attachments?.length && <AttachmentCards attachments={message.attachments} />}
      {!!message.actions?.length && <ActionCards actions={message.actions} onChange={onActionChange} />}
      {!!message.references?.length&&<ul aria-label="Answer sources" className="mt-3 flex flex-wrap gap-2">{message.references.map(ref=><li key={ref.id}>{/^\/staff(?:[/?]|$)/.test(ref.url)&&!ref.url.includes("\\")&&<a href={referenceHref(ref)} className="rounded-lg bg-slate-100 px-2 py-1 text-xs font-medium text-slate-800 underline decoration-slate-300 underline-offset-2 dark:bg-white/10 dark:text-white/90">{ref.label}</a>}</li>)}</ul>}
      {message.status === "streaming" && <span aria-hidden className="ml-0.5 inline-block h-4 w-[3px] translate-y-[3px] rounded-full bg-slate-800 motion-safe:animate-pulse dark:bg-white/80" />}
    </div>
    {message.status !== "streaming" && <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25, delay: 0.05 }}
      className="mt-2.5 flex items-center gap-2 pl-9">
      <CopyButton text={message.text} onCopied={onAnnounce} />
      {message.status === "stopped" && <span className="text-[0.7rem] text-slate-400">Response stopped</span>}
    </motion.div>}
  </motion.li>;
}

/** Three softly bouncing dots; static under reduced motion. */
export function TypingIndicator() {
  const reduce = useReducedMotion();
  return <motion.li initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: 4, transition: { duration: 0.15 } }} transition={enter} className="flex items-center gap-2" aria-label="Assistant is typing">
    <AssistantAvatar />
    <span className="flex h-8 items-center gap-1 rounded-full bg-white/80 px-3.5 ring-1 ring-inset ring-slate-200/80 dark:bg-white/[0.05]">
      {[0, 1, 2].map(i => <motion.span key={i} className="size-1.5 rounded-full bg-slate-500 dark:bg-white/60"
        animate={reduce ? undefined : { y: [0, -3, 0], opacity: [0.4, 1, 0.4] }} transition={reduce ? undefined : { duration: 0.9, repeat: Infinity, ease: "easeInOut", delay: i * 0.15 }} />)}
    </span>
  </motion.li>;
}
