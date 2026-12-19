"use client";
import { EmailLink } from "@/components/ui/email-link";
import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import Link from "next/link";
import { ArrowRight, FileText, Inbox, RefreshCw, ScanSearch, Trash2, UploadCloud, X } from "lucide-react";
import { API_URL } from "@/lib/api";
import { adminRequest } from "@/lib/admin-api";
import { formatDate, formatTime } from "@/lib/datetime";
import { Alert } from "@/components/ui/feedback";
import { AssessmentInviteLink } from "@/components/assessment-invite-link";
import { useConfirm } from "@/components/ui/dialog";
import { scorePillClass, scoreText } from "@/components/ui/tones";
import { SCREENING_STEPS, ScreeningStepper, timeline, type ScreeningStep } from "@/components/screening-stepper";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";

type Intake = { application_id: number; name: string; email?: string | null; document: { original_filename: string; created_at: string } | null; screening_score: string | null; progress: { id: number; status: string; stage: string | null; failure_code?: string | null; started_at?: string | null; steps?: ScreeningStep[] } | null };

const LIMIT = 20;
const ACCEPT = [".pdf", ".docx"];
const RESUME_COLUMNS = "@2xl:grid-cols-[1rem_minmax(0,1fr)_8.75rem_6.25rem_6rem_11.5rem] @2xl:gap-x-3";
const STAGES: Record<string, string> = {
  "resume.extract": "Reading the resume", "resume.match": "Scoring against the scorecard",
  "resume.recommend": "Preparing the recommendation", "resume.validate": "Checking quality",
};
const TONES = {
  idle: "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-white/75",
  active: "bg-brand-100 text-brand-700 dark:bg-brand-500/[0.18] dark:text-brand-700",
  done: "bg-emerald-50 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300 dark:ring-1 dark:ring-inset dark:ring-emerald-400/25",
  attention: "bg-amber-50 text-amber-800 dark:bg-amber-400/15 dark:text-amber-300 dark:ring-1 dark:ring-inset dark:ring-amber-400/25",
};
const DOTS = { idle: "bg-slate-400", active: "bg-brand-500", done: "bg-emerald-500", attention: "bg-amber-500" };

/** True once the row's name came from the resume, so the file name is worth showing beneath it. */
const fileOnly = (row: Intake) => !!row.document && row.name !== row.document.original_filename.replace(/\.[^.]+$/, "");
const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;
const size = (bytes: number) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

/** Plain-language state for one uploaded resume. */
function describe(progress: Intake["progress"]): { tone: keyof typeof TONES; label: string; detail: string } {
  if (!progress) return { tone: "idle", label: "Ready to screen", detail: "Uploaded, not screened yet" };
  if (progress.status === "failed" || progress.status === "blocked")
    return { tone: "attention", label: "Needs attention", detail: progress.failure_code ? `Screening stopped: ${progress.failure_code.replaceAll("_", " ")}` : "Screening stopped" };
  if (progress.status === "ready" || progress.status === "finished") return { tone: "done", label: "Screened", detail: "Results are ready in Applications" };
  const active = progress.steps ? timeline(progress.started_at, progress.steps).findIndex(step => step.state === "active") : -1;
  return { tone: "active", label: "Screening", detail: active >= 0 ? SCREENING_STEPS[active].detail : (progress.stage && STAGES[progress.stage]) || "Queued for screening" };
}

export function ExternalScreening({ vacancyId, approved }: { vacancyId: number; approved: boolean }) {
  const base = `/staff/vacancies/${vacancyId}/external-screening`;
  const [rows, setRows] = useState<Intake[]>([]), [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number[]>([]), [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [drag, setDrag] = useState(false);
  const [clockOffset, setClockOffset] = useState(0);
  const input = useRef<HTMLInputElement>(null), depth = useRef(0);
  const [confirm, confirmation] = useConfirm();
  const load = useCallback(async () => {
    if (!approved) return;
    try {
      const data = await adminRequest<{ items: Intake[]; server_time?: string }>(`${base}?limit=${LIMIT}&offset=${offset}`);
      const server = data.server_time ? Date.parse(data.server_time) : NaN;
      if (Number.isFinite(server)) setClockOffset(server - Date.now());
      setRows(data.items);
    }
    catch (e) { setError((e as Error).message); }
  }, [approved, base, offset]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0), poll = setInterval(() => void load(), 5000); return () => { clearTimeout(timer); clearInterval(poll); }; }, [load]);

  function take(list: FileList | null) {
    const picked = Array.from(list ?? []);
    const valid = picked.filter(file => ACCEPT.some(ext => file.name.toLowerCase().endsWith(ext)));
    const known = new Set(files.map(file => `${file.name}:${file.size}`));
    const next = [...files, ...valid.filter(file => !known.has(`${file.name}:${file.size}`))];
    if (next.length > LIMIT) { setError(`Choose up to ${LIMIT} resumes per batch.`); return; }
    setFiles(next);
    setError(valid.length < picked.length ? "Only PDF and DOCX files can be uploaded; other files were skipped." : "");
  }
  const dropzone = {
    onDragEnter: (e: DragEvent) => { e.preventDefault(); depth.current += 1; if (!busy) setDrag(true); },
    onDragLeave: (e: DragEvent) => { e.preventDefault(); depth.current = Math.max(0, depth.current - 1); if (!depth.current) setDrag(false); },
    onDragOver: (e: DragEvent) => { e.preventDefault(); e.dataTransfer.dropEffect = busy ? "none" : "copy"; },
    onDrop: (e: DragEvent) => { e.preventDefault(); depth.current = 0; setDrag(false); if (!busy) take(e.dataTransfer.files); },
  };

  async function upload() {
    setBusy(true); setError("");
    const pending: File[] = [], failures: string[] = [];
    try {
      const csrf = await fetch(`${API_URL}/auth/csrf`, { credentials: "include", cache: "no-store" });
      if (!csrf.ok) throw new Error("Unable to verify your session.");
      const token = (await csrf.json()).csrf_token;
      for (const file of files) {
        const form = new FormData(); form.append("file", file);
        try {
          const response = await fetch(`${API_URL}${base}/uploads`, { method: "POST", credentials: "include", headers: { "X-CSRF-Token": token, "Idempotency-Key": crypto.randomUUID() }, body: form });
          if (!response.ok) { const result = await response.json().catch(() => ({})); throw new Error(typeof result.detail === "string" ? result.detail : "Upload failed"); }
        } catch (e) { pending.push(file); failures.push(`${file.name}: ${(e as Error).message}`); }
      }
      setFiles(pending); setError(failures.join(" · ")); await load();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function start() {
    setBusy(true); setError("");
    // Fresh uploads start screening; failed ones resume their existing run, as the row Retry button does.
    const fresh = selected.filter(id => !retryable.has(id)), failures: string[] = [];
    try {
      if (fresh.length) await adminRequest(`${base}/start`, "POST", { application_ids: fresh });
      for (const id of selected) {
        const runId = retryable.get(id);
        if (runId == null) continue;
        try { await adminRequest(`/staff/vacancies/${vacancyId}/pipeline-runs/${runId}/resume`, "POST"); }
        catch (e) { failures.push(`${rows.find(row => row.application_id === id)?.document?.original_filename ?? "Resume"}: ${(e as Error).message}`); }
      }
      setSelected([]); setError(failures.join(" · ")); await load();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function remove(row: Intake) {
    const name = row.document?.original_filename ?? row.name;
    if (!await confirm({ title: "Remove this resume?", tone: "danger", confirmLabel: "Remove resume",
      message: `${name} has not been screened. It will be removed from this vacancy; you can upload it again later.` })) return;
    setBusy(true); setError("");
    try {
      await adminRequest(`${base}/${row.application_id}/archive`, "POST");
      setSelected(values => values.filter(id => id !== row.application_id));
      await load();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function screen(id: number) {
    setBusy(true); setError("");
    try {
      await adminRequest(`${base}/start`, "POST", { application_ids: [id] });
      setSelected(values => values.filter(value => value !== id)); await load();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }
  async function retry(runId: number) {
    setBusy(true); setError("");
    try { await adminRequest(`/staff/vacancies/${vacancyId}/pipeline-runs/${runId}/resume`, "POST"); await load(); }
    catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const retryable = new Map(rows.flatMap(row => row.progress && describe(row.progress).tone === "attention" ? [[row.application_id, row.progress.id] as const] : []));
  const selectable = rows.filter(row => !row.progress || retryable.has(row.application_id)).map(row => row.application_id);
  const retrying = selected.length > 0 && selected.every(id => retryable.has(id));
  const allSelected = selectable.length > 0 && selectable.every(id => selected.includes(id));
  const paged = offset > 0 || rows.length === LIMIT;

  return <section className={cn(cardClass, "p-5 sm:p-8")}>
    <h2 className="text-2xl font-semibold tracking-tight">External screening</h2>
    <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">Upload resumes received through LinkedIn, JobStreet or any other source, then screen them against this vacancy&apos;s scorecard. Results appear in Applications. Mandatory questions, DISC and IQ are skipped for these candidates.</p>

    {!approved ? <div className="mt-6 rounded-2xl bg-slate-50 px-5 py-4 text-sm leading-6 text-slate-600 ring-1 ring-inset ring-slate-200 dark:bg-white/5 dark:text-white/75 dark:ring-white/10">Approve this vacancy and its scorecard first. Uploading opens once the configuration is approved.</div> : <>
      <div {...dropzone} className={cn("mt-6 flex flex-col items-center rounded-2xl border-2 border-dashed px-6 py-9 text-center transition-colors",
        drag ? "border-brand-500 bg-brand-100/60 dark:bg-brand-500/15" : "border-brand-200 bg-brand-50/40 hover:border-brand-300 dark:border-brand-500/30 dark:bg-brand-500/5")}>
        <span aria-hidden className="grid size-12 place-items-center rounded-2xl bg-white text-brand-600 shadow-[0_6px_16px_-8px_var(--color-accent-glow)] ring-1 ring-brand-200 dark:bg-white/10 dark:text-brand-300 dark:ring-brand-500/30"><UploadCloud className="size-5" /></span>
        <p className="mt-4 text-sm font-medium text-slate-800 dark:text-white/90">Drop resumes here, or <button type="button" disabled={busy} onClick={() => input.current?.click()} className="font-semibold text-brand-700 underline-offset-4 hover:underline focus-visible:underline disabled:opacity-50 dark:text-brand-300">browse files</button></p>
        <p className="mt-1 text-xs text-slate-500">PDF or DOCX · up to {LIMIT} per batch</p>
        <input ref={input} type="file" accept={ACCEPT.join(",")} multiple hidden aria-label="Choose resumes to upload" onChange={event => { take(event.target.files); event.target.value = ""; }} />
      </div>

      {files.length > 0 && <div className="mt-4 overflow-hidden rounded-2xl border border-slate-200/80 bg-white/70 dark:border-white/10 dark:bg-white/5">
        <div className="flex items-center justify-between gap-3 border-b border-slate-200/70 px-4 py-2.5 dark:border-white/10">
          <p className="text-sm font-medium">{plural(files.length, "resume")} ready to upload</p>
          <button type="button" disabled={busy} onClick={() => { setFiles([]); setError(""); }} className={buttonClass({ variant: "ghost", size: "sm" })}>Clear</button>
        </div>
        <ul className="max-h-64 divide-y divide-slate-100 overflow-y-auto dark:divide-white/5">{files.map(file => <li key={`${file.name}:${file.size}`} className="flex items-center gap-3 px-4 py-2.5">
          <FileText aria-hidden className="size-4 shrink-0 text-brand-500" />
          <span className="min-w-0 flex-1 truncate text-sm" title={file.name}>{file.name}</span>
          <span className="shrink-0 text-xs tabular-nums text-slate-400">{size(file.size)}</span>
          <button type="button" disabled={busy} aria-label={`Remove ${file.name}`} onClick={() => setFiles(list => list.filter(item => item !== file))} className="grid size-7 shrink-0 place-items-center rounded-full text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:opacity-50 dark:hover:bg-white/10"><X aria-hidden className="size-3.5" /></button>
        </li>)}</ul>
        <div className="flex justify-end border-t border-slate-200/70 px-4 py-3 dark:border-white/10">
          <button type="button" disabled={busy} onClick={() => void upload()} className={buttonClass()}>{busy ? "Uploading…" : `Upload ${plural(files.length, "resume")}`}</button>
        </div>
      </div>}

      {error && <Alert className="mt-4">{error}</Alert>}

      <div className="mt-8 flex flex-wrap items-center justify-between gap-3">
        <h3 className="font-semibold tracking-tight">Uploaded resumes{rows.length > 0 && <span className="ml-2 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium tabular-nums text-slate-600 dark:bg-white/10 dark:text-white/80">{rows.length}</span>}</h3>
        <div className="flex items-center gap-2">
          <button type="button" disabled={busy} onClick={() => void load()} aria-label="Refresh screening progress" className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden /></button>
          <button type="button" disabled={busy || !selected.length} onClick={() => void start()} className={cn(buttonClass({ variant: selected.length ? "primary" : "secondary", size: "sm" }), "dark:disabled:opacity-75")}>{selected.length ? `${retrying ? "Retry" : "Screen"} ${plural(selected.length, "resume")}` : "Select resumes to screen"}</button>
        </div>
      </div>

      <div className="@container mt-3 overflow-hidden rounded-2xl border border-slate-200/80 bg-white/60 dark:border-white/10 dark:bg-white/5">
        {rows.length > 0 ? <>
          <div className={cn("flex items-center gap-4 border-b border-slate-200/70 bg-slate-50/70 px-4 py-2 text-xs font-medium text-slate-500 dark:border-white/10 dark:bg-white/5 @2xl:grid", RESUME_COLUMNS)}>
            <input type="checkbox" aria-label="Select all resumes ready to screen or retry" checked={allSelected} disabled={busy || !selectable.length} onChange={event => setSelected(event.target.checked ? selectable : [])} className="size-4 accent-brand-600" />
            <span>Resume</span><span className="hidden @2xl:block">Status</span><span className="hidden @2xl:block">Screening score</span><span className="hidden @2xl:block" title="Malaysia time">Uploaded at</span>
          </div>
          <ul className="divide-y divide-slate-100 dark:divide-white/5">{rows.map(row => {
            const state = describe(row.progress);
            const score = state.tone === "done" ? row.screening_score : null;
            const uploadedAt = row.document?.created_at;
            return <li key={row.application_id} className={cn("grid grid-cols-[1rem_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 px-4 py-3.5 transition-colors hover:bg-brand-50/40 dark:hover:bg-white/5", RESUME_COLUMNS)}>
              <input type="checkbox" aria-label={`Select ${row.document?.original_filename ?? row.name}`} checked={selected.includes(row.application_id)} disabled={busy || !selectable.includes(row.application_id)}
                onChange={event => setSelected(values => event.target.checked ? [...values, row.application_id] : values.filter(id => id !== row.application_id))} className="size-4 accent-brand-600 disabled:opacity-30" />
              <div className="col-span-2 min-w-0 @2xl:col-span-1">
                <p className="truncate text-sm font-medium" title={row.name}>{row.name}</p>
                {row.email && <p className="mt-0.5 truncate text-xs text-slate-600 dark:text-white/70"><EmailLink email={row.email} /></p>}
                {fileOnly(row) && <p className="mt-0.5 flex min-w-0 items-center gap-1 text-xs text-slate-400 dark:text-white/45" title={row.document!.original_filename}><FileText aria-hidden className="size-3 shrink-0" /><span className="truncate">{row.document!.original_filename}</span></p>}
                <p className={cn("mt-0.5 text-xs", state.tone === "attention" ? "text-amber-700 dark:text-amber-300" : "text-slate-500")}>{state.detail}</p>
              </div>
              <span className="col-start-2 @2xl:col-start-auto"><span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium", TONES[state.tone], state.tone === "active" && "strong-blink")}><span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", DOTS[state.tone])} />{state.label}</span></span>
              <span className={cn("col-span-2 col-start-2 flex items-center whitespace-nowrap text-sm tabular-nums @2xl:col-span-1 @2xl:col-start-auto", score == null && "hidden text-slate-500 @2xl:flex")}>
                {score == null ? "—" : <><span className="mr-2 text-xs font-medium text-slate-500 @2xl:sr-only">Screening score</span>
                  <span title="Out of 100" aria-label={`${scoreText(Number(score))} out of 100`} className={scorePillClass(Number(score))}>{scoreText(Number(score))}</span></>}
              </span>
              <span className="col-span-2 col-start-2 text-xs tabular-nums text-slate-500 @2xl:col-span-1 @2xl:col-start-auto">
                <span className="mr-2 font-medium @2xl:sr-only">Uploaded at</span>
                {uploadedAt ? <time dateTime={uploadedAt.replace(" ", "T")} title="Malaysia time">
                  <span className="whitespace-nowrap @2xl:block">{formatDate(uploadedAt)}</span>{" "}
                  <span className="whitespace-nowrap">{formatTime(uploadedAt)}</span>
                </time> : "—"}
              </span>
              <div className="col-span-2 col-start-2 flex flex-wrap items-center justify-end gap-2 @2xl:col-span-1 @2xl:col-start-auto">
                <AssessmentInviteLink applicationId={row.application_id} />
                {state.tone === "attention" && row.progress && <button type="button" disabled={busy} onClick={() => void retry(row.progress!.id)} className={buttonClass({ variant: "secondary", size: "sm" })}>Retry</button>}
                {row.progress && <Link href={`/staff/resumes?vacancy_id=${vacancyId}&application_id=${row.application_id}`} className="group inline-flex h-8 items-center gap-1 whitespace-nowrap rounded-full bg-white/80 pl-3 pr-2.5 text-xs font-semibold text-slate-700 shadow-[0_1px_2px_rgb(28_23_29/0.06)] ring-1 ring-inset ring-slate-200 transition hover:-translate-y-px hover:text-slate-900 hover:ring-slate-300 hover:shadow-[0_6px_14px_-8px_rgb(28_23_29/0.25)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 active:translate-y-0 dark:bg-white/[0.06] dark:text-white/85 dark:ring-white/15 dark:hover:bg-white/[0.1] dark:hover:text-white">View results<ArrowRight data-button-icon aria-hidden className="size-3.5 transition-transform group-hover:translate-x-0.5" /></Link>}
                {!row.progress && <span className="flex items-center gap-1">
                <button type="button" disabled={busy} onClick={() => void screen(row.application_id)} aria-label={`Screen ${row.document?.original_filename ?? row.name}`}
                  className="inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-full bg-[#1c171d] pl-2.5 pr-3.5 text-xs font-semibold text-white shadow-[0_6px_14px_-8px_rgb(28_23_29/0.5)] transition hover:-translate-y-px hover:bg-[#2c2530] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-2 active:translate-y-0 disabled:pointer-events-none disabled:opacity-50 dark:bg-white dark:text-[#1c171d] dark:hover:bg-white/90 dark:focus-visible:ring-offset-[#26222a]">
                  <ScanSearch aria-hidden className="size-3.5" />Screen
                </button>
                <button type="button" disabled={busy} onClick={() => void remove(row)}
                  aria-label={`Remove ${row.document?.original_filename ?? row.name}`} title="Remove resume"
                  className="grid size-8 shrink-0 place-items-center rounded-full text-slate-400 transition hover:bg-red-50 hover:text-red-600 focus-visible:bg-red-50 focus-visible:text-red-600 disabled:opacity-50 dark:text-white/50 dark:hover:bg-red-500/15 dark:hover:text-red-300">
                  <Trash2 aria-hidden className="size-4" />
                </button>
                </span>}
              </div>
              {state.tone === "active" && row.progress?.steps && <div className="col-[2/-1] pb-1 pt-2">
                <ScreeningStepper startedAt={row.progress.started_at} steps={row.progress.steps} offset={clockOffset} />
              </div>}
            </li>;
          })}</ul>
        </> : <div className="flex flex-col items-center px-6 py-12 text-center">
          <span aria-hidden className="grid size-11 place-items-center rounded-2xl bg-slate-100 text-slate-400 dark:bg-white/10"><Inbox className="size-5" /></span>
          <p className="mt-3 text-sm font-medium text-slate-700 dark:text-white/85">No resumes uploaded yet</p>
          <p className="mt-1 text-xs text-slate-500">Uploaded files appear here, ready to screen.</p>
        </div>}
      </div>

      {paged && <div className="mt-4 flex justify-end gap-2">
        <button type="button" disabled={busy || offset === 0} onClick={() => { setOffset(value => Math.max(0, value - LIMIT)); setSelected([]); }} className={buttonClass({ variant: "ghost", size: "sm" })}>Previous</button>
        <button type="button" disabled={busy || rows.length < LIMIT} onClick={() => { setOffset(value => value + LIMIT); setSelected([]); }} className={buttonClass({ variant: "ghost", size: "sm" })}>Next</button>
      </div>}
    </>}
    {confirmation}
  </section>;
}
