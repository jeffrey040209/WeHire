"use client";

import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowRight, ChevronRight, CircleCheck, ClipboardPaste, X } from "lucide-react";
import { Alert, Spinner } from "@/components/ui/feedback";
import { buttonClass, cn, textareaClass } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import type { Brief } from "@/lib/vacancies";

type ImportJob = { id: number; status: string; failure_reason?: string | null; form: null | { values: Partial<Brief>; notes: string[] } };
const LIMIT = 20000;
const active = (status: string) => status === "queued" || status === "running";

/**
 * "Paste a job ad": HR pastes a published ad (JobStreet, LinkedIn…) and one AI call reads it into the role
 * form. The values land in the form as unsaved changes; nothing is saved until HR saves the role brief.
 */
export function JobAdImport({ vacancyId, versionId, onFill }: {
  vacancyId: number; versionId: number;
  /** Places the values in the form; resolves false when staff decline to replace what is there. */
  onFill: (values: Partial<Brief>, jobId: number) => Promise<boolean>;
}) {
  const base = `/staff/vacancies/${vacancyId}/versions/${versionId}/drafting/job-ad/jobs`;
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [job, setJob] = useState<ImportJob | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [notes, setNotes] = useState<string[] | null>(null);
  const pending = useRef<{ text: string; key: string } | null>(null);
  const applied = useRef<number | null>(null);
  const running = Boolean(job && active(job.status));

  // Poll the job until the AI has read the ad, then place the values in the form once.
  useEffect(() => {
    if (!job || !active(job.status)) return;
    const timer = setInterval(async () => {
      try { setJob(await request<ImportJob>(`${base}/${job.id}`)); } catch (e) { setError((e as Error).message); }
    }, 2000);
    return () => clearInterval(timer);
  }, [job, base]);
  useEffect(() => {
    if (!job || job.status !== "succeeded" || !job.form || applied.current === job.id) return;
    applied.current = job.id;
    const form = job.form;
    void onFill(form.values, job.id).then(kept => {
      if (!kept) return;
      setNotes(form.notes); setText(""); setOpen(false); pending.current = null;
    });
  }, [job, onFill]);

  async function read() {
    const value = text.trim();
    if (value.length < 40 || busy || running) return;
    setBusy(true); setError(""); setNotes(null);
    // A new key per new text, and after a failed attempt, so trying again starts a fresh job.
    if (pending.current?.text !== value || job?.status === "failed") pending.current = { text: value, key: crypto.randomUUID() };
    try { setJob(await request<ImportJob>(base, "POST", { text: value }, { "Idempotency-Key": pending.current.key })); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  async function pasteClipboard() {
    try { setText((await navigator.clipboard.readText()).slice(0, LIMIT)); setError(""); }
    catch { setError("The browser blocked clipboard access. Click in the box and paste with Ctrl+V or ⌘V instead."); }
  }

  const failed = job?.status === "failed";
  const locked = busy || running;
  return <section aria-labelledby="job-ad-import-title" className={cn("relative overflow-hidden rounded-[1.75rem] border transition-colors",
    open ? "border-brand-300/70 bg-white/80 shadow-[0_18px_50px_-30px_rgba(91,33,182,0.45)] dark:border-white/15 dark:bg-white/[0.06]"
      : "border-brand-200/70 bg-gradient-to-br from-white/90 via-brand-50/60 to-brand-100/40 dark:border-white/10 dark:from-white/[0.06] dark:via-white/[0.04] dark:to-white/[0.02]")}>
    <div className="flex flex-col gap-4 p-4 sm:flex-row sm:items-center sm:gap-5 sm:p-5">
      <AdToForm />
      <div className="min-w-0 flex-1">
        <h3 id="job-ad-import-title" className="text-[15px] font-semibold tracking-tight text-slate-900">Start from a job ad you already have</h3>
        <p className="mt-1 max-w-xl text-[13px] leading-5 text-slate-500">Paste it from JobStreet, LinkedIn or your careers page. The form below fills in, and you check it before saving.</p>
        {!open && <ul aria-label="Fields it fills" className="mt-3 flex flex-wrap gap-1.5">
          {["Title", "Location", "Levels and years", "Salary", "Description", "Responsibilities"].map(field =>
            <li key={field} className="rounded-full bg-white/85 px-2.5 py-1 text-[11px] font-medium text-slate-600 ring-1 ring-inset ring-brand-200/70 dark:bg-white/10 dark:ring-white/10">{field}</li>)}
        </ul>}
      </div>
      <button type="button" aria-expanded={open} aria-controls="job-ad-import" onClick={() => setOpen(value => !value)}
        className={cn("inline-flex h-10 shrink-0 items-center justify-center gap-2 self-start rounded-full px-4 text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-2 sm:self-center",
          open ? "text-slate-600 hover:bg-slate-100 hover:text-slate-900" : "bg-[#1c171d] text-white shadow-sm hover:bg-black dark:bg-white dark:text-[#1c171d] dark:hover:bg-white/90")}>
        {open ? <><X aria-hidden className="size-4" />Close</> : <><ClipboardPaste aria-hidden className="size-4" />Paste a job ad</>}
      </button>
    </div>
    {open && <div id="job-ad-import" className="border-t border-brand-100 px-4 pb-4 pt-4 sm:px-5 sm:pb-5 dark:border-white/10">
      <ol className="mb-3 flex flex-wrap items-center gap-x-2 gap-y-1.5 text-xs text-slate-500">
        {[<>Open the ad</>, <>Select everything with <Kbd>Ctrl A</Kbd> or <Kbd>⌘A</Kbd></>, <>Copy and paste it below</>].map((step, index) =>
          <li key={index} className="inline-flex items-center gap-2">{index > 0 && <ChevronRight aria-hidden className="size-3.5 text-slate-300" />}
            <span className="grid size-5 place-items-center rounded-full bg-brand-100 text-[10px] font-semibold text-brand-700 dark:bg-white/10">{index + 1}</span>{step}</li>)}
      </ol>
      <div className="relative">
        <label htmlFor="job-ad-text" className="sr-only">Job ad text</label>
        <textarea id="job-ad-text" value={text} maxLength={LIMIT} rows={9} onChange={e => setText(e.target.value)} disabled={locked}
          placeholder="Paste the whole page. Extras like “Posted 28d ago” or “Apply now” are ignored."
          className={cn(textareaClass, "w-full resize-y bg-white pb-9 pt-3 leading-6 dark:bg-white/5")} />
        <div className="pointer-events-none absolute inset-x-3 bottom-2.5 flex items-center justify-between gap-3">
          {!text && <button type="button" onClick={() => void pasteClipboard()} disabled={locked}
            className="pointer-events-auto inline-flex items-center gap-1.5 rounded-full bg-brand-50 px-3 py-1 text-xs font-medium text-brand-700 ring-1 ring-inset ring-brand-200 transition hover:bg-brand-100 dark:bg-white/10 dark:ring-white/10">
            <ClipboardPaste aria-hidden className="size-3.5" />Paste from clipboard</button>}
          <span className="ml-auto text-[11px] tabular-nums text-slate-400">{text.length.toLocaleString()} / {LIMIT.toLocaleString()}</span>
        </div>
      </div>
      {(error || failed) && <div className="mt-3 space-y-2">
        {error && <Alert>{error}</Alert>}
        {failed && <Alert title="The ad could not be read">{job?.failure_reason ?? "Try again, or fill in the form yourself."}</Alert>}
      </div>}
      <div className="mt-4 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs leading-5 text-slate-500" role="status">{running ? <span className="inline-flex items-center gap-2 text-brand-700"><Spinner />Reading the job ad…</span>
          : "Only what the ad says is filled in. Nothing is saved until you save the role brief."}</p>
        <button type="button" onClick={() => void read()} disabled={locked || text.trim().length < 40} className={cn(buttonClass(), "shrink-0")}>
          {locked ? <Spinner /> : <ArrowDown aria-hidden />}Fill the form</button>
      </div>
    </div>}
    {notes && <div className="flex gap-3 border-t border-brand-100 px-4 py-3.5 sm:px-5 dark:border-white/10" role="status">
      <CircleCheck aria-hidden className="mt-0.5 size-4 shrink-0 text-emerald-600" />
      <div className="min-w-0 text-sm"><p className="font-medium text-slate-800">Filled from the job ad. Review the fields, then save the role brief.</p>
        {notes.length > 0 && <ul className="mt-1.5 list-disc space-y-1 pl-4 text-xs leading-5 text-slate-600">{notes.map(note => <li key={note}>{note}</li>)}</ul>}</div>
      <button type="button" onClick={() => setNotes(null)} aria-label="Dismiss" className="-m-1 grid size-7 shrink-0 place-items-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X className="size-3.5" /></button>
    </div>}
  </section>;
}

function Kbd({ children }: { children: React.ReactNode }) {
  return <kbd className="rounded-md border border-slate-200 bg-white px-1.5 py-px font-sans text-[10px] font-medium text-slate-600 shadow-[0_1px_0_rgba(15,23,42,0.08)] dark:border-white/15 dark:bg-white/10">{children}</kbd>;
}

/** A small picture of the idea: a posted ad on the left turning into filled form fields on the right. */
function AdToForm() {
  return <div aria-hidden className="relative hidden h-[68px] w-[118px] shrink-0 sm:block">
    <div className="absolute left-0 top-1.5 h-[56px] w-[46px] -rotate-6 rounded-lg bg-white p-1.5 shadow-sm ring-1 ring-slate-200/80 dark:bg-white/10 dark:ring-white/10">
      <div className="h-1.5 w-7 rounded-full bg-slate-300 dark:bg-white/30" />
      {[9, 7, 8, 6, 8].map((w, i) => <div key={i} className="mt-1 h-1 rounded-full bg-slate-200 dark:bg-white/15" style={{ width: `${w * 4}px` }} />)}
    </div>
    <ArrowRight className="absolute left-[50px] top-[26px] size-3.5 text-brand-400" />
    <div className="absolute right-0 top-0 h-[64px] w-[52px] rounded-lg bg-white p-1.5 shadow-[0_8px_20px_-10px_rgba(91,33,182,0.5)] ring-1 ring-brand-200 dark:bg-white/10 dark:ring-white/15">
      {[0, 1, 2].map(i => <div key={i} className={cn(i > 0 && "mt-1.5")}><div className="h-0.5 w-4 rounded-full bg-slate-300 dark:bg-white/25" />
        <div className="mt-0.5 h-2.5 rounded-[4px] bg-brand-100 ring-1 ring-inset ring-brand-200/80 dark:bg-white/15 dark:ring-white/10"><div className="ml-1 h-full rounded-[3px] bg-brand-400/50" style={{ width: `${[60, 75, 45][i]}%` }} /></div></div>)}
    </div>
  </div>;
}
