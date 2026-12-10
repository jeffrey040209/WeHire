"use client";
import { AssessmentResults } from "@/components/assessment-results";

import { MatchingPanel } from "@/components/matching-panel";
import { ReviewQueue } from "@/components/review-queue";
import { PipelineStatus } from "@/components/pipeline-status";
import { EligibilityReview } from "@/components/eligibility-review";

import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, BriefcaseBusiness, ChevronDown, ChevronsDownUp, ChevronsUpDown, FileSearch, FileText, LayoutDashboard, RefreshCw, ShieldCheck, UsersRound } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { Reveal } from "@/components/ui/motion";
import { FileCard } from "@/components/ui/file-card";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { API_URL, type Identity } from "@/lib/api";
import { evidenceRequest as request, type ApplicationList, type StaffApplication, type ResumeDocument, type ExtractionJob, type EvidenceResponse, type EvidenceRun, type EvidenceFact } from "@/lib/resume-evidence";
import { formatDateTime } from "@/lib/datetime";
import { Citation } from "@/components/ui/evidence";
import { RecordId } from "@/components/ui/record-id";

const tones = { queued: "brand", running: "brand", succeeded: "success", failed: "danger" } as const;
const labels = { skills: "Skills", employment: "Employment", projects: "Projects", education: "Education" } as const;

export function StaffResumeWorkspace({ user, initialVacancy, initialRecommendation, initialDecision }: { user: Identity; initialVacancy: number | null; initialRecommendation?:string; initialDecision?:string }) {
  const [vacancies, setVacancies] = useState<{ id: number; title: string }[]>([]);
  const [vacancy, setVacancy] = useState<number | null>(null);
  const [listing, setListing] = useState<ApplicationList | null>(null);
  const [selected, setSelected] = useState<StaffApplication | null>(null);
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    request<{ vacancies: { id: number; title: string; status: string }[] }>("/staff/access").then(data => {
      if (cancelled) return;
      // Archived vacancies are read-only history; keep them out of the review picker.
      const active = data.vacancies.filter(item => item.status !== "archived");
      setVacancies(active);
      setVacancy(active.some(item => item.id === initialVacancy) ? initialVacancy : active[0]?.id ?? null);
      setReady(true); setLoading(false);
    }).catch(error => { if (!cancelled) { setError(error.message); setLoading(false); } });
    return () => { cancelled = true; };
  }, [initialVacancy]);

  useEffect(() => {
    if (vacancy === null) return;
    let cancelled = false;
    request<ApplicationList>(`/staff/vacancies/${vacancy}/applications?limit=12&offset=${offset}`).then(data => {
      if (cancelled) return;
      setListing(data); setError(""); setLoading(false);
    }).catch(error => { if (!cancelled) { setError(error.message); setListing(null); setLoading(false); } });
    return () => { cancelled = true; };
  }, [vacancy, offset, refresh]);

  function changeVacancy(value: number) {
    setVacancy(value); setOffset(0); setSelected(null); setListing(null); setLoading(true); setError("");
  }
  function reload() { setLoading(true); setSelected(null); setListing(null); setRefresh(value => value + 1); }
  return <div className="min-h-dvh text-slate-900">
    <AppHeader caption="Resume intelligence" account={<UserMenu user={user} />} nav={[
      { href: "/staff", label: "Workspace", icon: <LayoutDashboard /> },
      { href: "/staff/vacancies", label: "Vacancies", icon: <BriefcaseBusiness /> },
      { href: "/staff/resumes", label: "Resumes", icon: <FileSearch />, current: true },
    ...(user.is_admin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []),
    ]} />
    <main id="main" className="mx-auto max-w-6xl px-4 pb-16 pt-8 sm:px-6">
      <Reveal className="feature-panel relative overflow-hidden rounded-[2rem] p-7 text-white sm:p-10">
        <div aria-hidden className="pointer-events-none absolute -right-16 -top-24 size-80 rounded-full bg-violet-400/20 blur-3xl" />
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-violet-200">Evidence before decisions</p>
        <h1 className="relative mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">Every resume. A clearer picture.</h1>
        <p className="relative mt-3 max-w-xl text-sm leading-7 text-white/70">Read submitted files, extract professional evidence and inspect the sources behind each fact.</p>
        <div className="mt-6 flex flex-wrap gap-2"><Badge className="bg-white/10 text-white ring-white/20">Assigned vacancies only</Badge><Badge className="bg-white/10 text-white ring-white/20">Human review</Badge></div>
      </Reveal>
      <div className={cn(cardClass, "mt-5 flex flex-wrap items-end gap-4 p-5")}>
        <div className="w-full min-w-0 sm:w-auto sm:flex-1"><label className="mb-2 block text-sm font-medium" htmlFor="review-vacancy">Vacancy</label>
          <select id="review-vacancy" value={vacancy ?? ""} disabled={!vacancies.length} onChange={event => changeVacancy(Number(event.target.value))} className={cn(inputClass, "h-12")}>
            {!vacancies.length && <option value="">No active assigned vacancies</option>}{vacancies.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select></div>
        <button type="button" disabled={loading || vacancy === null} onClick={reload} className={buttonClass({ variant: "secondary", size: "lg", className: "w-full sm:w-auto" })}><RefreshCw aria-hidden />Refresh applications</button>
      </div>
      {error && <div className="mt-5"><Alert action={<button onClick={() => window.location.reload()} className="underline">Reload page</button>}>{error}</Alert></div>}
      {ready && !vacancies.length && <div className={cn(cardClass, "mt-5 p-8 text-center")}><ShieldCheck aria-hidden className="mx-auto size-10 text-brand-400" /><h2 className="mt-4 font-semibold">No vacancies assigned</h2><p className="mt-2 text-sm text-slate-500">An administrator must assign a vacancy before you can review its candidates.</p></div>}
      {listing && <ReviewQueue key={`reviews-${listing.vacancy.id}`} vacancyId={listing.vacancy.id} initialCategory={initialRecommendation} initialDecision={initialDecision} />}
      <div className="mt-5 grid items-start gap-5 lg:grid-cols-[19rem_minmax(0,1fr)]">
        <section aria-label="Candidate applications" className={cn(cardClass, "overflow-hidden")}>
          <div className="border-b border-slate-200/70 p-5"><h2 className="flex items-center gap-2 font-semibold"><UsersRound aria-hidden className="size-4 text-brand-500" />Applications</h2><p className="mt-1 text-xs text-slate-500">{listing ? `${listing.total} for this vacancy` : "Choose a vacancy to begin"}</p></div>
          {loading ? <p role="status" className="flex items-center gap-2 p-6 text-sm text-slate-500"><Spinner />Loading applications…</p> : !listing?.items.length ? <p className="p-6 text-sm leading-6 text-slate-500">No applications available.</p> : <ul className="max-h-[28rem] space-y-2 overflow-y-auto p-3">{listing.items.map(item => <li key={item.application_id}><button type="button" aria-pressed={selected?.application_id === item.application_id} onClick={() => setSelected(item)} className={cn("w-full rounded-2xl border p-4 text-left transition hover:border-brand-200", selected?.application_id === item.application_id ? "border-brand-200 bg-brand-50" : "border-transparent bg-white/30")}><span className="block break-all text-sm font-semibold">{item.candidate_email}</span><span className="mt-2 block text-xs text-slate-500">Application {item.application_id} · {formatDateTime(item.created_at)}</span></button></li>)}</ul>}
          {listing && listing.total > 12 && <div className="flex items-center justify-between border-t border-slate-200/70 p-3"><button aria-label="Previous applications" disabled={offset === 0 || loading} onClick={() => { setOffset(value => value - 12); setSelected(null); setLoading(true); }} className={buttonClass({ variant: "ghost", size: "sm" })}><ArrowLeft /></button><span className="text-xs">{offset + 1}–{Math.min(offset + 12, listing.total)} of {listing.total}</span><button aria-label="Next applications" disabled={offset + 12 >= listing.total || loading} onClick={() => { setOffset(value => value + 12); setSelected(null); setLoading(true); }} className={buttonClass({ variant: "ghost", size: "sm" })}><ArrowRight /></button></div>}
        </section>
        {selected && listing ? <div><PipelineStatus key={`run-${selected.application_id}`} vacancyId={listing.vacancy.id} applicationId={selected.application_id} /><ApplicationReview key={selected.application_id} application={selected} vacancyStatus={listing.vacancy.status} /></div> : <section className={cn(cardClass, "p-10 text-center sm:py-20")}><FileSearch aria-hidden className="mx-auto size-12 text-brand-300" /><h2 className="mt-5 text-lg font-semibold">Select an application</h2><p className="mx-auto mt-2 max-w-sm text-sm leading-7 text-slate-500">Choose a candidate to inspect resume versions and source-supported evidence.</p></section>}
      </div>
    </main>
  </div>;
}

function ApplicationReview({ application, vacancyStatus }: { application: StaffApplication; vacancyStatus: string }) {
  const [documents, setDocuments] = useState<ResumeDocument[]>([]);
  const [activeId, setActiveId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let cancelled = false;
    request<{ items: ResumeDocument[] }>(`/staff/applications/${application.application_id}/resumes`).then(data => {
      if (cancelled) return;
      setDocuments(data.items); setActiveId(data.items[0]?.id ?? null); setLoading(false); setError("");
    }).catch(error => { if (!cancelled) { setError(error.message); setLoading(false); } });
    return () => { cancelled = true; };
  }, [application.application_id, refresh]);
  const active = documents.find(item => item.id === activeId);
  return <section aria-label="Application resume review" className={cn(cardClass, "min-w-0 p-5 sm:p-7")}>
    <div className="flex flex-wrap items-start justify-between gap-3"><div className="min-w-0"><p className="text-xs font-semibold uppercase tracking-widest text-brand-600">Resume review</p><h2 className="mt-2 break-all text-lg font-semibold">{application.candidate_email}</h2></div><button onClick={() => { setLoading(true); setRefresh(value => value + 1); }} disabled={loading} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Refresh files</button></div>
    {error && <div className="mt-4"><Alert>{error}</Alert></div>}
    {loading ? <p role="status" className="mt-6 flex items-center gap-2 text-sm"><Spinner />Loading resume files…</p> : !active ? <div className="mt-6 rounded-2xl bg-slate-50 p-8 text-center"><FileText aria-hidden className="mx-auto size-9 text-slate-400" /><p className="mt-3 text-sm text-slate-500">This candidate has not submitted a resume yet.</p></div> : <>
      <label htmlFor="resume-version" className="mb-2 mt-6 block text-sm font-medium">Resume version</label>
      <select id="resume-version" value={activeId ?? ""} onChange={event => setActiveId(Number(event.target.value))} className={cn(inputClass, "h-12")}>
        {documents.map((item,index) => <option key={item.id} value={item.id}>{index === 0 ? "Latest · " : ""}Version {item.version} · {item.original_filename}</option>)}
      </select>
      <DocumentReview key={active.id} document={active} latest={active.id === documents[0]?.id} canExtract={vacancyStatus === "approved"} />
    </>}
    <div className="my-6"><AssessmentResults applicationId={application.application_id}/></div>
    <EligibilityReview key={application.application_id} applicationId={application.application_id} />
  </section>;
}

function DocumentReview({ document, latest, canExtract }: { document: ResumeDocument; latest: boolean; canExtract: boolean }) {
  const base = `/staff/applications/${document.application_id}/resumes/${document.id}`;
  const [jobs, setJobs] = useState<ExtractionJob[]>([]);
  const [evidence, setEvidence] = useState<EvidenceResponse | null>(null);
  const [runId, setRunId] = useState<number | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [readFailed, setReadFailed] = useState(false);
  const pendingKey = useRef<string | null>(null);
  const mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      try {
        // Read results after status so an atomic completion cannot leave the UI
        // showing "succeeded" with an older, empty evidence response.
        const history = await request<{ items: ExtractionJob[] }>(`${base}/extraction-jobs`);
        const records = await request<EvidenceResponse>(`${base}/evidence`);
        if (cancelled) return;
        setJobs(history.items); setEvidence(records); setLoading(false); setReadFailed(false); setError("");
        if (history.items.some(item => ["queued", "running"].includes(item.status))) timer = setTimeout(load, 2500);
      } catch (error) {
        if (!cancelled) { setError((error as Error).message); setJobs([]); setEvidence(null); setReadFailed(true); setLoading(false); }
      }
    }
    void load();
    return () => { cancelled = true; clearTimeout(timer); };
  }, [base, refresh]);
  const running = jobs.some(item => ["queued", "running"].includes(item.status));
  const job = jobs[0];
  const run = evidence?.items.find(item => item.id === runId) ?? evidence?.items[0];
  async function extract() {
    if (busy || running || !latest || !canExtract || loading || readFailed) return;
    setBusy(true); setError(""); setNotice("");
    pendingKey.current ??= crypto.randomUUID();
    try {
      const result = await request<ExtractionJob>(`${base}/extraction-jobs`, "POST", undefined, { "Idempotency-Key": pendingKey.current });
      if (!mounted.current) return;
      pendingKey.current = null;
      setJobs(previous => [result, ...previous.filter(item => item.id !== result.id)]);
      setNotice(`Extraction request ${result.id} received. Status updates automatically.`);
      setRefresh(value => value + 1);
    } catch (error) { if (mounted.current) setError((error as Error).message); }
    finally { if (mounted.current) setBusy(false); }
  }
  async function loadResume(signal: AbortSignal) {
    const response = await fetch(`${API_URL}${base}/download`, { credentials: "include", cache: "no-store", signal });
    if (response.status === 401) { window.location.replace("/sign-in"); throw new Error("Please sign in again."); }
    if (!response.ok) throw new Error("Unable to open this resume. Your access may have changed.");
    return response.blob();
  }
  return <div className="mt-5 space-y-5">
    <FileCard key={document.id} eyebrow={`${latest ? "Latest · " : ""}Resume · v${document.version}`} filename={document.original_filename} fileType={document.file_type} sizeBytes={document.size_bytes} detail={formatDateTime(document.created_at)} load={loadResume} />
    {(!latest || evidence?.superseded) && <Alert tone="warning">This is an earlier resume version. Its evidence is available for reference; select the latest file to request extraction.</Alert>}
    {!canExtract && <Alert tone="warning">This vacancy is not active and approved. Existing files and evidence remain available for review.</Alert>}
    <div className="rounded-2xl border border-brand-100 bg-brand-50/60 p-5"><div className="flex flex-wrap items-start justify-between gap-4"><div className="max-w-sm"><h3 className="flex items-center gap-2 font-semibold"><FileSearch aria-hidden className="size-4 text-brand-600" />AI evidence extraction</h3><p className="mt-2 text-sm leading-6 text-slate-500">Organise professional experience with source quotations. This uses the configured AI model; it does not score or reject candidates.</p></div><button type="button" disabled={busy || running || loading || readFailed || !latest || !canExtract || !!evidence?.superseded} aria-busy={busy || running} onClick={() => void extract()} className={buttonClass()}>{busy || running ? <Spinner /> : <ArrowRight aria-hidden />}{busy ? "Submitting…" : running ? "Processing…" : job?.status === "failed" ? "Retry extraction" : run ? "Extract again" : "Reassess evidence"}</button></div>
      <button type="button" onClick={() => setRefresh(value => value + 1)} className={buttonClass({ variant: "ghost", size: "sm", className: "mt-3 -ml-2" })}><RefreshCw aria-hidden />Refresh evidence</button>
    </div>
    {error && <Alert>{error}</Alert>}{notice && <Alert tone="info">{notice}</Alert>}
    {loading && <p role="status" className="flex items-center gap-2 text-sm"><Spinner />Loading extraction history…</p>}
    {job && <section aria-label="Extraction status" className="rounded-2xl border border-slate-200/70 p-4"><div role="status" aria-live="polite" className="flex flex-wrap items-center gap-3"><Badge tone={tones[job.status]} dot>{job.status}</Badge><span className="text-xs text-slate-500">Request {job.id} · Attempt {job.attempts}/{job.max_attempts}</span></div>
      <p className="mt-3 text-xs text-slate-500">{job.llm_usage.call_count} model call(s) · Reported tokens: {job.llm_usage.reported_totals.total_tokens?.toLocaleString() ?? (job.llm_usage.call_count ? "Not reported" : "Not started")}</p>
      {job.llm_usage.unknown_usage_calls > 0 && <p className="mt-2 text-xs text-amber-700">Usage is unavailable for {job.llm_usage.unknown_usage_calls} call(s).</p>}
      {job.status === "failed" && <div className="mt-3"><Alert>{job.failure_reason ?? "Extraction could not complete. Review the file or try a new request."}</Alert></div>}
      {job.status === "succeeded" && <p className="mt-3 text-sm text-emerald-700">Evidence saved. Review the source quotations before using it.</p>}
      {run && job.status === "failed" && <p className="mt-3 text-xs text-slate-500">The latest request failed. Any evidence below belongs to an earlier successful request.</p>}
      {jobs.length > 1 && <details className="mt-4 text-sm"><summary className="cursor-pointer font-medium">Processing history ({jobs.length})</summary><ul className="mt-3 space-y-2">{jobs.map(item => <li key={item.id} className="flex flex-wrap items-center gap-2 rounded-xl bg-slate-50 p-3"><RecordId value={item.id} /><Badge tone={tones[item.status]}>{item.status}</Badge><span className="text-xs text-slate-500">{formatDateTime(item.created_at)}</span>{item.failure_reason && <span className="w-full text-xs text-red-700">{item.failure_reason}</span>}</li>)}</ul></details>}
    </section>}
    {run ? <>
      <section aria-labelledby="saved-evidence-heading" className="rounded-2xl border border-brand-200/70 bg-white/50 p-5 sm:p-6">
        <h3 id="saved-evidence-heading" className="text-xl font-semibold tracking-tight text-slate-900 sm:text-2xl">
          <label htmlFor="evidence-run">Saved evidence result</label>
        </h3>
        <p id="evidence-run-help" className="mb-4 mt-2 text-sm leading-6 text-slate-600">Choose a completed extraction to review its evidence.</p>
        <select id="evidence-run" aria-describedby="evidence-run-help" value={run.id} onChange={event => setRunId(Number(event.target.value))} className={cn(inputClass, "h-14 rounded-2xl px-4 text-base font-medium")}>
          {evidence?.items.map(item => <option key={item.id} value={item.id}>Request {item.job_id} · {formatDateTime(item.created_at)}</option>)}
        </select>
      </section>
      {run.superseded_at_completion && <Alert tone="warning">A newer resume was uploaded before this result finished. Treat this as historical evidence.</Alert>}
      <EvidenceCards key={run.id} run={run} />
      <MatchingPanel key={`${document.id}:${run.id}`} applicationId={document.application_id} documentId={document.id} extractionId={run.id} enabled={latest && canExtract && !evidence?.superseded} />
    </> : !loading && <div className="rounded-2xl border border-dashed border-slate-200 p-8 text-center"><FileSearch aria-hidden className="mx-auto size-9 text-brand-300" /><p className="mt-3 text-sm text-slate-500">No saved evidence for this resume yet.</p></div>}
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
  return <section aria-label="Extracted professional evidence" className="rounded-2xl border border-slate-200/70 bg-white/50 dark:bg-white/[0.02]">
    <h3><button type="button" aria-expanded={shown} aria-controls="evidence-list" onClick={() => reveal(!shown)} className="flex w-full items-center gap-4 rounded-2xl px-5 py-4 text-left transition hover:bg-white/60 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 dark:hover:bg-white/[0.03]">
      <span className="min-w-0 flex-1">
        <span className="block font-semibold text-slate-900">Extracted evidence <span className="font-normal tabular-nums text-slate-400">· {run.evidence.length} items</span></span>
        <span className="mt-0.5 block truncate text-xs text-slate-500">{counts.map(([key, count]) => `${labels[key]} ${count}`).join(" · ")}</span>
      </span>
      <span className="shrink-0 text-xs font-medium text-slate-500">{shown ? "Hide" : "Show"}</span>
      <ChevronDown aria-hidden className={cn("size-4 shrink-0 text-slate-400 transition-transform duration-200", shown && "rotate-180 text-brand-500")} />
    </button></h3>
    {shown && <div id="evidence-list" className="border-t border-slate-200/70 p-4 sm:p-5"><div className="flex flex-wrap items-center gap-2"><div className="flex flex-wrap gap-2" aria-label="Evidence categories">{(Object.keys(labels) as (keyof typeof labels)[]).map(key => <button key={key} type="button" aria-pressed={category === key} onClick={() => setCategory(key)} className={buttonClass({ variant: category === key ? "primary" : "secondary", size: "sm" })}>{labels[key]} <span className="opacity-70">{run.evidence.filter(item => item.category === key).length}</span></button>)}</div>
      {facts.length > 1 && <button type="button" onClick={() => setAll(!allOpen)} className={buttonClass({ variant: "ghost", size: "sm", className: "ml-auto" })}>{allOpen ? <ChevronsDownUp aria-hidden /> : <ChevronsUpDown aria-hidden />}{allOpen ? "Collapse all" : "Expand all"}</button>}</div>
    {!facts.length ? <p className="mt-4 rounded-2xl bg-slate-50 p-5 text-sm text-slate-500">No {labels[category].toLowerCase()} evidence was extracted. Missing information remains unknown.</p> : <div className="mt-4 space-y-2.5">{facts.map(fact => <FactCard key={fact.id} fact={fact} run={run} open={expanded.has(fact.id)} onToggle={() => toggle(fact.id)} />)}</div>}
    <p className="mt-5 text-xs leading-6 text-slate-500">Quotations show where information came from. They do not independently verify a candidate’s claims or guarantee an AI summary is accurate. Screening scores and DISC results are separate.</p>
    {facts.length > 6 && <button type="button" onClick={() => { reveal(false); document.getElementById("evidence-list")?.closest("section")?.scrollIntoView({ behavior: "smooth", block: "start" }); }} className="mt-3 text-xs font-medium text-slate-500 underline-offset-2 hover:text-slate-900 hover:underline">Hide evidence</button>}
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
