"use client";
import { useEffect, useRef, useState } from "react";
import { ArrowRight, ChevronDown, ChevronsDownUp, ChevronsUpDown, FileSearch, FileText, RefreshCw } from "lucide-react";
import { MatchingPanel } from "@/components/matching-panel";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { FileCard } from "@/components/ui/file-card";
import { Citation } from "@/components/ui/evidence";
import { buttonClass, cn } from "@/components/ui/styles";
import { API_URL } from "@/lib/api";
import { formatDateTime } from "@/lib/datetime";
import { evidenceRequest as request, type ResumeDocument, type ExtractionJob, type EvidenceResponse, type EvidenceRun, type EvidenceFact } from "@/lib/resume-evidence";

const tones = { queued: "brand", running: "brand", succeeded: "success", failed: "danger" } as const;
const labels = { skills: "Skills", employment: "Employment", projects: "Projects", education: "Education" } as const;

type Extraction = { base: string; jobs: ExtractionJob[]; evidence: EvidenceResponse | null; readFailed: boolean; error: string };

/**
 * Resume files and evidence extraction for one application. The proof (file, evidence, matching) and
 * the tools (extract again, refresh) render in different places of the review, so they share this state.
 */
export function useApplicationResume(applicationId: number, canExtract: boolean) {
  const [files, setFiles] = useState<{ items: ResumeDocument[]; error: string } | null>(null);
  const [filesLoading, setFilesLoading] = useState(true);
  const [filesRefresh, setFilesRefresh] = useState(0);
  useEffect(() => {
    let cancelled = false;
    request<{ items: ResumeDocument[] }>(`/staff/applications/${applicationId}/resumes`).then(data => {
      if (!cancelled) { setFiles({ items: data.items, error: "" }); setFilesLoading(false); }
    }).catch(error => { if (!cancelled) { setFiles(previous => ({ items: previous?.items ?? [], error: (error as Error).message })); setFilesLoading(false); } });
    return () => { cancelled = true; };
  }, [applicationId, filesRefresh]);

  const document = files?.items[0];
  const base = document ? `/staff/applications/${applicationId}/resumes/${document.id}` : "";
  // Extraction state belongs to one resume file; a newer file starts empty until its own history loads.
  const [state, setState] = useState<Extraction | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<{ base: string; error: string; notice: string } | null>(null);
  const keys = useRef<Record<string, string>>({});
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    if (!base) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      try {
        // Read results after status so an atomic completion cannot leave the UI
        // showing "succeeded" with an older, empty evidence response.
        const history = await request<{ items: ExtractionJob[] }>(`${base}/extraction-jobs`);
        const records = await request<EvidenceResponse>(`${base}/evidence`);
        if (cancelled) return;
        setState({ base, jobs: history.items, evidence: records, readFailed: false, error: "" });
        if (history.items.some(item => ["queued", "running"].includes(item.status))) timer = setTimeout(load, 2500);
      } catch (error) {
        if (!cancelled) setState({ base, jobs: [], evidence: null, readFailed: true, error: (error as Error).message });
      }
    }
    void load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [base, refresh]);

  const current = state?.base === base ? state : null;
  const jobs = current?.jobs ?? [];
  const evidence = current?.evidence ?? null;
  const loading = !!base && !current;
  const readFailed = current?.readFailed ?? false;
  const running = jobs.some(item => ["queued", "running"].includes(item.status));
  const job = jobs[0];
  const run = evidence?.items[0];
  const superseded = !!evidence?.superseded;
  const canRequest = !!document && canExtract && !superseded && !busy && !running && !loading && !readFailed;
  const message = action?.base === base ? action : null;

  async function extract() {
    if (!canRequest) return;
    setBusy(true); setAction({ base, error: "", notice: "" });
    keys.current[base] ??= crypto.randomUUID();
    try {
      const result = await request<ExtractionJob>(`${base}/extraction-jobs`, "POST", undefined, { "Idempotency-Key": keys.current[base] });
      if (!mounted.current) return;
      delete keys.current[base];
      setState(previous => previous?.base === base ? { ...previous, jobs: [result, ...previous.jobs.filter(item => item.id !== result.id)] } : previous);
      setAction({ base, error: "", notice: `Extraction request ${result.id} received. Status updates automatically.` });
      setRefresh(value => value + 1);
    } catch (error) { if (mounted.current) setAction({ base, error: (error as Error).message, notice: "" }); }
    finally { if (mounted.current) setBusy(false); }
  }
  async function loadResume(signal: AbortSignal) {
    const response = await fetch(`${API_URL}${base}/download`, { credentials: "include", cache: "no-store", signal });
    if (response.status === 401) { window.location.replace("/sign-in"); throw new Error("Please sign in again."); }
    if (!response.ok) throw new Error("Unable to open this resume. Your access may have changed.");
    return response.blob();
  }
  return {
    applicationId, canExtract, document, files, filesLoading, jobs, job, evidence, run, loading, readFailed, running, superseded,
    busy, canRequest, readError: current?.error ?? "", actionError: message?.error ?? "", notice: message?.notice ?? "",
    extract, loadResume,
    refreshFiles: () => { setFilesLoading(true); setFilesRefresh(value => value + 1); },
    refreshEvidence: () => setRefresh(value => value + 1),
  };
}
export type ApplicationResume = ReturnType<typeof useApplicationResume>;

/** The proof: latest resume file, extraction outcome, saved evidence and the resume matching. */
export function ResumeProof({ resume }: { resume: ApplicationResume }) {
  const { document, files, filesLoading, job, run, loading, running, superseded, readError, canExtract, evidence } = resume;
  if (filesLoading && !files) return <p role="status" className="flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading resume files…</p>;
  return <div className="space-y-5">
    {files?.error && <Alert>{files.error}</Alert>}
    {!document ? <div className="rounded-2xl bg-slate-50 p-8 text-center"><FileText aria-hidden className="mx-auto size-9 text-slate-400" /><p className="mt-3 text-sm text-slate-500">This candidate has not submitted a resume yet.</p></div> : <>
      <FileCard key={document.id} eyebrow={`Latest · Resume · v${document.version}`} filename={document.original_filename} fileType={document.file_type} sizeBytes={document.size_bytes} detail={formatDateTime(document.created_at)} load={resume.loadResume} />
      {superseded && <Alert tone="warning">This is an earlier resume version. Its evidence is available for reference; refresh files to load the latest resume before requesting extraction.</Alert>}
      {!canExtract && <Alert tone="warning">This vacancy is not active and approved. Existing files and evidence remain available for review.</Alert>}
      {readError && <Alert>{readError}</Alert>}
      {loading && <p role="status" className="flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading extraction history…</p>}
      {running && <p role="status" aria-live="polite" className="flex items-center gap-2 rounded-2xl border border-brand-100 bg-brand-50/50 px-4 py-3 text-sm text-slate-700"><Spinner />Evidence extraction is processing. Results appear here when it finishes.</p>}
      {job?.status === "failed" && <Alert>{job.failure_reason ?? "Extraction could not complete. Review the file or try a new request."}{run && " Any evidence below belongs to an earlier successful request."}</Alert>}
      {run ? <>
        {run.superseded_at_completion && <Alert tone="warning">A newer resume was uploaded before this result finished. Treat this as historical evidence.</Alert>}
        <EvidenceCards key={run.id} run={run} />
        <MatchingPanel key={`${document.id}:${run.id}`} applicationId={document.application_id} documentId={document.id} extractionId={run.id} enabled={canExtract && !evidence?.superseded} />
      </> : !loading && !running && <div className="rounded-2xl border border-dashed border-slate-200 p-8 text-center"><FileSearch aria-hidden className="mx-auto size-9 text-brand-300" /><p className="mt-3 text-sm text-slate-500">No saved evidence for this resume yet. Run evidence extraction from Tools below.</p></div>}
    </>}
  </div>;
}

/** Re-run and refresh controls for the resume, kept at the end of the review. */
export function ResumeTools({ resume }: { resume: ApplicationResume }) {
  const { document, jobs, job, run, busy, running, canRequest, actionError, notice, filesLoading } = resume;
  return <div className="space-y-3 rounded-2xl border border-slate-200/70 bg-white/40 p-4 sm:p-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 max-w-md"><p className="flex items-center gap-2 text-sm font-semibold"><FileSearch aria-hidden className="size-4 text-brand-600" />AI evidence extraction</p><p className="mt-1 text-xs leading-5 text-slate-500">Organise professional experience with source quotations. This uses the configured AI model; it does not score or reject candidates.</p></div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" onClick={resume.refreshFiles} disabled={filesLoading} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Refresh files</button>
        {document && <button type="button" onClick={resume.refreshEvidence} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Refresh evidence</button>}
        {document && <button type="button" disabled={!canRequest} aria-busy={busy || running} onClick={() => void resume.extract()} className={buttonClass({ size: "sm" })}>{busy || running ? <Spinner /> : <ArrowRight aria-hidden />}{busy ? "Submitting…" : running ? "Processing…" : job?.status === "failed" ? "Retry extraction" : run ? "Extract again" : "Extract evidence"}</button>}
      </div>
    </div>
    {actionError && <Alert>{actionError}</Alert>}{notice && <Alert tone="info">{notice}</Alert>}
    {job && <div role="status" aria-live="polite" className="flex flex-wrap items-center gap-2 text-xs text-slate-500"><span>Latest request</span><Badge tone={tones[job.status]} dot>{job.status}</Badge><span>Attempt {job.attempts}/{job.max_attempts}</span><span>· {formatDateTime(job.created_at)}</span></div>}
    {jobs.length > 1 && <details className="text-sm"><summary className="cursor-pointer text-xs font-medium text-slate-500 hover:text-brand-600">Processing history ({jobs.length})</summary><ul className="mt-3 space-y-2">{jobs.map(item => <li key={item.id} className="flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-3"><Badge tone={tones[item.status]}>{item.status}</Badge><span className="text-xs text-slate-500">{formatDateTime(item.created_at)}</span>{item.failure_reason && <span className="w-full text-xs text-red-700">{item.failure_reason}</span>}</li>)}</ul></details>}
  </div>;
}

const EVIDENCE_OPEN_KEY = "wehire.evidence-open";

function EvidenceCards({ run }: { run: EvidenceRun }) {
  // The list can run to dozens of cards, so it starts collapsed; the reviewer's last choice is remembered.
  const [shown, setShown] = useState(() => { try { return localStorage.getItem(EVIDENCE_OPEN_KEY) === "1"; } catch { return false; } });
  function reveal(open: boolean) { setShown(open); try { localStorage.setItem(EVIDENCE_OPEN_KEY, open ? "1" : "0"); } catch { /* storage unavailable */ } }
  const [category, setCategory] = useState<keyof typeof labels>("skills");
  // Skills lists are long, so their cards start collapsed; other categories start open.
  const [expanded, setExpanded] = useState(() => new Set(run.evidence.filter(item => item.category !== "skills").map(item => item.id)));
  const facts = run.evidence.filter(item => item.category === category);
  const allOpen = facts.length > 0 && facts.every(fact => expanded.has(fact.id));
  function toggle(id: number) {
    setExpanded(current => { const next = new Set(current); if (next.has(id)) next.delete(id); else next.add(id); return next; });
  }
  function setAll(open: boolean) {
    setExpanded(current => { const next = new Set(current); for (const fact of facts) { if (open) next.add(fact.id); else next.delete(fact.id); } return next; });
  }
  const counts = (Object.keys(labels) as (keyof typeof labels)[]).map(key => [key, run.evidence.filter(item => item.category === key).length] as const);
  return <section aria-label="Latest saved evidence" className="rounded-2xl border border-slate-200/70 bg-white/50 dark:bg-white/[0.02]">
    <h3><button type="button" aria-expanded={shown} aria-controls="evidence-list" onClick={() => reveal(!shown)} className="flex w-full items-center gap-4 rounded-2xl px-5 py-5 text-left sm:px-6 transition hover:bg-white/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 dark:hover:bg-white/[0.03]">
      <span className="min-w-0 flex-1">
        <span className="block text-xl font-semibold tracking-tight text-slate-900">Latest saved evidence</span>
        <span className="mt-1 block text-sm leading-6 text-slate-600">Review the latest completed extraction and its source evidence.</span>
        <span className="mt-2 block truncate text-xs text-slate-500"><span className="font-medium tabular-nums text-slate-700 dark:text-white/80">{run.evidence.length} items</span> · {counts.map(([key, count]) => `${labels[key]} ${count}`).join(" · ")}</span>
      </span>
      <span className="shrink-0 text-xs font-medium text-slate-500">{shown ? "Hide" : "Show"}</span>
      <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-slate-400 transition-transform duration-200", shown && "rotate-180 text-brand-500")} />
    </button></h3>
    {shown && <div id="evidence-list" className="border-t border-slate-200/70 p-4 sm:p-5"><div className="flex flex-wrap items-center gap-2"><div className="flex flex-wrap gap-2" aria-label="Evidence categories">{(Object.keys(labels) as (keyof typeof labels)[]).map(key => <button key={key} type="button" aria-pressed={category === key} onClick={() => setCategory(key)} className={buttonClass({ variant: category === key ? "primary" : "secondary", size: "sm" })}>{labels[key]} <span className="opacity-70">{run.evidence.filter(item => item.category === key).length}</span></button>)}</div>
      {facts.length > 1 && <button type="button" onClick={() => setAll(!allOpen)} className={buttonClass({ variant: "ghost", size: "sm", className: "ml-auto" })}>{allOpen ? <ChevronsDownUp aria-hidden /> : <ChevronsUpDown aria-hidden />}{allOpen ? "Collapse all" : "Expand all"}</button>}</div>
    {!facts.length ? <p className="mt-4 rounded-2xl bg-slate-50 p-5 text-sm text-slate-500">No {labels[category].toLowerCase()} evidence was extracted. Missing information remains unknown.</p> : <div className="mt-4 space-y-2.5">{facts.map(fact => <FactCard key={fact.id} fact={fact} run={run} open={expanded.has(fact.id)} onToggle={() => toggle(fact.id)} />)}</div>}
    <p className="mt-5 text-xs leading-6 text-slate-500">Quotations show where information came from. They do not independently verify a candidate’s claims or guarantee an AI summary is accurate. Screening scores and DISC results are separate.</p>
    {facts.length > 6 && <button type="button" onClick={() => { reveal(false); window.document.getElementById("evidence-list")?.closest("section")?.scrollIntoView({ behavior: "smooth", block: "start" }); }} className="mt-3 text-xs font-medium text-slate-500 underline-offset-2 hover:text-slate-900 hover:underline">Hide evidence</button>}
    </div>}
  </section>;
}

function FactCard({ fact, run, open, onToggle }: { fact: EvidenceFact; run: EvidenceRun; open: boolean; onToggle: () => void }) {
  const title = fact.fields.name ?? fact.fields.title ?? fact.fields.qualification ?? labels[fact.category];
  const bodyId = `fact-${fact.id}`;
  const sources = fact.citations.length;
  return <article className={cn("rounded-2xl border border-slate-200/70 bg-white/40 transition-colors", open ? "bg-white/60" : "hover:bg-white/60")}>
    <h4><button type="button" aria-expanded={open} aria-controls={bodyId} onClick={onToggle} className="flex w-full items-center gap-3 rounded-2xl px-4 py-3 text-left sm:px-5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400">
      <span className="min-w-0 flex-1 truncate font-semibold">{Array.isArray(title) ? title.join(", ") : title}</span>
      {!open && <span className="shrink-0 text-xs text-slate-400">{sources} {sources === 1 ? "source" : "sources"}</span>}
      <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-slate-400 transition-transform duration-200", open && "rotate-180 text-brand-500")} />
    </button></h4>
    {open && <div id={bodyId} className="px-4 pb-4 sm:px-5 sm:pb-5">
    <dl className="space-y-2">{Object.entries(fact.fields).map(([key,value]) => <div key={key} className="grid gap-1 text-sm sm:grid-cols-[7rem_minmax(0,1fr)]"><dt className="capitalize text-slate-500">{key.replaceAll("_", " ")}</dt><dd className="min-w-0 whitespace-pre-wrap break-words leading-6">{Array.isArray(value) ? value.join(", ") || "Not stated" : value ?? "Not stated"}</dd></div>)}</dl>
    <div className="mt-4 space-y-2.5 border-t border-slate-200/70 pt-4">{fact.citations.map((citation,index) => {
      const source = run.sources.find(item => item.id === citation.source_id && item.segment_key === citation.segment_key);
      return <Citation key={index} location={source?.location ?? citation.segment_key} method={source?.method === "vision_ocr" ? "OCR transcription" : "Parsed text"} quote={citation.quote} sourceText={source?.text} />;
    })}</div>
    </div>}
  </article>;
}
