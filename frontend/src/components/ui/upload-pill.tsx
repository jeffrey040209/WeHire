"use client";

import { AnimatePresence, motion } from "motion/react";
import { UploadCloud, X } from "lucide-react";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { buttonClass, cn } from "@/components/ui/styles";

export type UploadStatus = "idle" | "ready" | "uploading" | "done";

type Props = {
  /** idle → ready (file chosen, two-step flows) → uploading → done (shown briefly, then onDoneComplete). */
  status: UploadStatus;
  file?: { name: string; size: number } | null;
  /** 0–100 while uploading; 100 shows "Validating…" until the server responds. */
  progress?: number;
  /** Accepted extensions, e.g. [".pdf", ".docx"]. Dropped files are checked too; the server still validates. */
  accept: string[];
  /** Accessible name of the hidden file input. */
  label: string;
  hint?: string;
  actionLabel?: string;
  doneLabel?: string;
  disabled?: boolean;
  /** Focus target id for the browse button (e.g. "Replace file" scrolls here). */
  id?: string;
  className?: string;
  onFile: (file: File) => void;
  /** Omit for one-step flows where choosing a file starts the upload. */
  onUpload?: () => void;
  onClear?: () => void;
  onReject?: (message: string) => void;
  onDoneComplete?: () => void;
};

const ease = [0.22, 1, 0.36, 1] as const;
/** Content swaps: soft blur-and-slide rather than scaling, so nothing "zooms". */
const swap = {
  initial: { opacity: 0, y: 8, filter: "blur(6px)" },
  animate: { opacity: 1, y: 0, filter: "blur(0px)" },
  exit: { opacity: 0, y: -8, filter: "blur(6px)" },
  transition: { duration: 0.32, ease },
} as const;
const kb = (bytes: number) => bytes < 1048576 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;

function FileChip({ name }: { name: string }) {
  const ext = name.split(".").pop()?.toUpperCase() ?? "FILE";
  return <span aria-hidden className={cn("shrink-0 rounded-md px-1.5 py-0.5 text-[0.65rem] font-bold tracking-wide text-white", ext === "PDF" ? "bg-red-500" : "bg-sky-500")}>{ext}</span>;
}

/** Tick that draws itself in. */
function DrawnCheck() {
  return <motion.span initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.25, delay: 0.1 }} className="grid size-7 place-items-center rounded-full bg-white/20 ring-1 ring-inset ring-white/30">
    <svg aria-hidden viewBox="0 0 24 24" className="size-4" fill="none" stroke="currentColor" strokeWidth={3} strokeLinecap="round" strokeLinejoin="round">
      <motion.path d="M5 12.5l4.5 4.5L19 7.5" initial={{ pathLength: 0 }} animate={{ pathLength: 1 }} transition={{ duration: 0.45, delay: 0.25, ease: "easeOut" }} />
    </svg>
  </motion.span>;
}

/** Pill-shaped drag-and-drop upload with a live progress fill that completes into the success state. */
export function UploadPill({ status, file, progress = 0, accept, label, hint = "Drop a file here", actionLabel = "Upload", doneLabel = "Uploaded", disabled, id, className, onFile, onUpload, onClear, onReject, onDoneComplete }: Props) {
  const input = useRef<HTMLInputElement>(null), depth = useRef(0), done = useRef(onDoneComplete);
  const [drag, setDrag] = useState(false);
  const canPick = !disabled && (status === "idle" || status === "ready");
  const pct = Math.max(0, Math.min(100, Math.round(progress)));
  const finished = status === "done", uploading = status === "uploading";
  useEffect(() => { done.current = onDoneComplete; }, [onDoneComplete]);
  useEffect(() => { if (!finished) return; const timer = setTimeout(() => done.current?.(), 2600); return () => clearTimeout(timer); }, [finished]);

  function take(list: FileList | null | undefined) {
    const next = list?.[0];
    if (!next) return;
    if (!accept.some(ext => next.name.toLowerCase().endsWith(ext))) { onReject?.(`Choose a ${accept.map(e => e.slice(1).toUpperCase()).join(" or ")} file.`); return; }
    onFile(next);
  }
  const browse = () => { if (canPick) input.current?.click(); };
  const dragProps = {
    onDragEnter: (e: DragEvent) => { e.preventDefault(); if (!canPick) return; depth.current += 1; setDrag(true); },
    onDragLeave: (e: DragEvent) => { e.preventDefault(); depth.current = Math.max(0, depth.current - 1); if (!depth.current) setDrag(false); },
    onDragOver: (e: DragEvent) => { e.preventDefault(); e.dataTransfer.dropEffect = canPick ? "copy" : "none"; },
    onDrop: (e: DragEvent) => { e.preventDefault(); depth.current = 0; setDrag(false); if (canPick) take(e.dataTransfer.files); },
  };

  return <div className={cn("relative flex min-h-24 items-center justify-center pt-8", className)} {...dragProps}>
    <input ref={input} type="file" hidden accept={accept.join(",")} aria-label={label} disabled={!canPick} onChange={e => { take(e.target.files); e.target.value = ""; }} />
    <div className={cn("group relative w-full transition-opacity duration-300", disabled && !uploading && !finished && "opacity-60")}>
      {/* Soft hover / drag halo (opacity only) */}
      <span aria-hidden className={cn("pointer-events-none absolute -inset-1 rounded-full bg-gradient-to-r from-brand-400 via-fuchsia-400 to-emerald-400 opacity-0 blur-xl transition-opacity duration-500",
        canPick && !drag && "group-hover:opacity-35", drag && "!opacity-0", finished && "from-emerald-400 via-emerald-400 to-teal-400 !opacity-40")} />

      {/* Dragged file preview glides in and floats */}
      <AnimatePresence>{drag && <motion.span aria-hidden key="ghost" initial={{ opacity: 0, y: 12, rotate: -2 }} animate={{ opacity: 1, y: [0, -4, 0], rotate: -8 }} exit={{ opacity: 0, y: 8, transition: { duration: 0.2 } }}
        transition={{ y: { repeat: Infinity, duration: 1.8, ease: "easeInOut" }, opacity: { duration: 0.25 }, rotate: { duration: 0.4, ease } }}
        className="absolute -top-7 left-10 z-10 flex h-14 w-11 flex-col gap-1 rounded-md bg-white p-1.5 shadow-lg ring-1 ring-slate-200 dark:bg-slate-800">
        <span className="h-0.5 w-6 rounded bg-slate-300" /><span className="h-0.5 w-4 rounded bg-slate-300" /><span className="h-0.5 w-5 rounded bg-slate-300" /><span className="mt-auto self-start rounded-sm bg-red-500 px-1 text-[0.5rem] font-bold text-white">{accept[0]?.slice(1).toUpperCase()}</span>
      </motion.span>}</AnimatePresence>

      {/* Percentage rides the fill edge */}
      <AnimatePresence>{uploading && <motion.span aria-hidden key="pct" {...swap} style={{ left: `clamp(2.75rem, ${pct}%, calc(100% - 2.75rem))` }}
        className="absolute -top-7 -translate-x-1/2 whitespace-nowrap text-sm font-semibold tabular-nums text-emerald-600 transition-[left] duration-500 ease-out dark:text-emerald-400">{pct >= 100 ? "Validating…" : `${pct}%`}</motion.span>}</AnimatePresence>

      <div role={uploading ? "progressbar" : undefined} aria-label={uploading ? `Uploading ${file?.name ?? "file"}` : undefined} aria-valuenow={uploading ? pct : undefined} aria-valuemin={uploading ? 0 : undefined} aria-valuemax={uploading ? 100 : undefined}
        className={cn("relative flex h-16 items-center gap-1.5 overflow-hidden rounded-full border-2 p-1.5 transition-[background-color,border-color,box-shadow] duration-500",
          drag ? "border-dashed border-emerald-500 bg-emerald-50 shadow-[0_0_0_6px_rgb(16_185_129/0.08)]"
          : finished ? "border-transparent bg-white shadow-[0_14px_34px_-12px_rgb(5_150_105/0.55)] dark:bg-white/[0.06]"
          : "border-transparent bg-white shadow-[0_10px_30px_-14px_rgb(15_23_42/0.35)] ring-1 ring-slate-200/80 dark:bg-white/[0.06] dark:ring-white/10")}>

        {/* Progress fill; on success it completes and deepens into the solid green state */}
        <AnimatePresence>{(uploading || finished) && <motion.span aria-hidden key="fill" initial={{ width: "0%", opacity: 1 }} animate={{ width: finished ? "100%" : `${pct}%` }} exit={{ opacity: 0, transition: { duration: 0.45, ease } }}
          transition={{ width: { duration: finished ? 0.35 : 0.5, ease } }} className="absolute inset-y-0 left-0 overflow-hidden bg-gradient-to-r from-emerald-50 via-emerald-100 to-emerald-200">
          <motion.span initial={false} animate={{ opacity: finished ? 1 : 0 }} transition={{ duration: 0.45, ease, delay: finished ? 0.15 : 0 }} className="absolute inset-0 bg-gradient-to-r from-emerald-500 to-emerald-600" />
          {uploading && <motion.span initial={{ x: "-100%" }} animate={{ x: "320%" }} transition={{ repeat: Infinity, duration: 1.8, ease: "linear" }} className="absolute inset-y-0 w-1/3 bg-gradient-to-r from-transparent via-white/50 to-transparent dark:via-white/10" />}
          {finished && <motion.span initial={{ x: "-120%" }} animate={{ x: "420%" }} transition={{ duration: 0.9, delay: 0.45, ease }} className="absolute inset-y-0 w-1/4 skew-x-[-20deg] bg-gradient-to-r from-transparent via-white/35 to-transparent" />}
          <motion.span animate={{ opacity: finished ? 0 : 1 }} transition={{ duration: 0.2 }} className="absolute inset-y-1.5 right-0 w-4 rounded-full bg-emerald-500 blur-[3px]" />
        </motion.span>}</AnimatePresence>

        {/* Browse cell + divider fade away for the success message */}
        <motion.div initial={false} animate={{ opacity: finished ? 0 : 1, filter: finished ? "blur(4px)" : "blur(0px)" }} transition={{ duration: 0.3, ease }} className="relative flex shrink-0 items-center gap-1.5">
          <button type="button" id={id} onClick={browse} disabled={!canPick} tabIndex={finished ? -1 : undefined} aria-label={status === "ready" ? "Choose a different file" : `Browse for ${label.toLowerCase()}`}
            className={cn("grid size-12 place-items-center rounded-full ring-1 transition-colors duration-300", drag ? "bg-white text-emerald-600 ring-emerald-300 dark:bg-white/10" : "bg-slate-50 text-slate-500 ring-slate-200/80 enabled:hover:text-brand-600")}>
            <motion.span animate={{ y: drag ? -2 : 0 }} transition={{ duration: 0.35, ease }}><UploadCloud aria-hidden className="size-5" /></motion.span>
          </button>
          <span aria-hidden className={cn("h-8 w-px transition-colors", drag ? "bg-emerald-300" : "bg-slate-200")} />
        </motion.div>

        <div className={cn("flex min-w-0 flex-1 items-center justify-center gap-2 px-2 text-sm", finished ? "absolute inset-0" : "relative")}>
          <AnimatePresence mode="wait" initial={false}>
            {finished ? <motion.span key="done" {...swap} transition={{ ...swap.transition, delay: 0.25 }} role="status" className="flex items-center gap-2.5 font-semibold text-white"><DrawnCheck />{doneLabel}</motion.span>
            : drag ? <motion.span key="drop" {...swap} className="font-semibold text-emerald-700">Release to upload</motion.span>
            : status === "idle" ? <motion.button key="idle" type="button" {...swap} onClick={browse} disabled={!canPick} tabIndex={-1} className="min-w-0 truncate text-slate-600 disabled:cursor-not-allowed"><span className="font-medium text-slate-800">{hint}</span> or <span className="font-medium text-brand-600 underline-offset-2 group-hover:underline">browse</span></motion.button>
            : <motion.span key={`file-${file?.name}`} {...swap} className="flex min-w-0 items-center gap-2">
                {file && <FileChip name={file.name} />}<span className="min-w-0 truncate font-semibold text-slate-800">{file?.name}</span>{file && status === "ready" && <span className="hidden shrink-0 text-xs text-slate-500 sm:inline">{kb(file.size)}</span>}
              </motion.span>}
          </AnimatePresence>
        </div>

        <AnimatePresence>{status === "ready" && !drag && <motion.div key="actions" initial={{ opacity: 0, x: 12 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 12 }} transition={{ duration: 0.3, ease }} className="relative flex h-full shrink-0 items-center gap-1">
          {onClear && <button type="button" onClick={onClear} disabled={disabled} aria-label="Clear selected file" className="grid size-9 place-items-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-700"><X aria-hidden className="size-4" /></button>}
          {onUpload && <button type="button" onClick={onUpload} disabled={disabled} className={buttonClass({ className: "h-full px-5 hover:translate-y-0" })}>{actionLabel}</button>}
        </motion.div>}</AnimatePresence>
      </div>
      <span className="sr-only" aria-live="polite">{uploading ? (pct >= 100 ? "Validating file" : "") : status === "ready" ? `${file?.name} selected` : ""}</span>
    </div>
  </div>;
}
