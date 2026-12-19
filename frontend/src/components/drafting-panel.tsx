"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, ClipboardList, Copy, FilePenLine, PencilLine, RefreshCw, Save, Send, Wallet } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { DEFAULT_INTERVIEW_QUESTION_COUNT, formatSalary, type Brief, type Configuration, type Vacancy } from "@/lib/vacancies";
import { RevealIn, RevealScope, TypedText, revealEnd, revealPlan, useRevealAfterWait } from "@/components/ui/typing-reveal";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, cardClass, cn, inputClass, textareaClass } from "@/components/ui/styles";
import { failureReasonLabel } from "@/lib/failure-reasons";

type SalaryRange = { minimum: number; maximum: number; currency: string; period: string };

type Citation = { chunk_id: number; quote: string };
type VacancyProposal = { title: string; salary_range?: SalaryRange | null; about_role: string; highlights?: string[]; responsibilities: string[]; essential_requirements: string[];
  desirable_requirements: string[]; skill_tags: string[]; project_tech_stack?: string[]; common_tech_stack?: string[]; assumptions: string[]; citations: Citation[] };
type Question = { question: string; topic: string; purpose: string; criterion_ids: number[]; expected_indicators: string[]; follow_ups: string[] };
type InterviewProposal = { questions: Question[]; assumptions: string[] };
type Job = { inputs?: { short_brief: string; facts?: { company_information: string; contract_type: string; work_mode: string; working_days: string; benefits: string[] } }; id: number; status: string; stale: boolean; saved: boolean; applied_revision: number | null; failure_reason: string | null;
  llm_calls?: { id: number; attempt: number; call_number: number; call_purpose: string; failure_reason?: string | null; validation_errors: { type: string; path?: (string | number)[] }[] | null }[];
  llm_usage?: { reported_totals: { total_tokens: number | null } };
  result: null | { kind: string; proposal: VacancyProposal | InterviewProposal; source_references: { chunk_id: number; document_id: number; location: string }[] };
  /** Role-brief wording the vacancy proposal fills in; nothing is saved until staff save the role brief. */
  rendered?: ProposalFields | null };
export type ProposalFields = { title: string; jd: string; responsibilities: string };

function Notes({ title, items }: { title: string; items: string[] }) {
  return items.length ? <section className="rounded-xl border border-amber-200 bg-amber-50/60 p-4"><h4 className="text-sm font-semibold">{title}</h4><ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-6">{items.map((item, i) => <li key={i}>{item}</li>)}</ul></section> : null;
}

/** Use the same technology grouping in the preview and clipboard output. */
function commonTechnologies(project: string[], common: string[], legacy: string[]) {
  const seen = new Set(project.map(item => item.toLocaleLowerCase()));
  return [...common, ...legacy].filter(item => {
    const key = item.toLocaleLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

function vacancyProposalText(proposal: VacancyProposal) {
  const project = proposal.project_tech_stack ?? [];
  const common = commonTechnologies(project, proposal.common_tech_stack ?? [], proposal.skill_tags ?? []);
  const section = (title: string, items: string[]) => items.length
    ? `${title}\n${items.map(item => `- ${item}`).join("\n")}` : "";
  const technologies = [section("From project documents", project), section("Common for this role", common)]
    .filter(Boolean).join("\n\n");
  return [proposal.title, `About the Role\n${proposal.about_role}`,
    section("Key Responsibilities", proposal.responsibilities),
    section("Requirements", proposal.essential_requirements),
    section("Nice to Have", proposal.desirable_requirements),
    technologies ? `Tech Stack\n\n${technologies}` : "",
  ].filter(Boolean).join("\n\n");
}

/** Project technologies (named in selected documents) kept apart from typical role technologies. */
function TechStack({ project, common, legacy = [] }: { project: string[]; common: string[]; legacy?: string[] }) {
  common = commonTechnologies(project, common, legacy);
  if (!project.length && !common.length) return null;
  const group = (label: string, note: string, items: string[], sourced: boolean) => items.length ? <div>
    <div className="flex items-center gap-3">
      <p className="shrink-0 text-[12px] font-semibold uppercase tracking-[0.16em] text-slate-500">{label}</p>
      <span aria-hidden className="h-px flex-1 bg-gradient-to-r from-slate-200 to-transparent" />
      <span className="shrink-0 text-xs tabular-nums text-slate-400">{items.length}</span>
    </div>
    <p className="mt-1 text-xs text-slate-400">{note}</p>
    <ul aria-label={label} className="mt-3 flex flex-wrap gap-2">{items.map(item => {
      // "Tool (e.g. A or B)": the term leads, the examples sit quieter beside it.
      const [, term, examples] = item.match(/^(.*?)\s*(\(e\.g\..*\))$/) ?? [, item, ""];
      return <li key={item} className={cn("inline-flex items-center gap-2 rounded-full py-1 pl-2.5 pr-3 text-[14px] font-medium leading-5 transition-colors", sourced
        ? "bg-brand-600 text-white shadow-[0_6px_14px_-6px_var(--color-accent-glow)] hover:bg-brand-700 dark:bg-brand-500 dark:text-[#1b1233] dark:shadow-none dark:hover:bg-brand-600"
        : "bg-brand-100 text-brand-700 hover:bg-brand-200 dark:bg-brand-500/[0.18] dark:text-brand-700 dark:ring-1 dark:ring-inset dark:ring-brand-500/25 dark:hover:bg-brand-500/[0.28]")}>
        <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", sourced ? "bg-white dark:bg-[#1b1233]" : "bg-brand-500 dark:bg-brand-400")} />
        <span>{term}{examples && <span className={cn("ml-1 font-normal", sourced ? "text-white/70 dark:text-[#1b1233]/70" : "text-brand-500 dark:text-white/60")}>{examples}</span>}</span>
      </li>;
    })}</ul>
  </div> : null;
  return <section className="rounded-2xl border border-slate-200/70 bg-white/60 p-5">
    <h4 className="font-semibold tracking-tight">Tech Stack</h4>
    <div className="mt-4 space-y-6">
      {group("From project documents", "Named in your selected sources", project, true)}
      {group("Common for this role", "Typical expectations to confirm", common, false)}
    </div>
  </section>;
}

/** Proposed pay only; role settings always remain controlled by the staff form. */
function ProposalDetails({ proposal, version }: { proposal: VacancyProposal; version: Configuration }) {
  const salary = proposal.salary_range;
  const staffSalary = version.salary_min != null || version.salary_max != null;
  if (!salary) return null;
  const chip = "inline-flex items-center gap-1.5 rounded-full bg-surface px-3 py-1 text-xs font-medium text-slate-700 ring-1 ring-inset ring-slate-200";
  return <ul aria-label="Proposed role details" className="mt-3 flex flex-wrap gap-2">
    {salary && <li className={chip}><Wallet aria-hidden className="size-3.5 text-brand-500" /><span className="text-slate-500">{staffSalary ? "Saved salary" : "Historical unsourced estimate — not applied"}</span>{formatSalary({ salary_min: salary.minimum, salary_max: salary.maximum, salary_currency: salary.currency, salary_period: salary.period })}</li>}
  </ul>;
}

export function DraftingPanel({ vacancyId, version, kind, dirty = false, formBrief, contextReady = true, onApplied, onFill, filledJobId = null }: {
  vacancyId: number; version: Configuration; kind: "vacancy" | "interview"; dirty?: boolean; formBrief?: Brief | null; contextReady?: boolean; onApplied?: (record: Vacancy) => void;
  /** Vacancy proposals fill the role-brief form; Save role brief then applies it. */
  onFill?: (jobId: number, fields: ProposalFields) => void; filledJobId?: number | null;
}) {
  const base = `/staff/vacancies/${vacancyId}/versions/${version.id}/drafting`;
  const [jobs, setJobs] = useState<Job[]>([]);
  const [brief, setBrief] = useState(""), [instruction, setInstruction] = useState("");
  const [count, setCount] = useState(DEFAULT_INTERVIEW_QUESTION_COUNT), [application, setApplication] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState(""), [copied, setCopied] = useState(false);
  const [reviewedFor, setReviewedFor] = useState<number | null>(null);
  const pending = useRef<{ body: string; key: string } | null>(null);
  const current = jobs[0];
  const reviewed = Boolean(current && reviewedFor === current.id);
  const setReviewed = (value: boolean) => setReviewedFor(value ? current?.id ?? null : null);
  const running = jobs.some(j => ["queued", "running"].includes(j.status));
  const locked = (kind !== "vacancy" && dirty) || !contextReady || (kind === "vacancy" ? version.status !== "draft" : version.status !== "approved");
  const filled = Boolean(current && filledJobId === current.id && !current.applied_revision);
  const load = useCallback(async () => {
    try { const data = await request<{ items: Job[] }>(`${base}/${kind}/jobs`); setJobs(data.items); }
    catch (e) { setError((e as Error).message); }
  }, [base, kind]);
  useEffect(() => {
    const refresh = () => { void load(); };
    window.addEventListener("wehire:workflow-updated", refresh);
    return () => window.removeEventListener("wehire:workflow-updated", refresh);
  }, [load]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load]);
  useEffect(() => { if (!running) return; const timer = setInterval(() => void load(), 2500); return () => clearInterval(timer); }, [running, load]);
  async function generate(revise = false) {
    if (busy || locked) return;
    setBusy(true); setError("");
    const payload = { revision: version.revision, short_brief: brief || (revise ? current?.inputs?.short_brief ?? "" : ""), question_count: count,
      application_id: application ? Number(application) : null,
      parent_job_id: revise ? current?.id : null, instruction: revise ? instruction : "", ...(kind === "vacancy" && formBrief ? { brief: formBrief } : {}) };
    const body = JSON.stringify(payload);
    if (pending.current?.body !== body) pending.current = { body, key: crypto.randomUUID() };
    try {
      const row = await request<Job>(`${base}/${kind}/jobs`, "POST", payload, { "Idempotency-Key": pending.current.key });
      pending.current = null; setJobs(previous => [row, ...previous.filter(job => job.id !== row.id)]); setReviewed(false); setInstruction("");
      await load();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function act(action: string) {
    if (!current || busy) return; setBusy(true); setError("");
    try {
      const result = await request<Vacancy | Job>(`${base}/${kind}/jobs/${current.id}/${action}`, "POST",
        { revision: version.revision, review_confirmed: true, ...(action === "apply" && formBrief ? { brief: formBrief } : {}) });
      if (action === "apply") onApplied?.(result as Vacancy);
      await load();
      // Lets the vacancy page re-check readiness (e.g. the all-approved acknowledgement).
      window.dispatchEvent(new Event("wehire:workflow-updated"));
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  const vp = current?.result?.kind === "vacancy" ? current.result.proposal as VacancyProposal : null;
  const vacancyHighlights = vp ? [...(vp.highlights ?? []), vp.title, ...vp.skill_tags, ...(vp.project_tech_stack ?? []), ...(vp.common_tech_stack ?? [])] : [];
  const ip = current?.result?.kind === "interview" ? current.result.proposal as InterviewProposal : null;
  // A proposal that finishes while this panel watched the job run types in, in reading order.
  const reveal = useRevealAfterWait(base + kind, running, current?.result ? current.id : null);
  const sections: [string, string[]][] = vp ? [["Key Responsibilities", vp.responsibilities], ["Requirements", vp.essential_requirements], ["Nice to Have", vp.desirable_requirements]] : [];
  const plan = revealPlan(vp ? [vp.title, vp.about_role, ...sections.flatMap(([, items]) => items)]
    : ip ? ip.questions.flatMap(q => [q.question, q.purpose]) : []);
  const sectionStart = (index: number) => 2 + sections.slice(0, index).reduce((sum, [, items]) => sum + items.length, 0);
  async function copy() {
    try {
      const text = ip ? ip.questions.map((q, i) => `${i + 1}. ${q.question}\nPurpose: ${q.purpose}\nIllustrative indicators: ${q.expected_indicators.join("; ")}\nFollow-ups: ${q.follow_ups.join("; ")}`).join("\n\n")
        : vp ? vacancyProposalText(vp) : "";
      await navigator.clipboard.writeText(text); setCopied(true); setTimeout(() => setCopied(false), 1800);
    } catch { setError("Clipboard access is unavailable. Select and copy the displayed text."); }
  }
  return <section id={`${kind}-drafting`} className={cn(cardClass, "scroll-mt-32 space-y-5 p-5 sm:p-7")} aria-label={kind === "vacancy" ? "AI vacancy drafting" : "Interview question drafting"}>
    <header><Badge tone="brand">{kind === "vacancy" ? "Draft with AI" : "Interview preparation"}</Badge><h2 className="mt-3 text-xl font-semibold">{kind === "vacancy" ? "Turn a short brief into a professional vacancy" : "Prepare questions for this approved role"}</h2><p className="mt-2 text-sm leading-6 text-slate-500">{kind === "vacancy" ? "Uses the optional project context above. Review the proposal before applying; nothing is approved automatically." : "Questions use the approved role, seniority and rating anchors. Expected indicators are examples; no interview scoring is performed."}</p></header>
    {error && <Alert>{error}</Alert>}
    {!contextReady && kind === "vacancy" && <Alert tone="info">Selected project documents must be Ready. Retry indexing or remove them to draft without documents.</Alert>}
    {dirty && kind === "vacancy" && <Alert tone="info">Your current role details will be used for drafting. Applying a reviewed proposal saves those details and replaces the title, job description and responsibilities with the proposal.</Alert>}
    {dirty && kind !== "vacancy" && <Alert tone="info">Save or discard your manual changes before drafting interview questions.</Alert>}
    {kind === "vacancy" ? <>
      <label className="block text-sm font-medium">Short role brief<textarea value={brief} maxLength={4000} onChange={e => setBrief(e.target.value)} className={cn(textareaClass, "mt-2 min-h-28 py-3")} placeholder="e.g. Hire a junior AI engineer to help build our internal support chatbot." /></label>
    </> : <div className="grid gap-4 sm:grid-cols-2"><label className="text-sm font-medium">Number of questions<input type="number" min={1} max={15} value={count} onChange={e => setCount(Number(e.target.value))} className={cn(inputClass, "mt-2 h-11")} /></label><label className="text-sm font-medium">Application ID (optional)<input type="number" min={1} value={application} onChange={e => setApplication(e.target.value)} className={cn(inputClass, "mt-2 h-11")} placeholder="Leave blank for a role-level set" /><span className="mt-1 block text-xs font-normal text-slate-500">Must be pinned to this exact approved configuration. No applicant answers or personal data are used.</span></label></div>}
    <div className="flex flex-wrap items-center gap-3"><button type="button" disabled={busy || running || locked || (kind === "vacancy" && !brief.trim()) || count < 1 || count > 15} onClick={() => void generate()} className={buttonClass()}>{busy || running ? <Spinner /> : kind === "vacancy" ? <FilePenLine /> : <ClipboardList />}{running ? "Processing…" : kind === "vacancy" ? "Generate vacancy proposal" : "Generate interview questions"}</button><button type="button" onClick={() => void load()} className={buttonClass({ variant: "ghost" })}><RefreshCw />Refresh proposal</button></div>
    {current && <p role="status" className="text-sm text-slate-500">{current.status}{current.failure_reason ? ` · ${current.failure_reason}` : ""}</p>}
    {current?.llm_calls?.some(call => call.validation_errors?.length) && <section aria-label="Validation details" className="rounded-xl border border-amber-200 bg-amber-50/60 p-4">
      <h4 className="text-sm font-semibold">Model output validation details</h4>
      <p className="mt-1 text-sm text-slate-600">Each entry shows why a model response was rejected. Invalid output is rejected without an automatic repair call.</p>
      {current.llm_calls.filter(call => call.validation_errors?.length).map(call => <div key={call.id} className="mt-3 text-sm">
        <p className="font-medium">Attempt {call.attempt} · Call {call.call_number} · {call.call_purpose}{call.failure_reason ? ` · ${failureReasonLabel(call.failure_reason)}` : ""}</p>
        <ul className="mt-1 list-disc space-y-1 pl-5">{call.validation_errors!.map((error, index) => <li key={index}>
          {error.path?.length ? <code>{error.path.join(".")}: </code> : null}{error.type.replaceAll("_", " ")}
        </li>)}</ul>
      </div>)}
    </section>}
    {current?.status === "failed" && !current.llm_calls?.some(call => call.validation_errors?.length) && <p className="text-sm text-slate-500">Detailed validation diagnostics are unavailable for this request. Older requests cannot be reconstructed.</p>}

    {current?.stale && <Alert tone="info">Source inputs changed, or this proposal was applied. Historical content is retained; generate a fresh proposal before applying again.</Alert>}
    {(vp || ip) && <RevealScope active={reveal} revealKey={current?.id ?? 0} className="space-y-5">
    {vp && <article className="space-y-5 rounded-2xl border border-slate-200 bg-white/50 p-5"><header><h3 className="text-xl font-semibold"><TypedText text={vp.title} slot={plan[0]} /></h3><ProposalDetails proposal={vp} version={version} /></header><RevealIn as="section" at={plan[1]}><h4 className="font-semibold">About the Role</h4><p className="mt-2 whitespace-pre-wrap text-sm leading-7"><TypedText text={vp.about_role} slot={plan[1]} highlights={vacancyHighlights} /></p></RevealIn>{sections.map(([title, items], sectionIndex) => <RevealIn as="section" key={title} at={plan[sectionStart(sectionIndex)]}><h4 className="font-semibold">{title}</h4><ul className="mt-2 list-disc space-y-1 pl-5 text-sm leading-7">{items.map((x, i) => <RevealIn as="li" key={i} at={plan[sectionStart(sectionIndex) + i]}><TypedText text={x} slot={plan[sectionStart(sectionIndex) + i]} highlights={vacancyHighlights} /></RevealIn>)}</ul></RevealIn>)}<RevealIn at={revealEnd(plan)} className="space-y-5"><TechStack project={vp.project_tech_stack ?? []} common={vp.common_tech_stack ?? []} legacy={vp.skill_tags} />{current?.inputs?.facts && Object.values(current.inputs.facts).some(value => Array.isArray(value) ? value.length : value) && <>
      {Object.entries(current.inputs.facts).filter(([key, value]) => key !== "benefits" && !!value).map(([key, value]) => <section key={key}><h4 className="font-semibold capitalize">{key.replaceAll("_", " ")}</h4><p className="mt-2 whitespace-pre-wrap text-sm leading-7">{value as string}</p></section>)}
      <Notes title="What you'll gain (staff-confirmed)" items={current.inputs.facts.benefits} />
    </>}{!!vp.citations.length && <details><summary className="cursor-pointer text-sm font-medium">Project source support</summary>{vp.citations.map(c => <blockquote key={c.chunk_id} className="mt-3 border-l-2 border-brand-200 pl-3 text-sm">Chunk {c.chunk_id}: {c.quote}</blockquote>)}</details>}</RevealIn></article>}
    {ip && <div className="space-y-4">{ip.questions.map((q, i) => <RevealIn as="article" key={i} at={plan[i * 2]} className="rounded-2xl border border-slate-200 bg-white/50 p-5"><p className="text-xs font-semibold uppercase tracking-wide text-brand-600">{i + 1} · {q.topic}</p><h3 className="mt-2 text-lg font-semibold"><TypedText text={q.question} slot={plan[i * 2]} /></h3><p className="mt-2 text-sm leading-6 text-slate-500"><TypedText text={q.purpose} slot={plan[i * 2 + 1]} /></p><p className="mt-2 text-xs text-slate-500">Criteria: {q.criterion_ids.join(", ") || "General role context"}</p><details className="mt-4"><summary className="cursor-pointer text-sm font-medium">Illustrative answer indicators and follow-ups</summary><ul className="mt-2 list-disc pl-5 text-sm leading-7">{q.expected_indicators.map((x, n) => <li key={n}>{x}</li>)}</ul>{q.follow_ups.map((x, n) => <p key={n} className="mt-2 text-sm">Follow-up: {x}</p>)}</details></RevealIn>)}</div>}
    </RevealScope>}
    {current?.result && <div className="space-y-4 border-t border-slate-200/70 pt-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h3 className="text-base font-semibold">Refine and apply</h3>
        <button type="button" onClick={() => void copy()} className={buttonClass({ variant: "secondary", size: "sm" })}>{copied ? <Check /> : <Copy />}{copied ? "Copied" : `Copy ${kind === "vacancy" ? "proposal" : "questions"}`}</button>
      </div>

      <section aria-labelledby="revision-heading" className="rounded-2xl border border-slate-200/70 bg-white/40 p-4 sm:p-5">
        <label id="revision-heading" htmlFor="revision-instruction" className="flex items-center gap-2.5 text-sm font-semibold"><span aria-hidden className="grid size-7 place-items-center rounded-lg bg-brand-50 text-brand-600 ring-1 ring-inset ring-brand-100"><PencilLine className="size-3.5" /></span>Request a revision</label>
        <p className="mt-1 text-xs leading-5 text-slate-500">Describe what to change. A new proposal is created; this one stays in history.</p>
        <textarea id="revision-instruction" value={instruction} maxLength={4000} onChange={e => setInstruction(e.target.value)} className={cn(autoTextareaClass, "mt-3 min-h-24")} placeholder="e.g. Focus more on practical API debugging, keeping junior expectations." />
        <div className="mt-4 flex justify-end">
          <button type="button" disabled={busy || running || locked || !instruction.trim() || (current.stale && !current.applied_revision)} onClick={() => void generate(true)} className={buttonClass({ variant: "secondary" })}>{running ? <Spinner /> : <Send />}Create revised proposal</button>
        </div>
      </section>

      <section aria-label="Review and apply" className="rounded-2xl border border-slate-200/70 bg-white/40 p-4 sm:p-5">
        <label className={cn("flex cursor-pointer items-start gap-3 rounded-xl border p-3.5 text-sm leading-6 transition-colors", reviewed ? "border-brand-300 bg-brand-50/70" : "border-slate-200 hover:border-slate-300")}>
          <input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} className="mt-1 size-4 shrink-0 accent-brand-600" />
          <span>I reviewed the wording and source context. <span className="text-slate-500">This does not approve a vacancy or evaluate a candidate.</span></span>
        </label>
        <div className="mt-5 flex flex-col-reverse gap-3 sm:flex-row sm:items-center sm:justify-end">
          {filled && <p role="status" className="text-xs leading-5 text-slate-500 sm:mr-auto">Added to the role brief. Review the wording, then click Save role brief to keep it.</p>}
          <button type="button" disabled={busy || locked || !reviewed || current.stale || !!current.applied_revision || current.saved || filled || (kind === "vacancy" && !(onFill && current.rendered))}
            onClick={() => { if (kind === "vacancy") { if (current.rendered) onFill?.(current.id, current.rendered); } else void act("save"); }} className={buttonClass()}>
            {current.applied_revision || current.saved || filled ? <Check /> : <Save />}{kind === "vacancy" ? (current.applied_revision ? "Applied to draft" : filled ? "Added to role brief" : "Apply proposal to draft") : current.saved ? "Question set saved" : "Save question set"}</button>
        </div>
      </section>
    </div>}
  </section>;
}
