"use client";

import { createContext, Fragment, useContext, useState, type ComponentPropsWithoutRef, type ElementType, type ReactNode } from "react";
import { EmphasizedText, markEmphasis } from "@/components/ui/emphasized-text";
import { cn } from "@/components/ui/styles";

/*
 * Word-by-word reveal for AI text that has just been generated while the person is watching.
 * Words are laid out at full size from the start (opacity only), so nothing below jumps while it plays,
 * screen readers get the whole text at once, and **bold** phrases stay bold. A click inside the area
 * shows everything; reduced motion shows it instantly (see .type-word in globals.css).
 */

const STEP = 38;          // ms per word for short blocks
const BLOCK_MAX = 1500;   // one block never takes longer than this
const TOTAL_MAX = 4200;   // a whole sequence is compressed to fit this budget
const GAP = 140;          // pause between blocks

export type RevealSlot = { start: number; duration: number };

const count = (text: string) => text.split(/\s+/).filter(Boolean).length;

/** Start and length (ms) of each block when revealed one after another; long content speeds up. */
export function revealPlan(texts: string[]): RevealSlot[] {
  const durations = texts.map(text => Math.min(BLOCK_MAX, count(text) * STEP));
  const total = durations.reduce((sum, duration) => sum + duration + GAP, 0);
  const scale = total > TOTAL_MAX ? TOTAL_MAX / total : 1;
  let at = 0;
  return durations.map(duration => {
    const slot = { start: Math.round(at), duration: duration * scale };
    at += (duration + GAP) * scale;
    return slot;
  });
}

/** A slot that starts when the whole plan has finished, for trailing content such as tag lists. */
export function revealEnd(plan: RevealSlot[]): RevealSlot {
  const last = plan.at(-1);
  return { start: last ? Math.round(last.start + last.duration) : 0, duration: 0 };
}

/**
 * True once content arrives after this view watched it being generated: `waiting` was seen for this
 * `scope` (for example an application) and `key` then changed. Opening a page later, switching to
 * another application or the first data load never counts, so already-finished text appears at once.
 */
export function useRevealAfterWait(scope: unknown, waiting: boolean, key: string | number | null | undefined) {
  const [seen, setSeen] = useState<{ scope: unknown; armed: boolean; from: typeof key }>({ scope, armed: false, from: undefined });
  let next = seen.scope === scope ? seen : { scope, armed: false, from: undefined };
  if (waiting && (!next.armed || next.from !== key)) next = { scope, armed: true, from: key };
  if (next !== seen) setSeen(next);
  return next.armed && !waiting && key != null && key !== next.from;
}

const RevealContext = createContext(false);

/** Turns the reveal on for the text inside; a click anywhere inside shows the rest at once. Renders a plain
 *  block: put it inside a card (not between a spaced parent and its children) or pass layout classes. */
export function RevealScope({ active, revealKey, className, children }: { active: boolean; revealKey: string | number; className?: string; children: ReactNode }) {
  const [skipped, setSkipped] = useState<string | number | null>(null);
  const on = active && skipped !== revealKey;
  return <div className={className} onClickCapture={on ? () => setSkipped(revealKey) : undefined}>
    <RevealContext.Provider value={on}>{children}</RevealContext.Provider>
  </div>;
}

/** Drop-in for EmphasizedText: reveals word by word inside an active RevealScope, otherwise static. */
export function TypedText({ text, slot, highlights }: { text: string; slot?: RevealSlot; highlights?: string[] }) {
  const on = useContext(RevealContext);
  if (!on || !slot) return <EmphasizedText text={text} highlights={highlights} />;
  const step = slot.duration / Math.max(1, count(text));
  let index = 0;
  const words = (part: string) => part.split(/(\s+)/).map((token, n) => /^\s*$/.test(token)
    ? <Fragment key={n}>{token}</Fragment>
    : <span key={n} className="type-word" style={{ animationDelay: `${Math.round(slot.start + index++ * step)}ms` }}>{token}</span>);
  // Highlight phrases bold while typing too, not only once the reveal is over.
  return <>{markEmphasis(text, highlights).split(/(\*\*[^*\n]+\*\*)/g).map((part, n) => /^\*\*[^*\n]+\*\*$/.test(part)
    ? <strong key={n} className="font-bold text-slate-900">{words(part.slice(2, -2))}</strong>
    : <Fragment key={n}>{words(part)}</Fragment>)}</>;
}

/** Container (list item, row, card) that fades in when its slot starts, so bullets, icons, headings and
 *  tags appear with their text instead of waiting on screen. Static outside an active RevealScope. */
export function RevealIn<T extends ElementType = "div">({ as, at, className, style, ...rest }:
  { as?: T; at?: RevealSlot } & ComponentPropsWithoutRef<T>) {
  const on = useContext(RevealContext);
  const Tag = (as ?? "div") as ElementType;
  return <Tag {...rest} className={cn(className, on && at && "reveal-in")}
    style={on && at ? { ...style, animationDelay: `${at.start}ms` } : style} />;
}
