"use client";

import Image from "next/image";
import { Download, Eye, ImageIcon, LoaderCircle, Maximize2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { API_URL } from "@/lib/api";
import { Dialog } from "@/components/ui/dialog";
import { cn } from "@/components/ui/styles";
import type { Attachment } from "./contracts";

/** Only backend-generated, scoped paths are usable; no model URLs or active content. */
function filePath(file: Attachment) {
  const base = `/staff/applications/${file.application_id}`;
  const path = file.kind === "resume"
    ? `${base}/resumes/${file.record_id}/download`
    : `${base}/assessments/${file.submission_id}/images/${file.record_id}`;
  if (file.url !== path || ![file.application_id, file.record_id].every(n => Number.isSafeInteger(n) && n > 0)) {
    throw new Error("Attachment reference is unavailable.");
  }
  return path;
}

async function loadFile(file: Attachment, signal?: AbortSignal) {
  const response = await fetch(`${API_URL}${filePath(file)}`, { credentials: "include", cache: "no-store", signal });
  if (!response.ok) throw new Error(response.status === 403 || response.status === 404
    ? "This file is no longer available to your account." : "Could not load this file. Please try again.");
  const media = response.headers.get("content-type")?.split(";")[0].trim();
  if (media !== file.media_type || !["image/png", "image/jpeg", "image/webp", "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"].includes(media)) {
    throw new Error("The file type could not be verified.");
  }
  return response.blob();
}

function AttachmentCard({ file }: { file: Attachment }) {
  const image = file.media_type.startsWith("image/");
  const pdf = file.media_type === "application/pdf";
  const [thumbnail, setThumbnail] = useState("");
  const [preview, setPreview] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(0);
  const mounted = useRef(true);
  const controller = useRef<AbortController | null>(null);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; controller.current?.abort(); };
  }, []);
  useEffect(() => {
    if (!image) return;
    const abort = new AbortController();
    let url = "";
    loadFile(file, abort.signal).then(blob => {
      url = URL.createObjectURL(blob);
      setThumbnail(url);
      setError("");
    }).catch(reason => { if (!abort.signal.aborted) setError(reason.message); });
    return () => { abort.abort(); if (url) URL.revokeObjectURL(url); };
  }, [file, image, retry]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);

  async function open(download = false) {
    if (busy) return;
    setBusy(true); setError("");
    controller.current = new AbortController();
    try {
      // Re-fetch for each action, even if a thumbnail is cached: recheck current permissions.
      const blob = await loadFile(file, controller.current.signal);
      if (!mounted.current) return;
      // Previews are re-typed to the verified media type, so a PDF can only ever open in the browser's PDF viewer.
      const url = URL.createObjectURL(download ? blob : new Blob([blob], { type: file.media_type }));
      if (download) {
        const link = document.createElement("a");
        link.href = url; link.download = file.filename; link.click();
        window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      } else setPreview(url);
    } catch (reason) {
      if (mounted.current && !controller.current.signal.aborted) setError(reason instanceof Error ? reason.message : "File unavailable.");
    } finally { if (mounted.current) setBusy(false); }
  }

  const kind = KIND[file.kind];
  const ext = EXTENSION[file.media_type] ?? file.filename.split(".").pop()?.toUpperCase() ?? "FILE";
  const size = file.size_bytes >= 1024 * 1024 ? `${(file.size_bytes / 1024 / 1024).toFixed(1)} MB` : `${(file.size_bytes / 1024).toFixed(1)} KB`;
  const meta = (withApplication: boolean) => <p className="mt-0.5 truncate text-[12px] text-slate-500"><span className="font-medium text-slate-600">{ext}</span> · {size}{withApplication && ` · Application ${file.application_id}`}</p>;
  const actions = <div className="flex shrink-0 items-center gap-1.5">
    {(image || pdf) && <button type="button" disabled={busy} onClick={() => void open()}
      className="btn-ink inline-flex h-8 items-center gap-1.5 rounded-full pl-2.5 pr-3 text-xs font-medium text-white shadow-[0_6px_14px_-8px_rgb(0_0_0/0.6),inset_0_1px_0_rgb(255_255_255/0.14)] transition hover:-translate-y-px disabled:opacity-60 dark:bg-none dark:bg-[#ededf0] dark:text-[#17171a] dark:shadow-[0_6px_14px_-8px_rgb(0_0_0/0.8)] dark:hover:bg-white">
      {busy ? <LoaderCircle aria-label="Loading file" className="size-3.5 animate-spin" /> : <Eye aria-hidden className="size-3.5" />}{image ? "View" : "Preview"}
    </button>}
    <button type="button" disabled={busy} onClick={() => void open(true)} aria-label={`Download original ${file.filename}`} title="Download original"
      className="grid size-8 place-items-center rounded-full border border-slate-200 bg-white text-slate-600 transition hover:-translate-y-px hover:border-slate-300 hover:text-slate-900 disabled:opacity-50 dark:border-white/25 dark:bg-white/[0.06] dark:text-slate-600 dark:hover:border-white/40 dark:hover:text-white">
      {busy && !(image || pdf) ? <LoaderCircle aria-label="Loading file" className="size-3.5 animate-spin" /> : <Download aria-hidden className="size-3.5" />}
    </button>
  </div>;

  return <li className={cn("group/file min-w-0 overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-[0_1px_2px_rgb(0_0_0/0.04),0_14px_30px_-22px_rgb(0_0_0/0.35)] transition duration-300 hover:-translate-y-0.5 hover:shadow-[0_1px_2px_rgb(0_0_0/0.04),0_20px_36px_-22px_rgb(0_0_0/0.45)] dark:border-white/10 dark:bg-white/[0.04]")}>
    {image ? <>
      {/* Framed preview: the image sits on a soft mat; hover zooms gently and reveals a View cue. */}
      <button type="button" disabled={busy} onClick={() => void open()} aria-label={`View ${file.filename}`}
        className="relative block aspect-[16/10] w-full overflow-hidden bg-[radial-gradient(120%_100%_at_50%_0%,#f7f7f8,#ebebee)] dark:bg-[radial-gradient(120%_100%_at_50%_0%,#26262b,#18181c)]">
        {thumbnail ? <Image src={thumbnail} alt={file.filename} fill unoptimized sizes="420px" className="object-contain p-3 drop-shadow-[0_8px_16px_rgb(0_0_0/0.12)] transition duration-500 ease-out group-hover/file:scale-[1.03]" />
          : <span className="absolute inset-0 grid place-items-center">{error ? <ImageIcon aria-hidden className="size-7 text-slate-300" /> : <span className="h-full w-full animate-pulse bg-slate-200/50 dark:bg-white/5" />}</span>}
        <span className="absolute left-2.5 top-2.5 rounded-full bg-black/55 px-2.5 py-1 text-[11px] font-semibold uppercase tracking-[0.12em] text-white ring-1 ring-inset ring-white/15 backdrop-blur-md">{kind} · v{file.version}</span>
        <span aria-hidden className="absolute inset-x-0 bottom-0 flex justify-end bg-gradient-to-t from-black/45 to-transparent p-2.5 opacity-0 transition duration-300 group-hover/file:opacity-100">
          <span className="inline-flex items-center gap-1 rounded-full bg-white/90 px-2.5 py-1 text-[12px] font-medium text-[#111114] shadow-sm"><Maximize2 className="size-3" />View</span>
        </span>
      </button>
      <div className="flex items-center gap-3 border-t border-slate-200/70 px-3.5 py-3 dark:border-white/10">
        <div className="min-w-0 flex-1"><p title={file.filename} className="line-clamp-2 text-[14px] font-medium leading-5 text-slate-900 [overflow-wrap:anywhere]">{file.filename}</p>{meta(true)}</div>
        {actions}
      </div>
    </> : <div className="flex items-center gap-3.5 p-3.5">
      {/* Paper tile: folded corner with the file type, in ink rather than a coloured icon. */}
      <span aria-hidden className="relative grid h-14 w-11 shrink-0 place-items-end overflow-hidden rounded-md rounded-tr-[14px] border border-slate-200 bg-[linear-gradient(180deg,#ffffff,#f3f3f5)] pb-1.5 shadow-[0_4px_10px_-6px_rgb(0_0_0/0.3)] dark:border-white/20 dark:bg-[linear-gradient(180deg,#55555e,#3c3c44)] dark:shadow-[0_6px_14px_-6px_rgb(0_0_0/0.7)]">
        <span className="absolute right-0 top-0 size-3.5 rounded-bl-[5px] border-b border-l border-slate-200 bg-[#e9e9ec] dark:border-white/20 dark:bg-[#6e6e78]" />
        <span className="absolute inset-x-2 top-3 space-y-1"><span className="block h-[2px] w-4/5 rounded bg-slate-200 dark:bg-white/35" /><span className="block h-[2px] w-3/5 rounded bg-slate-200 dark:bg-white/35" /><span className="block h-[2px] w-2/3 rounded bg-slate-200 dark:bg-white/35" /></span>
        <span className="btn-ink relative mx-auto rounded-[4px] px-1 py-px text-[9.5px] font-bold tracking-wider text-white dark:bg-none dark:bg-[#7c3aed]">{ext}</span>
      </span>
      <div className="min-w-0 flex-1">
        <p className="truncate text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">{kind} · v{file.version}</p>
        <p title={file.filename} className="mt-0.5 line-clamp-2 text-[14px] font-medium leading-5 text-slate-900 [overflow-wrap:anywhere]">{file.filename}</p>
        {meta(false)}
      </div>
      {actions}
    </div>}
    {error && <div role="alert" className="border-t border-red-100 bg-red-50/70 px-3.5 py-2 text-xs text-red-700 dark:border-red-500/20 dark:bg-red-500/10 dark:text-red-300">{error} {image && <button type="button" onClick={() => setRetry(n => n + 1)} className="font-medium underline">Retry preview</button>}</div>}
    <Dialog open={!!preview} onClose={() => setPreview("")} title={file.filename} description={file.label} size="lg">
      {image ? <div className="relative h-[62dvh] overflow-hidden rounded-xl bg-[radial-gradient(120%_100%_at_50%_0%,#f7f7f8,#ebebee)] dark:bg-[radial-gradient(120%_100%_at_50%_0%,#26262b,#18181c)]"><Image src={preview} alt={file.filename} fill unoptimized sizes="90vw" className="object-contain p-4"/></div>
        // Not a sandboxed iframe: Chrome blocks its built-in PDF viewer inside sandboxed frames ("This page has been blocked").
        : <object data={`${preview}#navpanes=0&view=FitH`} type="application/pdf" aria-label={file.filename} className="h-[62dvh] w-full rounded-xl border border-slate-200 bg-white dark:border-white/10">
          <div className="grid h-full place-items-center p-6 text-center text-sm text-slate-500">This browser cannot show PDFs inline. Download the original to view it.</div>
        </object>}
      <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-500">{pdf ? "If your browser cannot preview this PDF, download the original." : `${ext} · ${size}`}</p>
        <button type="button" disabled={busy} onClick={() => void open(true)} className="btn-ink inline-flex h-9 items-center gap-1.5 rounded-full px-4 text-sm font-medium text-white disabled:opacity-60"><Download aria-hidden className="size-4" />Download original</button>
      </div>
    </Dialog>
  </li>;
}

const KIND: Record<Attachment["kind"], string> = { resume: "Resume", disc: "DISC", iq: "IQ" };
const EXTENSION: Record<string, string> = { "application/pdf": "PDF", "image/png": "PNG", "image/jpeg": "JPG", "image/webp": "WEBP",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "DOCX" };

export function AttachmentCards({ attachments }: { attachments: Attachment[] }) {
  return <ul aria-label="Application attachments" className="mt-4 grid max-w-[28rem] grid-cols-1 gap-2.5">
    {attachments.map(file => <AttachmentCard key={file.id} file={file}/>)}
  </ul>;
}
