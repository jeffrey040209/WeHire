"use client";

import { useEffect, useRef, useState, type MouseEvent } from "react";
import { Check, Copy } from "lucide-react";
import { cn } from "@/components/ui/styles";

/** Copies text to the clipboard; icon-only unless a caption is given. Shows a tick briefly after copying.
 * Icon-only buttons stay hidden until their row (a `group`) is hovered or focused on wider screens.
 * Safe inside a <summary>: copying does not open or close the details. */
export function CopyButton({ text, label, caption, className }: { text: string; label: string; caption?: string; className?: string }) {
  const [state, setState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  async function copy(event: MouseEvent) {
    event.preventDefault(); event.stopPropagation();
    try { await navigator.clipboard.writeText(text); setState("copied"); }
    catch { setState("failed"); }
    clearTimeout(timer.current); timer.current = setTimeout(() => setState("idle"), 1800);
  }
  const done = state === "copied", Icon = done ? Check : Copy;
  const status = done ? "Copied" : state === "failed" ? "Copy failed, select the text instead" : "";
  return <button type="button" onClick={e => void copy(e)} aria-label={caption ? undefined : label} title={status || label}
    className={cn("inline-flex shrink-0 items-center gap-1.5 rounded-full text-xs font-medium transition-[color,background-color,opacity] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 active:scale-95",
      caption ? "px-2.5 py-1 text-slate-600 ring-1 ring-inset ring-slate-200 hover:bg-brand-50 hover:text-brand-700 dark:text-slate-500 dark:ring-white/15 dark:hover:bg-white/10 dark:hover:text-white"
        : "size-7 justify-center text-slate-400 hover:bg-brand-50 hover:text-brand-700 dark:text-slate-400 dark:hover:bg-white/10 dark:hover:text-white sm:opacity-0 sm:group-hover:opacity-100 sm:focus-visible:opacity-100",
      done && "!text-emerald-600 opacity-100 dark:!text-emerald-400 sm:opacity-100", className)}>
    <Icon aria-hidden className="size-3.5" />{caption && (done ? "Copied" : caption)}
    <span role="status" className="sr-only">{status}</span>
  </button>;
}
