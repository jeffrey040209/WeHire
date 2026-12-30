"use client";

import { Download, Eye, LoaderCircle } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Dialog } from "@/components/ui/dialog";
import { cn } from "@/components/ui/styles";

type FileCardProps = {
  /** Small caps line above the name, e.g. "Resume · v2" or "Latest · Version 2". */
  eyebrow: ReactNode;
  filename: string;
  /** "pdf", "docx", or a media type; shown on the paper tile and decides whether Preview is offered. */
  fileType: string;
  sizeBytes: number;
  /** Extra metadata after type and size, e.g. the upload time. */
  detail?: ReactNode;
  /** Fetches the original file. Called for every preview and download so access is rechecked each time. */
  load: (signal: AbortSignal) => Promise<Blob>;
  /** Further actions rendered under the details (e.g. "View extracted text"). */
  footer?: ReactNode;
  className?: string;
};

const TYPES: Record<string, string> = { "application/pdf": "PDF", "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX" };

export function fileSize(bytes: number) {
  return bytes >= 1024 * 1024 ? `${(bytes / 1024 / 1024).toFixed(1)} MB` : `${(bytes / 1024).toFixed(1)} KB`;
}

/** Document card: paper tile with the file type, name and details, an ink Preview button for PDFs and a round download button. */
export function FileCard({ eyebrow, filename, fileType, sizeBytes, detail, load, footer, className }: FileCardProps) {
  const ext = TYPES[fileType] ?? fileType.split("/").pop()?.toUpperCase() ?? "FILE";
  const pdf = ext === "PDF";
  const [busy, setBusy] = useState<"preview" | "download" | null>(null);
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const mounted = useRef(true);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; controller.current?.abort(); }; }, []);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  async function open(download: boolean) {
    if (busy) return;
    setBusy(download ? "download" : "preview"); setError("");
    controller.current = new AbortController();
    try {
      const blob = await load(controller.current.signal);
      if (!mounted.current) return;
      // Previews are re-typed as PDF so the file can only open in the browser's PDF viewer.
      const url = URL.createObjectURL(download ? blob : new Blob([blob], { type: "application/pdf" }));
      if (download) {
        const link = document.createElement("a");
        link.href = url; link.download = filename; link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      } else setPreview(url);
    } catch (reason) {
      if (mounted.current && !controller.current.signal.aborted) setError(reason instanceof Error ? reason.message : "File unavailable.");
    } finally { if (mounted.current) setBusy(null); }
  }

  return <div className={cn("min-w-0 overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-[0_1px_2px_rgb(0_0_0/0.04),0_14px_30px_-22px_rgb(0_0_0/0.35)] transition duration-300 hover:-translate-y-0.5 hover:shadow-[0_1px_2px_rgb(0_0_0/0.04),0_20px_36px_-22px_rgb(0_0_0/0.45)] dark:border-white/10 dark:bg-white/[0.04]", className)}>
    <div className="flex items-center gap-3.5 p-3.5">
      {/* Paper tile: folded corner with the file type, in ink rather than a coloured icon. */}
      <span aria-hidden className="relative grid h-14 w-11 shrink-0 place-items-end overflow-hidden rounded-md rounded-tr-[14px] border border-slate-200 bg-[linear-gradient(180deg,#ffffff,#f3f3f5)] pb-1.5 shadow-[0_4px_10px_-6px_rgb(0_0_0/0.3)] dark:border-white/20 dark:bg-[linear-gradient(180deg,#55555e,#3c3c44)] dark:shadow-[0_6px_14px_-6px_rgb(0_0_0/0.7)]">
        <span className="absolute right-0 top-0 size-3.5 rounded-bl-[5px] border-b border-l border-slate-200 bg-[#e9e9ec] dark:border-white/20 dark:bg-[#6e6e78]" />
        <span className="absolute inset-x-2 top-3 space-y-1"><span className="block h-[2px] w-4/5 rounded bg-slate-200 dark:bg-white/35" /><span className="block h-[2px] w-3/5 rounded bg-slate-200 dark:bg-white/35" /><span className="block h-[2px] w-2/3 rounded bg-slate-200 dark:bg-white/35" /></span>
        <span className="btn-ink relative mx-auto rounded-[4px] px-1 py-px text-[9.5px] font-bold tracking-wider text-white dark:bg-none dark:bg-[#7c3aed]">{ext}</span>
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">{eyebrow}</p>
        <p title={filename} className="mt-0.5 line-clamp-2 text-[14px] font-medium leading-5 text-slate-900 [overflow-wrap:anywhere]">{filename}</p>
        <p className="mt-0.5 truncate text-[12px] text-slate-500"><span className="font-medium text-slate-600">{ext}</span>{sizeBytes > 0 && <> · {fileSize(sizeBytes)}</>}{detail && <> · {detail}</>}</p>
      </div>
      <div className="flex shrink-0 items-center gap-1.5">
        {pdf && <button type="button" disabled={!!busy} onClick={() => void open(false)}
          className="btn-ink inline-flex h-8 items-center gap-1.5 rounded-full pl-2.5 pr-3 text-xs font-medium text-white shadow-[0_6px_14px_-8px_rgb(0_0_0/0.6),inset_0_1px_0_rgb(255_255_255/0.14)] transition hover:-translate-y-px disabled:opacity-60 dark:bg-none dark:bg-[#ededf0] dark:text-[#17171a] dark:shadow-[0_6px_14px_-8px_rgb(0_0_0/0.8)] dark:hover:bg-white">
          {busy === "preview" ? <LoaderCircle aria-label="Loading file" className="size-3.5 animate-spin" /> : <Eye aria-hidden className="size-3.5" />}Preview
        </button>}
        <button type="button" disabled={!!busy} onClick={() => void open(true)} aria-label={`Download original ${filename}`} title="Download original"
          className="grid size-8 place-items-center rounded-full border border-slate-200 bg-white text-slate-600 transition hover:-translate-y-px hover:border-slate-300 hover:text-slate-900 disabled:opacity-50 dark:border-white/25 dark:bg-white/[0.06] dark:text-slate-600 dark:hover:border-white/40 dark:hover:text-white">
          {busy === "download" ? <LoaderCircle aria-label="Downloading file" className="size-3.5 animate-spin" /> : <Download aria-hidden className="size-3.5" />}
        </button>
      </div>
    </div>
    {footer && <div className="flex flex-wrap items-center gap-2 border-t border-slate-200/70 px-3.5 py-2 dark:border-white/10">{footer}</div>}
    {error && <div role="alert" className="border-t border-red-100 bg-red-50/70 px-3.5 py-2 text-xs text-red-700 dark:border-red-500/20 dark:bg-red-500/10 dark:text-red-300">{error}</div>}
    <Dialog open={!!preview} onClose={() => setPreview("")} title={filename} size="lg">
      {/* Not a sandboxed iframe: Chrome blocks its built-in PDF viewer inside sandboxed frames. */}
      <object data={`${preview}#navpanes=0&view=FitH`} type="application/pdf" aria-label={filename} className="h-[62dvh] w-full rounded-xl border border-slate-200 bg-white dark:border-white/10">
        <div className="grid h-full place-items-center p-6 text-center text-sm text-slate-500">This browser cannot show PDFs inline. Download the original to view it.</div>
      </object>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-500">If your browser cannot preview this PDF, download the original.</p>
        <button type="button" disabled={!!busy} onClick={() => void open(true)} className="btn-ink inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-sm font-medium text-white disabled:opacity-60"><Download aria-hidden className="size-4" />Download original</button>
      </div>
    </Dialog>
  </div>;
}
