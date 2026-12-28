"use client";
import { EmailLink } from "@/components/ui/email-link";
import { useCallback, useEffect, useRef, useState, type DragEvent, type ReactNode } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { ArrowRight, Check, FileText, Inbox, Layers, Link2, Minus, PauseCircle, RefreshCw, RotateCcw, ScanSearch, Trash2, UploadCloud, X } from "lucide-react";
import { LEVELS, levelLabel } from "@/lib/vacancies";
import { experienceText } from "@/components/level-tag";
import { API_URL } from "@/lib/api";
import { adminRequest } from "@/lib/admin-api";
import { formatDate, formatTime } from "@/lib/datetime";
import { Alert } from "@/components/ui/feedback";
import { AssessmentInviteLink } from "@/components/assessment-invite-link";
import { useConfirm } from "@/components/ui/dialog";
import { scorePillClass, scoreText } from "@/components/ui/tones";
import { SCREENING_STEPS, ScreeningStepper, comparisonSteps, timeline, type ScreeningStep } from "@/components/screening-stepper";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";

type Intake = { application_id: number; name: string; email?: string | null; level?: string | null; level_source?: "experience" | "staff" | null; experience_years?: number | null; field_years?: number | null; document: { original_filename: string; created_at: string } | null; screening_score: string | null; screened_at?: string | null; version?: number | null; scorecard?: number | null; decided?: boolean; progress: { id: number; status: string; stage: string | null; failure_code?: string | null; started_at?: string | null; steps?: ScreeningStep[] } | null; comparison?: { job_id: number; level: string; status: string; started_at: string | null; steps: ScreeningStep[] } | null };

const LIMIT = 20;
const ACCEPT = [".pdf", ".docx"];
const RESUME_COLUMNS = "@2xl:grid-cols-[1rem_minmax(0,1fr)_8.75rem_6.25rem_6rem_6rem_13rem] @2xl:gap-x-3";
const TONES = {
  idle: "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-white/75",
  queued: "bg-slate-100 text-slate-600 dark:bg-white/10 dark:text-white/75",
  active: "bg-brand-100 text-brand-700 dark:bg-brand-500/[0.18] dark:text-brand-700",
  done: "bg-emerald-50 text-emerald-700 dark:bg-emerald-400/15 dark:text-emerald-300 dark:ring-1 dark:ring-inset dark:ring-emerald-400/25",
  attention: "bg-amber-50 text-amber-800 dark:bg-amber-400/15 dark:text-amber-300 dark:ring-1 dark:ring-inset dark:ring-amber-400/25",
};
const DOTS = { idle: "bg-slate-400", queued: "bg-slate-400", active: "bg-brand-500", done: "bg-emerald-500", attention: "bg-amber-500" };

/** The row's next step: one purple pill, so it stands out in a long list. */
const PRIMARY = "inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-full bg-gradient-to-b from-[#8b5cf6] to-[#6d28d9] pl-2.5 pr-3.5 text-xs font-semibold text-white shadow-[inset_0_1px_0_rgb(255_255_255/0.25),0_6px_16px_-8px_rgb(109_40_217/0.7)] transition hover:-translate-y-px hover:to-[#7c3aed] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-2 active:translate-y-0 disabled:pointer-events-none disabled:opacity-50 dark:shadow-[inset_0_1px_0_rgb(255_255_255/0.2),0_6px_16px_-8px_rgb(139_92_246/0.6)] dark:focus-visible:ring-offset-[#26222a]";
const ROUND = "peer grid size-8 place-items-center rounded-full bg-white text-slate-500 ring-1 ring-inset ring-slate-200 transition hover:-translate-y-px hover:text-brand-700 hover:ring-brand-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 active:translate-y-0 disabled:pointer-events-none disabled:opacity-50 dark:bg-white/[0.05] dark:text-white/65 dark:ring-white/10 dark:hover:text-[#ddd3ff] dark:hover:ring-brand-400/30 [&_svg]:size-3.5";

/** Round icon action with its name in a tooltip on hover and keyboard focus. */
function IconAction({ label, onClick, href, danger, disabled, children }: { label: string; onClick?: () => void; href?: string; danger?: boolean; disabled?: boolean; children: React.ReactNode }) {
  const className = cn(ROUND, danger && "text-slate-400 hover:bg-red-50 hover:text-red-600 hover:ring-red-200 dark:text-white/50 dark:hover:bg-red-500/15 dark:hover:text-red-300 dark:hover:ring-red-400/30");
  return <span className="relative inline-flex">
    {href ? <Link href={href} aria-label={label} className={className}>{children}</Link>
      : <button type="button" aria-label={label} disabled={disabled} onClick={onClick} className={className}>{children}</button>}
    <span role="presentation" className="pointer-events-none absolute bottom-full left-1/2 z-10 mb-2 -translate-x-1/2 translate-y-1 whitespace-nowrap rounded-lg bg-[#141417] px-2.5 py-1.5 text-[11.5px] font-medium text-white opacity-0 shadow-[0_10px_24px_-10px_rgb(0_0_0/0.55)] ring-1 ring-white/10 transition duration-150 peer-hover:translate-y-0 peer-hover:opacity-100 peer-focus-visible:translate-y-0 peer-focus-visible:opacity-100">{label}</span>
  </span>;
}

/** True once the row's name came from the resume, so the file name is worth showing beneath it. */
const fileOnly = (row: Intake) => !!row.document && row.name !== row.document.original_filename.replace(/\.[^.]+$/, "");
const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;
const size = (bytes: number) => bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1024 / 1024).toFixed(1)} MB`;

/** Plain-language state for one uploaded resume. */
function describe(progress: Intake["progress"]): { tone: keyof typeof TONES; label: string; detail: string } {
  if (!progress) return { tone: "idle", label: "Ready to screen", detail: "Uploaded, not screened yet" };
  if (progress.status === "failed" || progress.status === "blocked")
    return { tone: "attention", label: "Needs attention", detail: progress.failure_code === "stalled" ? "Screening paused before the next step. Retry to continue"
      : progress.failure_code ? `Screening stopped: ${progress.failure_code.replaceAll("_", " ")}` : "Screening stopped" };
  if (progress.status === "ready" || progress.status === "finished") return { tone: "done", label: "Screened", detail: "Results are ready in Applications" };
  const steps = timeline(progress.started_at, progress.steps ?? []);
  const active = steps.findIndex(step => step.state === "active");
  if (active >= 0) return { tone: "active", label: "Screening", detail: SCREENING_STEPS[active].detail };
  const waiting = steps.findIndex(step => step.state === "queued");
  return { tone: "queued", label: "Queued", detail: waiting > 0 ? `Waiting for worker · ${SCREENING_STEPS[waiting].label}` : "Waiting for worker" };
}

/** Date over time in Malaysia time; on narrow rows the label shows inline. */
function TimeCell({ label, value }: { label: string; value?: string | null }) {
  return <span className={cn("col-span-2 col-start-2 text-xs tabular-nums text-slate-500 @2xl:col-span-1 @2xl:col-start-auto", !value && "hidden @2xl:block")}>
    <span className="mr-2 font-medium @2xl:sr-only">{label}</span>
    {value ? <time dateTime={value.replace(" ", "T")} title="Malaysia time">
      <span className="whitespace-nowrap @2xl:block">{formatDate(value)}</span>{" "}
      <span className="whitespace-nowrap">{formatTime(value)}</span>
    </time> : "—"}
  </span>;
}

/** One entry per picked file; the same file picked twice is listed once. */
const fileKey = (file: File) => `${file.name}:${file.size}`;

/** Round tick for the upload list; "mixed" when only some resumes are ticked. */
function Tick({ checked, disabled, label, onToggle }: { checked: boolean | "mixed"; disabled: boolean; label: string; onToggle: () => void }) {
  return <button type="button" role="checkbox" aria-checked={checked} aria-label={label} disabled={disabled} onClick={onToggle}
    className={cn("grid size-5 shrink-0 place-items-center rounded-full ring-1 ring-inset transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 disabled:opacity-50",
      checked ? "bg-brand-600 text-white ring-brand-600" : "bg-white text-transparent ring-slate-300 hover:ring-brand-400 dark:bg-white/5 dark:ring-white/20")}>
    {checked === "mixed" ? <Minus aria-hidden className="size-3" strokeWidth={3} /> : <Check aria-hidden className="size-3" strokeWidth={3} />}
  </button>;
}

export function ExternalScreening({ vacancyId, approved, initiallyClosed = false, title = "External screening", intro }: {
  vacancyId: number; approved: boolean; initiallyClosed?: boolean;
  /** The CV Upload page names the vacancy here and adds its own line under it. */ title?: ReactNode; intro?: ReactNode;
}) {
  const base = `/staff/vacancies/${vacancyId}/external-screening`;
  const router = useRouter();
  /** A click anywhere on a screened row opens its results, like View results. Controls in the row keep their own
   * action, a text selection is left alone, and clicks from dialogs opened by the row (rendered elsewhere) are ignored.
   * Keyboard users have the View results link. Ctrl/Cmd-click opens a new tab. */
  function openRow(event: React.MouseEvent<HTMLElement>, href: string | null) {
    const target = event.target as HTMLElement;
    if (!href || !event.currentTarget.contains(target) || target.closest("a, button, input, label, select, textarea, [role='dialog']")) return;
    if (window.getSelection()?.toString()) return;
    if (event.metaKey || event.ctrlKey) window.open(href, "_blank", "noopener");
    else router.push(href);
  }
  const [rows, setRows] = useState<Intake[]>([]), [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<number[]>([]), [files, setFiles] = useState<File[]>([]);
  // Files staff unticked in the ready-to-upload list; new files arrive ticked, so "all" is the default.
  const [unticked, setUnticked] = useState<Set<string>>(new Set());
  const chosen = files.filter(file => !unticked.has(fileKey(file)));
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [drag, setDrag] = useState(false);
  // Files identical to a resume already uploaded for this vacancy: not added again; their rows are highlighted.
  const [duplicates, setDuplicates] = useState<{ file: string; applicationId: number }[]>([]);
  // Different resumes saved under a numbered name because the list already had a file called that.
  const [renamed, setRenamed] = useState<{ from: string; to: string }[]>([]);
  const [clockOffset, setClockOffset] = useState(0);
  const [levelFilter, setLevelFilter] = useState("all");
  // The approved scorecard version new resumes are screened against, and a newer draft that pauses new screening.
  // Scorecards are numbered by approval (1, 2, 3…); versions count drafts too, so they are shown alongside.
  const [versions, setVersions] = useState<{ screening: number | null; draft: number | null; scorecard: number | null; next: number | null }>({ screening: null, draft: null, scorecard: null, next: null });
  const paused = versions.draft != null;
  const [intakeClosed, setIntakeClosed] = useState(initiallyClosed);
  const uploadsBlocked = paused || intakeClosed;
  const input = useRef<HTMLInputElement>(null), depth = useRef(0);
  const [confirm, confirmation] = useConfirm();
  const load = useCallback(async () => {
    if (!approved) return;
    try {
      const data = await adminRequest<{ items: Intake[]; intake_closed: boolean; server_time?: string; screening_version?: number | null; draft_version?: number | null; screening_scorecard?: number | null; next_scorecard?: number | null }>(`${base}?limit=${LIMIT}&offset=${offset}`);
      setIntakeClosed(data.intake_closed);
      setVersions({ screening: data.screening_version ?? null, draft: data.draft_version ?? null, scorecard: data.screening_scorecard ?? null, next: data.next_scorecard ?? null });
      const server = data.server_time ? Date.parse(data.server_time) : NaN;
      if (Number.isFinite(server)) setClockOffset(server - Date.now());
      setRows(data.items);
    }
    catch (e) { setError((e as Error).message); }
  }, [approved, base, offset]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0), poll = setInterval(() => void load(), 5000); return () => { clearTimeout(timer); clearInterval(poll); }; }, [load]);

  function take(list: FileList | null) {
    if (uploadsBlocked) return;
    const picked = Array.from(list ?? []);
    const valid = picked.filter(file => ACCEPT.some(ext => file.name.toLowerCase().endsWith(ext)));
    const known = new Set(files.map(fileKey));
    const next = [...files, ...valid.filter(file => !known.has(fileKey(file)))];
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
    if (uploadsBlocked) return;
    setBusy(true); setError(""); setDuplicates([]); setRenamed([]);
    const pending: File[] = [], failures: string[] = [], matched: { file: string; applicationId: number }[] = [], numbered: { from: string; to: string }[] = [];
    try {
      const csrf = await fetch(`${API_URL}/auth/csrf`, { credentials: "include", cache: "no-store" });
      if (!csrf.ok) throw new Error("Unable to verify your session.");
      const token = (await csrf.json()).csrf_token;
      for (const file of chosen) {
        const form = new FormData(); form.append("file", file);
        try {
          const response = await fetch(`${API_URL}${base}/uploads`, { method: "POST", credentials: "include", headers: { "X-CSRF-Token": token, "Idempotency-Key": crypto.randomUUID() }, body: form });
          if (!response.ok) { const result = await response.json().catch(() => ({})); throw new Error(typeof result.detail === "string" ? result.detail : "Upload failed"); }
          // The same file (by content, whatever its name) is already here: the server returns that resume.
          const result = await response.json().catch(() => ({}));
          if (result.replayed && typeof result.application_id === "number") matched.push({ file: file.name, applicationId: result.application_id });
          else if (typeof result.document?.original_filename === "string" && result.document.original_filename !== file.name) numbered.push({ from: file.name, to: result.document.original_filename });
        } catch (e) { pending.push(file); failures.push(`${file.name}: ${(e as Error).message}`); }
      }
      // Unticked files stay in the list, still unticked, beside any that failed.
      setFiles(files.filter(file => unticked.has(fileKey(file)) || pending.includes(file))); setError(failures.join(" · ")); setDuplicates(matched); setRenamed(numbered); await load();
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
    const message = row.progress
      ? `${name} has been screened. Removing it also hides its score and recommendation from Applications. The records are kept for the audit trail, and you can upload the resume again later.`
      : `${name} has not been screened. It will be removed from this vacancy; you can upload it again later.`;
    if (!await confirm({ title: "Remove this resume?", tone: "danger", confirmLabel: "Remove resume", message })) return;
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
  // Multi-level vacancies: filter by the level each resume is scored against.
  const levelOptions = LEVELS.filter(level => rows.some(row => row.level === level));
  const shown = rows.filter(row => levelFilter === "all" || row.level === levelFilter);
  const selectable = shown.filter(row => (!row.progress && !paused) || retryable.has(row.application_id)).map(row => row.application_id);
  const retrying = selected.length > 0 && selected.every(id => retryable.has(id));
  const allSelected = selectable.length > 0 && selectable.every(id => selected.includes(id));
  const paged = offset > 0 || rows.length === LIMIT;

  return <section className={cn(cardClass, "p-5 sm:p-8")}>
    <h2 className="text-2xl font-semibold tracking-tight">{title}</h2>
    {intro}
    <p className="mt-2 max-w-2xl text-sm leading-6 text-slate-500">Upload resumes received through LinkedIn, JobStreet or any other source, then screen them against this vacancy&apos;s scorecard. Results appear in Applications. Candidates can complete optional DISC and IQ assessments through their assessment link.</p>

    {!approved ? <div className="mt-6 rounded-2xl bg-slate-50 px-5 py-4 text-sm leading-6 text-slate-600 ring-1 ring-inset ring-slate-200 dark:bg-white/5 dark:text-white/75 dark:ring-white/10">Approve this vacancy and its scorecard first. Uploading opens once the configuration is approved.</div> : <>
      {intakeClosed && <Alert tone="info" className="mt-6"><strong>Intake closed.</strong> You can still screen and review resumes already uploaded.</Alert>}
      {paused ? <div role="status" className="mt-6 flex gap-3.5 rounded-2xl border border-amber-200 bg-amber-50/70 px-5 py-4 text-sm leading-6 text-slate-700 dark:border-amber-400/25 dark:bg-amber-400/10 dark:text-white/80">
        <PauseCircle aria-hidden className="mt-0.5 size-5 shrink-0 text-amber-600 dark:text-amber-300" />
        <div><p className="font-semibold text-slate-900 dark:text-white">Uploads are paused while version {versions.draft} is a draft</p>
          <p className="mt-0.5">New resumes would still be scored with {versions.scorecard != null ? `Scorecard ${versions.scorecard} (version ${versions.screening})` : `the version ${versions.screening} scorecard`}. Approve version {versions.draft}{versions.next != null && ` (it becomes Scorecard ${versions.next})`} or discard it to upload and screen again. Resumes below keep their results.</p></div>
      </div> : !intakeClosed && <div {...dropzone} className={cn("mt-6 flex flex-col items-center rounded-2xl border-2 border-dashed px-6 py-9 text-center transition-colors",
        drag ? "border-brand-500 bg-brand-100/60 dark:bg-brand-500/15" : "border-brand-200 bg-brand-50/40 hover:border-brand-300 dark:border-brand-500/30 dark:bg-brand-500/5")}>
        <span aria-hidden className="grid size-12 place-items-center rounded-2xl bg-white text-brand-600 shadow-[0_6px_16px_-8px_var(--color-accent-glow)] ring-1 ring-brand-200 dark:bg-white/10 dark:text-brand-300 dark:ring-brand-500/30"><UploadCloud className="size-5" /></span>
        <p className="mt-4 text-sm font-medium text-slate-800 dark:text-white/90">Drop resumes here, or <button type="button" disabled={busy} onClick={() => input.current?.click()} className="font-semibold text-brand-700 underline-offset-4 hover:underline focus-visible:underline disabled:opacity-50 dark:text-brand-300">browse files</button></p>
        <p className="mt-1 text-xs text-slate-500">PDF or DOCX · up to {LIMIT} per batch</p>
        <input ref={input} type="file" accept={ACCEPT.join(",")} multiple hidden aria-label="Choose resumes to upload" onChange={event => { take(event.target.files); event.target.value = ""; }} />
      </div>}

      {!uploadsBlocked && files.length > 0 && <div className="mt-4 overflow-hidden rounded-[1.5rem] border border-slate-200/80 bg-white/80 shadow-[0_18px_40px_-30px_rgba(91,33,182,0.45)] dark:border-white/10 dark:bg-white/5">
        <div className="flex items-center gap-3 px-5 py-3.5">
          <Tick checked={chosen.length === files.length ? true : chosen.length ? "mixed" : false} disabled={busy} label="Select all resumes ready to upload"
            onToggle={() => setUnticked(chosen.length === files.length ? new Set(files.map(fileKey)) : new Set())} />
          <div className="min-w-0 flex-1">
            <p className="text-sm font-semibold">{chosen.length === files.length ? `${plural(files.length, "resume")} ready to upload` : `${chosen.length} of ${plural(files.length, "resume")} selected`}</p>
            <p className="text-xs text-slate-500">{chosen.length ? `${size(chosen.reduce((sum, file) => sum + file.size, 0))} to upload` : "Tick the resumes to upload"}</p>
          </div>
          <button type="button" disabled={busy} onClick={() => { setFiles([]); setUnticked(new Set()); setError(""); }} className="rounded-full px-3 py-1.5 text-xs font-medium text-slate-500 transition hover:bg-slate-100 hover:text-slate-800 disabled:opacity-50">Clear all</button>
        </div>
        <ul className="max-h-80 space-y-1.5 overflow-y-auto px-3 pb-3">{files.map(file => { const key = fileKey(file), on = !unticked.has(key), type = file.name.split(".").pop()?.toUpperCase() ?? "";
          return <li key={key} className={cn("group flex items-center gap-3 rounded-2xl px-3 py-2.5 ring-1 ring-inset transition", on ? "bg-brand-50/50 ring-brand-200/70 dark:bg-white/5 dark:ring-white/10" : "opacity-60 ring-transparent hover:bg-slate-50 dark:hover:bg-white/[0.03]")}>
            <Tick checked={on} disabled={busy} label={`Upload ${file.name}`}
              onToggle={() => setUnticked(current => { const next = new Set(current); if (on) next.add(key); else next.delete(key); return next; })} />
            <span aria-hidden className={cn("grid h-9 w-8 shrink-0 place-items-center rounded-lg text-[9px] font-bold tracking-wide ring-1 ring-inset",
              type === "PDF" ? "bg-brand-50 text-brand-700 ring-brand-200" : "bg-sky-50 text-sky-700 ring-sky-200 dark:bg-sky-400/10 dark:text-sky-300 dark:ring-sky-400/20")}>{type}</span>
            <div className="min-w-0 flex-1"><p className="truncate text-sm font-medium" title={file.name}>{file.name.replace(/\.[^.]+$/, "")}</p>
              <p className="text-xs text-slate-400">{type} file, {size(file.size)}</p></div>
            <button type="button" disabled={busy} aria-label={`Remove ${file.name}`} onClick={() => { setFiles(list => list.filter(item => item !== file)); setUnticked(current => { const next = new Set(current); next.delete(key); return next; }); }}
              className="grid size-7 shrink-0 place-items-center rounded-full text-slate-400 opacity-0 transition hover:bg-white hover:text-slate-700 focus-visible:opacity-100 group-hover:opacity-100 disabled:opacity-0 dark:hover:bg-white/10 [@media(hover:none)]:opacity-100"><X aria-hidden className="size-3.5" /></button>
          </li>; })}</ul>
        <div className="flex justify-end border-t border-slate-200/70 px-5 py-3.5 dark:border-white/10">
          <button type="button" disabled={busy || !chosen.length} onClick={() => void upload()} className={buttonClass()}>{busy ? "Uploading…" : <><UploadCloud aria-hidden />{chosen.length ? `Upload ${plural(chosen.length, "resume")}` : "Select resumes to upload"}</>}</button>
        </div>
      </div>}

      {error && <Alert className="mt-4">{error}</Alert>}
      {(duplicates.length > 0 || renamed.length > 0) && <Alert tone="info" className="mt-4" action={<button type="button" onClick={() => { setDuplicates([]); setRenamed([]); }} className="shrink-0 underline">Dismiss</button>}>
        {renamed.map(r => <span key={r.to} className="block">A resume named <span className="font-medium">{r.from}</span> is already in the list, so this one was saved as <span className="font-medium">{r.to}</span>.</span>)}
        {duplicates.map((d, i) => { const owner = rows.find(row => row.application_id === d.applicationId)?.name;
          return <span key={`${d.file}-${i}`} className="block"><span className="font-medium">{d.file}</span> is the same file as {owner ? <>the resume of <span className="font-medium">{owner}</span></> : "a resume"} already in the list, so it wasn&apos;t added again.</span>; })}
        {duplicates.length > 0 && <span className="block text-xs opacity-80">{duplicates.length === 1 ? "Its row is" : "Their rows are"} highlighted below.</span>}
      </Alert>}

      <div className="mt-8 flex flex-wrap items-center justify-between gap-3">
        <div><h3 className="font-semibold tracking-tight">Uploaded resumes{rows.length > 0 && <span className="ml-2 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium tabular-nums text-slate-600 dark:bg-white/10 dark:text-white/80">{rows.length}</span>}</h3>
          {versions.screening != null && !paused && <p className="mt-0.5 text-xs text-slate-500">New resumes are scored with {versions.scorecard != null ? `Scorecard ${versions.scorecard} (version ${versions.screening})` : `the approved version ${versions.screening} scorecard`}.</p>}</div>
        <div className="flex items-center gap-2">
          <button type="button" disabled={busy} onClick={() => void load()} aria-label="Refresh screening progress" className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden /></button>
          <button type="button" disabled={busy || !selected.length} onClick={() => void start()} className={cn(buttonClass({ variant: selected.length ? "primary" : "secondary", size: "sm" }), "dark:disabled:opacity-75")}>{selected.length ? `${retrying ? "Retry" : "Screen"} ${plural(selected.length, "resume")}` : "Select resumes to screen"}</button>
        </div>
      </div>

      {levelOptions.length > 0 && <div role="group" aria-label="Filter by level" className="mt-3 flex flex-wrap gap-1.5">{["all", ...levelOptions].map(value => { const on = levelFilter === value;
        return <button key={value} type="button" aria-pressed={on} onClick={() => setLevelFilter(value)} className={cn("inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-xs font-medium ring-1 transition", on ? "bg-[#1c171d] text-white ring-[#1c171d] dark:bg-white dark:text-[#1c171d] dark:ring-white" : "bg-white/70 text-slate-600 ring-slate-200 hover:ring-brand-300 dark:bg-white/5 dark:text-white/70 dark:ring-white/10")}>
          {value === "all" ? "All levels" : levelLabel(value)}<span className="tabular-nums opacity-60">{value === "all" ? rows.length : rows.filter(row => row.level === value).length}</span></button>; })}</div>}
      <div className="@container mt-3 overflow-hidden rounded-2xl border border-slate-200/80 bg-white/60 dark:border-white/10 dark:bg-white/5">
        {rows.length > 0 ? <>
          <div className={cn("flex items-center gap-4 border-b border-slate-200/70 bg-slate-50/70 px-4 py-2 text-xs font-medium text-slate-500 dark:border-white/10 dark:bg-white/5 @2xl:grid", RESUME_COLUMNS)}>
            <input type="checkbox" aria-label="Select all resumes ready to screen or retry" checked={allSelected} disabled={busy || !selectable.length} onChange={event => setSelected(event.target.checked ? selectable : [])} className="size-4 accent-brand-600" />
            <span>Resume</span><span className="hidden @2xl:block">Status</span><span className="hidden @2xl:block">Screening score</span><span className="hidden @2xl:block" title="Malaysia time">Uploaded at</span><span className="hidden @2xl:block" title="Malaysia time">Screened at</span>
          </div>
          <ul className="divide-y divide-slate-100 dark:divide-white/5">{shown.map(row => {
            const screening = describe(row.progress);
            // A side-by-side score against another level runs on a screened resume; its result stays as it is.
            const screeningPending = screening.tone === "active" || screening.tone === "queued";
            const comparing = screeningPending ? null : row.comparison;
            const state = comparing?.status === "queued" ? { tone: "queued" as const, label: "Queued",
              detail: `Waiting for worker · ${levelLabel(comparing.level)} comparison` }
              : comparing ? { tone: "active" as const, label: `Scoring as ${levelLabel(comparing.level)}`,
                detail: `Comparing with the ${levelLabel(comparing.level)} scorecard${row.level ? `. The ${levelLabel(row.level)} result stays` : ""}` } : screening;
            // Unscreened resumes can always go; screened ones only once screening has stopped and before any decision.
            const removable = !row.progress || (state.tone !== "active" && state.tone !== "queued" && !row.decided);
            const removeButton = removable && <IconAction danger label="Remove resume" disabled={busy} onClick={() => void remove(row)}><Trash2 aria-hidden /></IconAction>;
            const score = screening.tone === "done" ? row.screening_score : null;
            const uploadedAt = row.document?.created_at;
            const resultsHref = row.progress ? `/staff/resumes?vacancy_id=${vacancyId}&application_id=${row.application_id}` : null;
            return <li key={row.application_id} onClick={event => openRow(event, resultsHref)}
              className={cn("grid grid-cols-[1rem_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-2 px-4 py-3.5 transition-colors hover:bg-brand-50/40 dark:hover:bg-white/5", resultsHref && "cursor-pointer", RESUME_COLUMNS,
                duplicates.some(d => d.applicationId === row.application_id) && "bg-brand-50/70 ring-2 ring-inset ring-brand-300 dark:bg-[#211c3a] dark:ring-[#5b4a9e]")}>
              <input type="checkbox" aria-label={`Select ${row.document?.original_filename ?? row.name}`} checked={selected.includes(row.application_id)} disabled={busy || !selectable.includes(row.application_id)}
                onChange={event => setSelected(values => event.target.checked ? [...values, row.application_id] : values.filter(id => id !== row.application_id))} className="size-4 accent-brand-600 disabled:opacity-30" />
              <div className="col-span-2 min-w-0 @2xl:col-span-1">
                <p className="flex min-w-0 items-center gap-2"><span className="truncate text-sm font-medium" title={row.name}>{row.name}</span>
                  {row.version != null && <span title={`Scored with the version ${row.version} scorecard`} className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium tabular-nums text-slate-600 ring-1 ring-inset ring-slate-200/80 dark:bg-white/[0.06] dark:text-white/70 dark:ring-white/10">Scorecard {row.scorecard ?? `v${row.version}`}</span>}</p>
                {row.email && <p className="mt-0.5 truncate text-xs text-slate-600 dark:text-white/70"><EmailLink email={row.email} /></p>}
                {fileOnly(row) && <p className="mt-0.5 flex min-w-0 items-center gap-1 text-xs text-slate-400 dark:text-white/45" title={row.document!.original_filename}><FileText aria-hidden className="size-3 shrink-0" /><span className="truncate">{row.document!.original_filename}</span></p>}
                <p className={cn("mt-0.5 text-xs", state.tone === "attention" ? "text-amber-700 dark:text-amber-300" : "text-slate-500")}>{state.detail}</p>
                {row.level && <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-slate-500 dark:text-white/55"><span className="inline-flex items-center gap-1 rounded-full bg-brand-50 px-2 py-0.5 font-medium text-brand-800 ring-1 ring-inset ring-brand-100 dark:bg-brand-500/15 dark:text-[#ddd3ff] dark:ring-brand-400/20"><Layers aria-hidden className="size-3" />{levelLabel(row.level)}</span>{row.level_source === "staff" ? "Set by staff" : row.field_years != null && row.experience_years != null ? `By specialist experience: ${row.experience_years} of ${experienceText(row.field_years)} in field` : `By experience: ${experienceText(row.experience_years ?? null)}`}</p>}
              </div>
              <span className="col-start-2 @2xl:col-start-auto"><span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium", TONES[state.tone], state.tone === "active" && "strong-blink")}><span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", DOTS[state.tone])} />{state.label}</span></span>
              <span className={cn("col-span-2 col-start-2 flex items-center whitespace-nowrap text-sm tabular-nums @2xl:col-span-1 @2xl:col-start-auto @2xl:flex-col @2xl:items-start @2xl:gap-1", score == null && "hidden text-slate-500 @2xl:flex")}>
                {score == null ? "—" : <><span className="mr-2 text-xs font-medium text-slate-500 @2xl:sr-only">Screening score</span>
                  <span title="Out of 100" aria-label={`${scoreText(Number(score))} out of 100${row.level ? ` on the ${levelLabel(row.level)} scorecard` : ""}`} className={scorePillClass(Number(score))}>{scoreText(Number(score))}</span>
                  {row.level && <span aria-hidden className="ml-2 text-[11px] leading-4 text-slate-500 @2xl:ml-0 dark:text-white/55">{levelLabel(row.level)} scorecard</span>}</>}
              </span>
              <TimeCell label="Uploaded at" value={uploadedAt} />
              <TimeCell label="Screened at" value={row.screened_at} />
              {/* The next step as one purple pill, then round icon actions with tooltips. */}
              <div className="col-span-2 col-start-2 flex items-center justify-end gap-2 @2xl:col-span-1 @2xl:col-start-auto">
                {!row.progress && <button type="button" disabled={busy || paused} title={paused ? `Paused while version ${versions.draft} is a draft` : undefined} onClick={() => void screen(row.application_id)}
                  aria-label={`Screen ${row.document?.original_filename ?? row.name}`} className={PRIMARY}><ScanSearch aria-hidden className="size-3.5" />Screen</button>}
                {state.tone === "attention" && row.progress && <button type="button" disabled={busy} onClick={() => void retry(row.progress!.id)} className={PRIMARY}><RotateCcw aria-hidden className="size-3.5" />Retry</button>}
                {row.progress && state.tone !== "attention" && <Link href={`/staff/resumes?vacancy_id=${vacancyId}&application_id=${row.application_id}`} className="group inline-flex h-8 items-center gap-1 whitespace-nowrap rounded-full bg-white/80 pl-3 pr-2.5 text-xs font-semibold text-slate-700 shadow-[0_1px_2px_rgb(28_23_29/0.06)] ring-1 ring-inset ring-slate-200 transition hover:-translate-y-px hover:text-slate-900 hover:ring-slate-300 hover:shadow-[0_6px_14px_-8px_rgb(28_23_29/0.25)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 active:translate-y-0 dark:bg-white/[0.06] dark:text-white/85 dark:ring-white/15 dark:hover:bg-white/[0.1] dark:hover:text-white">View results<ArrowRight data-button-icon aria-hidden className="size-3.5 transition-transform group-hover:translate-x-0.5" /></Link>}
                {state.tone === "attention" && row.progress && <IconAction label="View results" href={`/staff/resumes?vacancy_id=${vacancyId}&application_id=${row.application_id}`}><ArrowRight aria-hidden /></IconAction>}
                <AssessmentInviteLink applicationId={row.application_id} trigger={open => <IconAction label="Assessment link" onClick={open}><Link2 aria-hidden /></IconAction>} />
                {removeButton}
              </div>
              {screeningPending && row.progress?.steps && <div className="col-[2/-1] pb-1 pt-2">
                <ScreeningStepper startedAt={row.progress.started_at} steps={row.progress.steps} offset={clockOffset} />
              </div>}
              {comparing && <div className="col-[2/-1] pb-1 pt-2">
                <ScreeningStepper startedAt={comparing.started_at} steps={comparing.steps} offset={clockOffset} plan={comparisonSteps(levelLabel(comparing.level))} label={`${levelLabel(comparing.level)} comparison progress`} />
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
