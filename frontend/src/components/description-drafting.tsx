"use client";

import { useCallback, useEffect, useImperativeHandle, useRef, useState, type ReactNode, type Ref } from "react";
import { ArrowRight, Check, CircleAlert, CircleCheck, RotateCcw, X } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { DEFAULT_INTERVIEW_QUESTION_COUNT, draftYears, type Brief, type Configuration } from "@/lib/vacancies";
import { failureReasonLabel } from "@/lib/failure-reasons";
import { RevealIn, RevealScope, TypedText, revealEnd, revealPlan, useRevealAfterWait } from "@/components/ui/typing-reveal";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, cn, inputClass, textareaClass } from "@/components/ui/styles";
import type { ProposalFields, VacancyProposal } from "@/components/drafting-panel";
import { TechStack, emphasizeDraft } from "@/components/jd-text";

type Job = {
  id: number; status: string; stale: boolean; applied_revision: number | null; failure_reason: string | null;
  inputs?: { short_brief: string; then_scorecard?: boolean };
  llm_calls?: { id: number; attempt: number; call_number: number; call_purpose: string; failure_reason?: string | null; validation_errors: { type: string; path?: (string | number)[] }[] | null }[];
  result: null | { kind?: string; proposal: Partial<VacancyProposal> };
  rendered?: ProposalFields | null;
};

/** "Update description and scorecard" from the Project documents card. */
export type DescriptionDraftingHandle = {
  /** Draft the description again; once staff save it the scorecard regenerates. `fallbackBrief` is used when
   * this version has no short brief yet (e.g. a new draft version). Focuses the brief when there is none. */
  update: (fallbackBrief: string) => void;
};

/** Session marker for a description draft staff discarded; approval does not warn about those. */
export const dismissedKey = (id: number) => `wehire:dismissed-draft:${id}`;
/** Phrases the draft emphasises: model highlights and named technologies. */
const highlightsOf = (proposal: Partial<VacancyProposal> = {}) =>
  [...(proposal.highlights ?? []), ...(proposal.skill_tags ?? []), ...(proposal.project_tech_stack ?? []), ...(proposal.common_tech_stack ?? [])];

/**
 * Step 2 of "Define the role": a short brief drafts the job description and responsibilities from the
 * basics above. The draft is reviewed in place; Keep puts it in the fields and Save role brief applies it.
 */
export function DescriptionDrafting({ ref, vacancyId, version, brief, locked, contextReady, missingBasics, filledJobId, onKeep, children }: {
  ref?: Ref<DescriptionDraftingHandle>;
  vacancyId: number; version: Configuration; brief: Brief; locked: boolean; contextReady: boolean; missingBasics: string[];
  filledJobId: number | null; onKeep: (jobId: number, fields: Pick<ProposalFields, "jd" | "responsibilities">) => void;
  /** The job description and responsibilities fields, shown whenever no draft is waiting for review. */
  children: ReactNode;
}) {
  const base = `/staff/vacancies/${vacancyId}/versions/${version.id}/drafting/vacancy/jobs`;
  const [jobs, setJobs] = useState<Job[]>([]);
  const [shortBrief, setShortBrief] = useState(""), [instruction, setInstruction] = useState("");
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [dismissed, setDismissed] = useState<number | null>(null);
  const touched = useRef(false);
  const briefInput = useRef<HTMLTextAreaElement>(null);
  const pending = useRef<{ body: string; key: string } | null>(null);
  const current = jobs[0];
  const running = jobs.some(job => job.status === "queued" || job.status === "running");

  const load = useCallback(async () => {
    try {
      const data = await request<{ items: Job[] }>(base);
      setJobs(data.items); setError("");
      // Show the brief behind the latest draft until staff type their own.
      if (!touched.current && data.items[0]?.inputs?.short_brief) setShortBrief(data.items[0].inputs.short_brief);
      const latest = data.items[0]?.id;
      if (latest && typeof window !== "undefined" && sessionStorage.getItem(dismissedKey(latest))) setDismissed(latest);
    } catch (e) { setError((e as Error).message); }
  }, [base]);
  useEffect(() => {
    const refresh = () => { void load(); };
    window.addEventListener("wehire:workflow-updated", refresh);
    return () => window.removeEventListener("wehire:workflow-updated", refresh);
  }, [load]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load]);
  useEffect(() => { if (!running) return; const timer = setInterval(() => void load(), 2500); return () => clearInterval(timer); }, [running, load]);

  const review = current?.status === "succeeded" && current.rendered && !current.stale && !current.applied_revision
    && filledJobId !== current.id && dismissed !== current.id ? current : null;
  const reveal = useRevealAfterWait(base, running, review ? review.id : null);
  const blocked = locked || !contextReady || missingBasics.length > 0;

  async function generate(revise: boolean, update?: { shortBrief: string }) {
    if (busy || running || blocked) return;
    setBusy(true); setError("");
    // "Draft again" over an unsaved update draft keeps regenerating the scorecard; a revision inherits it on the server.
    const thenScorecard = Boolean(update) || (!revise && Boolean(current?.inputs?.then_scorecard && !current.applied_revision && dismissed !== current.id));
    const payload = { revision: version.revision, short_brief: update?.shortBrief ?? (shortBrief.trim() || (revise ? current?.inputs?.short_brief ?? "" : "")),
      question_count: DEFAULT_INTERVIEW_QUESTION_COUNT, application_id: null, parent_job_id: revise ? current?.id : null,
      instruction: revise ? instruction.trim() : "", brief, ...(thenScorecard ? { then_scorecard: true } : {}) };
    const body = JSON.stringify(payload);
    if (pending.current?.body !== body) pending.current = { body, key: crypto.randomUUID() };
    try {
      const job = await request<Job>(base, "POST", payload, { "Idempotency-Key": pending.current.key });
      pending.current = null; setJobs(previous => [job, ...previous.filter(item => item.id !== job.id)]); setInstruction("");
      await load();
      // The Project documents card shows the draft is on its way.
      if (thenScorecard) window.dispatchEvent(new Event("wehire:workflow-updated"));
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  useImperativeHandle(ref, () => ({
    update(fallbackBrief: string) {
      const text = shortBrief.trim() || current?.inputs?.short_brief || fallbackBrief.trim();
      if (!text) { briefInput.current?.focus(); return; }
      if (!shortBrief.trim()) setShortBrief(text);
      void generate(false, { shortBrief: text });
    },
  }));
  function discard(id: number) { sessionStorage.setItem(dismissedKey(id), "1"); setDismissed(id); }

  if (locked) return <>{children}</>;
  const failed = current?.status === "failed" ? current : null;
  const invalid = failed?.llm_calls?.filter(call => call.validation_errors?.length) ?? [];
  return <div className="space-y-5">
    <label className="block min-w-0">
      <span className="flex h-5 items-center justify-between gap-3 text-sm font-medium text-slate-700">Short role brief<span className="text-xs font-normal text-slate-400">Used only for drafting</span></span>
      <textarea ref={briefInput} value={shortBrief} maxLength={4000} onChange={e => { touched.current = true; setShortBrief(e.target.value); }}
        placeholder="e.g. Hire engineers to build and maintain our internal HR web app." className={cn(autoTextareaClass, "mt-2 min-h-20")} />
    </label>
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="min-w-0 flex-1 text-xs leading-5 text-slate-500" role="status">
        {missingBasics.length ? <span className="inline-flex items-start gap-1.5 text-amber-700 dark:text-[#fcd34d]"><CircleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />Fill in {missingBasics.join(", ")} before drafting. The AI writes from the basics above.</span>
          : !contextReady ? "Wait for the Knowledge Base files to finish reading, then draft."
          : running ? <span className="inline-flex items-center gap-2"><Spinner />Drafting from the basics above…</span>
          : "Uses the basics above and your selected project documents. Typing the description yourself works too."}
      </p>
      <button type="button" disabled={busy || running || blocked || !shortBrief.trim()} onClick={() => void generate(false)} aria-busy={busy || running}
        className={buttonClass({ className: "group shrink-0 gap-3 pl-5 pr-1.5" })}>
        {running ? "Drafting…" : review ? "Draft again" : "Draft description"}
        <span aria-hidden className="grid size-8 place-items-center rounded-full bg-white/20 ring-1 ring-inset ring-white/25 transition-colors group-hover:bg-white/30">{busy || running ? <Spinner /> : <ArrowRight data-button-icon="" className="transition-transform duration-300 group-hover:translate-x-0.5" />}</span>
      </button>
    </div>
    {error && <Alert>{error}</Alert>}
    {failed && <Alert title="The draft could not be written">{failed.failure_reason ? failureReasonLabel(failed.failure_reason) : "Try drafting again."}
      {invalid.length > 0 && <ul className="mt-2 list-disc space-y-1 pl-5 text-xs">{invalid.flatMap(call => call.validation_errors!.map((item, n) =>
        <li key={`${call.id}-${n}`}>{item.path?.length ? <code>{item.path.join(".")}: </code> : null}{item.type.replaceAll("_", " ")}</li>))}</ul>}</Alert>}
    {review?.rendered ? <DraftReview job={review} brief={brief} reveal={reveal} busy={busy || running} instruction={instruction} setInstruction={setInstruction}
      onRevise={() => void generate(true)} onKeep={() => { const marks = highlightsOf(review.result?.proposal); onKeep(review.id, { jd: emphasizeDraft(review.rendered!.jd, marks), responsibilities: emphasizeDraft(review.rendered!.responsibilities, marks) }); }} onDiscard={() => discard(review.id)} />
      : <>
        {filledJobId != null && filledJobId === current?.id && <p role="status" className="flex items-center gap-2 text-xs text-slate-500"><CircleCheck aria-hidden className="size-3.5 text-emerald-600" />Draft added below. Edit anything you like, then click Save role brief{current.inputs?.then_scorecard ? "; the scorecard regenerates after that." : "."}</p>}
        {children}
      </>}
  </div>;
}

function DraftReview({ job, brief, reveal, busy, instruction, setInstruction, onRevise, onKeep, onDiscard }: {
  job: Job; brief: Brief; reveal: boolean; busy: boolean; instruction: string; setInstruction: (value: string) => void;
  onRevise: () => void; onKeep: () => void; onDiscard: () => void;
}) {
  const { jd, responsibilities } = job.rendered!;
  const proposal = job.result?.proposal ?? {};
  const years = draftYears(brief, jd);
  const citations = proposal.citations ?? [];
  const box = cn(textareaClass, "py-3.5 text-[0.95rem] leading-7");
  // Plain text from older drafts can be long; the formatted view shows everything, tech stack included.
  const plain = cn(box, "mt-2 max-h-[32rem] overflow-y-auto whitespace-pre-wrap");
  // Same emphasis as the old proposal card: model highlights and named technologies are bold.
  const highlights = highlightsOf(proposal);
  const sections: [string, string[]][] = [["Requirements", proposal.essential_requirements ?? []], ["Nice to Have", proposal.desirable_requirements ?? []]];
  const duties = proposal.responsibilities ?? [];
  const structured = Boolean(proposal.about_role);
  const plan = structured ? revealPlan([proposal.about_role!, ...sections.flatMap(([, items]) => items), ...duties]) : revealPlan([jd, responsibilities]);
  const start = (index: number) => 1 + sections.slice(0, index).reduce((sum, [, items]) => sum + items.length, 0);
  const dutyStart = start(sections.length);
  const list = (items: string[], from: number) => <ul className="mt-1.5 list-disc space-y-1 pl-5 marker:text-brand-400">{items.map((item, i) =>
    <RevealIn as="li" key={i} at={plan[from + i]}><TypedText text={item} slot={plan[from + i]} highlights={highlights} /></RevealIn>)}</ul>;
  return <section aria-label="AI draft for review" className="rounded-3xl p-1 ring-2 ring-brand-200 dark:ring-brand-400/30">
    <div className="space-y-4 rounded-[1.3rem] bg-white/80 p-4 sm:p-5 dark:bg-white/[0.04]">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Badge tone="brand">AI draft · review before keeping</Badge>
        <button type="button" onClick={onDiscard} className={buttonClass({ variant: "ghost", size: "sm" })}><X data-button-icon="" />Discard draft</button>
      </div>
      {job.inputs?.then_scorecard && <p className="text-xs leading-5 text-slate-500">Uses the new Knowledge Base files. After you keep it and save the role brief, the scorecard regenerates from it for you to review.</p>}
      <RevealScope active={reveal} revealKey={job.id} className="space-y-4">
        <div><p className="text-sm font-medium text-slate-700">Job description</p>
          {structured ? <div className={cn(box, "mt-2 space-y-4")}>
            <RevealIn as="section" at={plan[0]}><h4 className="font-semibold">About the Role</h4><p className="mt-1.5 whitespace-pre-wrap"><TypedText text={proposal.about_role!} slot={plan[0]} highlights={highlights} /></p></RevealIn>
            {sections.map(([title, items], index) => items.length > 0 && <RevealIn as="section" key={title} at={plan[start(index)]}><h4 className="font-semibold">{title}</h4>{list(items, start(index))}</RevealIn>)}
            <RevealIn at={revealEnd(plan)}><TechStack project={proposal.project_tech_stack ?? []} common={proposal.common_tech_stack ?? []} legacy={proposal.skill_tags ?? []} /></RevealIn>
          </div> : <RevealIn at={plan[0]} className={plain}><TypedText text={jd} slot={plan[0]} /></RevealIn>}
        </div>
        <div><p className="text-sm font-medium text-slate-700">Responsibilities</p>
          {structured && duties.length ? <div className={cn(box, "mt-2")}>{list(duties, dutyStart)}</div>
            : <RevealIn at={plan[1]} className={plain}><TypedText text={responsibilities} slot={plan[1]} /></RevealIn>}
        </div>
      </RevealScope>
            {years && <p role="status" className={cn("flex items-start gap-2 text-xs leading-5", years.ok ? "text-slate-500" : "text-amber-700 dark:text-[#fcd34d]")}>
        {years.ok ? <CircleCheck aria-hidden className="mt-0.5 size-3.5 shrink-0 text-emerald-600" /> : <CircleAlert aria-hidden className="mt-0.5 size-3.5 shrink-0" />}
        {years.ok ? `The years match your role brief (${years.ranges}).`
          : `The years in this draft (${years.found.length ? years.found.map(n => `${n} ${n === 1 ? "year" : "years"}`).join(", ") : "no years"}) don't match your role brief (${years.ranges}). Ask for a change, or fix them after keeping.`}
      </p>}
      {citations.length > 0 && <details className="text-sm"><summary className="cursor-pointer text-xs font-medium text-slate-500">Project source support · {citations.length}</summary>
        {citations.map(c => <blockquote key={c.chunk_id} className="mt-2 border-l-2 border-brand-200 pl-3 text-xs leading-5 text-slate-600">{c.quote}</blockquote>)}</details>}
    </div>
    <div className="flex flex-col gap-2 p-2.5 sm:flex-row sm:items-center">
      <input aria-label="Ask for a change" value={instruction} maxLength={4000} onChange={e => setInstruction(e.target.value)}
        onKeyDown={e => { if (e.key === "Enter" && instruction.trim() && !busy) { e.preventDefault(); onRevise(); } }}
        placeholder="Ask for a change, e.g. shorter About the role" className={cn(inputClass, "h-11 min-w-0 flex-1 text-sm")} />
      <div className="flex gap-2">
        <button type="button" disabled={busy || !instruction.trim()} onClick={onRevise} className={buttonClass({ variant: "secondary", className: "h-11 flex-1 sm:flex-none" })}><RotateCcw data-button-icon="" />Revise</button>
        <button type="button" disabled={busy} onClick={onKeep} className={buttonClass({ className: "h-11 flex-1 sm:flex-none" })}><Check data-button-icon="" />Keep this draft</button>
      </div>
    </div>
  </section>;
}
