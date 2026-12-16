"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Search, RefreshCw, Wallet } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { formatSalary, type Configuration, type Vacancy } from "@/lib/vacancies";
import { Alert, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { failureReasonLabel } from "@/lib/failure-reasons";

type Evidence = { source_id: string; minimum: string; maximum: string; currency: string; period: string; basis: string; comparable: boolean; reason: string; quote: string };
type Result = { sources: { source_id: string; url: string; title: string; excerpt: string; published_date: string | null; retrieved_at: string }[];
  as_of: string; interpretation: { proposal?: {rationale:string;source_ids:string[]} | null; summary: string; limitations: string[]; evidence: Evidence[] };
  calculation: { status: string; minimum: number | null; maximum: number | null; currency: string; period: string; sample_count: number;
    method?:string; benchmark?:{minimum:number|null;maximum:number|null}; benchmark_comparison?:{minimum_difference:string;maximum_difference:string}|null; proposal_issue?:string|null; rejected_citations?:{source_id:string;reason:string}[];
    salary_reference?:{minimum:number;maximum:number;currency:string;period:string;basis:string|null}|null; required_sources: number; internal_band_conflict: boolean; limitations: string[]; excluded: { source_id: string; reason: string }[] } };
type Job = { id: number; status: string; stale: boolean; stale_reasons?: string[]; failure_reason: string | null; result: Result | null;
  reviews: { action: string; reason: string; created_at: string }[];
  tool_calls: { id: number; status: string; error_code: string | null; reported_credits: number | null }[];
  llm_usage?: { reported_totals: { total_tokens: number | null } };
  llm_calls?: { id: number; validation_errors: { type: string; path?: (string | number)[] }[] | null; failure_reason?: string | null }[] };

function SalarySummary({ text }: { text: string }) {
  // Render only bold spans; React escapes all source text, including HTML.
  return <>{text.split(/(\*\*[^*\n]+\*\*)/g).map((part, index) =>
    part.startsWith("**") && part.endsWith("**")
      ? <strong key={index} className="font-semibold">{part.slice(2, -2)}</strong>
      : part)}</>;
}

/** Why an AI range was not accepted; its own summary would quote that range, so this replaces it. */
function proposalIssueText(calculation: { proposal_issue?: string | null; rejected_citations?: { source_id: string; reason: string }[]; sample_count: number; required_sources: number }) {
  const shortfall = `Only ${calculation.sample_count} of the ${calculation.required_sources} required comparable sources qualified, so no range is proposed. Review the evidence below, or research again with a different experience range.`;
  const cited = (calculation.rejected_citations ?? []).map(c => `${c.source_id.replace("-", " ")} (${c.reason.replaceAll("_", " ")})`);
  if (calculation.proposal_issue === "unsupported_proposal_source")
    return `The AI's range was not accepted because it relied on ${cited.length ? cited.join(", ") : "a source that failed validation"}. ${shortfall}`;
  if (calculation.proposal_issue === "insufficient_proposal_sources")
    return `The AI's range was not accepted because it cited fewer than ${calculation.required_sources} qualifying sources. ${shortfall}`;
  return `The AI's range was not accepted (${(calculation.proposal_issue ?? "").replaceAll("_", " ")}). ${shortfall}`;
}

export function SalaryResearchPanel({ vacancyId, version, dirty, onApplied }: {
  vacancyId: number; version: Configuration; dirty: boolean; onApplied: (record: Vacancy) => void;
}) {
  const base = `/staff/vacancies/${vacancyId}/versions/${version.id}/salary-research`;
  const [items, setItems] = useState<Job[]>([]);
  const [minimum, setMinimum] = useState("0"), [maximum, setMaximum] = useState("2");
  const [currency, setCurrency] = useState(version.salary_currency || "MYR"), [period, setPeriod] = useState("month");
  const [confirmed, setConfirmed] = useState(false);
  const [reviewedFor, setReviewedFor] = useState<number | null>(null), [ackFor, setAckFor] = useState<number | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const [configured, setConfigured] = useState(true);
  const submission = useRef<{ payload: string; key: string } | null>(null);
  const load = useCallback(async () => {
    try { const data = await request<{ items: Job[]; configured: boolean }>(`${base}/jobs`); setItems(data.items); setConfigured(data.configured); setError(""); }
    catch (e) { setError((e as Error).message); }
  }, [base]);
  useEffect(() => {
    const refresh = () => { void load(); };
    window.addEventListener("wehire:workflow-updated", refresh);
    return () => window.removeEventListener("wehire:workflow-updated", refresh);
  }, [load]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load, version.revision]);
  const running = items.some(j => ["queued", "running"].includes(j.status));
  useEffect(() => { if (!running) return; const timer = setInterval(() => void load(), 2500); return () => clearInterval(timer); }, [running, load]);
  const current = items[0];
  const reviewed = Boolean(current && reviewedFor === current.id), ack = Boolean(current && ackFor === current.id);
  const setReviewed = (value: boolean) => setReviewedFor(value ? current?.id ?? null : null);
  const setAck = (value: boolean) => setAckFor(value ? current?.id ?? null : null);
  const result = current?.result, calculation = result?.calculation;
  const dismissed = current?.reviews.some(r => r.action === "dismiss"), applied = current?.reviews.some(r => r.action === "apply");
  const reasonLabels: Record<string, string> = {
    title: "role title", seniority: "seniority", location: "location", employment_type: "employment type",
    work_mode: "work mode", min_experience_years: "minimum experience", salary_reference: "saved salary reference",
  };
  const changed = current?.stale_reasons?.filter(reason => reason !== "expired").map(reason => reasonLabels[reason] ?? "role context");
  const staleMessage = current?.stale_reasons?.includes("expired")
    ? "Salary research expired. Run new research before applying it."
    : changed?.length ? `Salary research inputs changed: ${changed.join(", ")}. Run new research before applying it.`
    : "Salary research inputs changed. Run new research before applying it.";
  const roleMissing = !version.title || !version.seniority || !version.location || !version.employment_type;
  const invalid = !Number.isInteger(Number(minimum)) || !Number.isInteger(Number(maximum)) || minimum === "" || maximum === "" || Number(minimum) < 0 || Number(maximum) > 60 || Number(minimum) > Number(maximum) || !/^[A-Z]{3}$/.test(currency);
  async function generate() {
    setBusy(true); setError("");
    const payload = { revision: version.revision, experience_min: Number(minimum), experience_max: Number(maximum), currency, period,
      public_search_confirmed: true };
    const serialized = JSON.stringify(payload);
    if (!submission.current || submission.current.payload !== serialized) submission.current = { payload: serialized, key: crypto.randomUUID() };
    try {
      const job = await request<Job>(`${base}/jobs`, "POST", payload, { "Idempotency-Key": submission.current.key });
      submission.current = null; setItems(previous => [job, ...previous.filter(item => item.id !== job.id)]); setReviewed(false); setAck(false); await load();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function act(action: "dismiss" | "apply") {
    if (!current) return;
    setBusy(true); setError("");
    try {
      await request(`${base}/jobs/${current.id}/review`, "POST", { action, revision: version.revision, review_confirmed: true, acknowledge_band_conflict: ack });
      if (action === "apply") onApplied(await request<Vacancy>(`/staff/vacancies/${vacancyId}`));
      await load();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <section id="salary-research" aria-label="Market salary research" className={cn(cardClass, "scroll-mt-32 space-y-5 p-5 sm:p-7")}>
    <header><h2 className="flex items-center gap-2 text-xl font-semibold"><Wallet aria-hidden className="size-5" />Market salary research</h2>
      <p className="mt-2 text-sm leading-6 text-slate-500">Tavily finds public salary excerpts; AI proposes a source-supported salary range. The backend validates it and provides a separate median benchmark. Staff review and apply it directly to a draft.</p></header>
    {error && <Alert>{error}</Alert>}
    {!configured && <Alert tone="info">Set TAVILY_API_KEY on the server to enable research. Keep Tavily pay-as-you-go disabled to stay on its free plan.</Alert>}
    {dirty && <Alert tone="info">Save your role changes before researching or reviewing salary.</Alert>}
    {roleMissing && <Alert tone="info">Save the role title, seniority, location and employment type first.</Alert>}
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {([["Min. experience", "Minimum years of experience", minimum, setMinimum], ["Max. experience", "Maximum years of experience", maximum, setMaximum]] as const).map(([label, full, value, set]) =>
        <label key={label} className="text-sm font-medium"><span className="block truncate">{label}</span>
          <span className="relative mt-2 block">
            <input aria-label={full} className={cn(inputClass, "h-11 pr-16")} type="number" min={0} max={60} step={1} value={value} onChange={e => set(e.target.value)} />
            <span aria-hidden className="pointer-events-none absolute right-3.5 top-1/2 -translate-y-1/2 text-sm font-normal text-slate-400">years</span>
          </span>
        </label>)}
      <label className="text-sm font-medium">Research currency<input className={cn(inputClass, "mt-2 h-11")} maxLength={3} value={currency} onChange={e => setCurrency(e.target.value.toUpperCase())} /></label>
      <label className="text-sm font-medium">Pay period<select className={cn(inputClass, "mt-2 h-11")} value={period} onChange={e => setPeriod(e.target.value)}><option value="month">Monthly</option><option value="year">Annual</option></select></label>
    </div>
    <p className="text-xs leading-6 text-slate-500">{version.salary_min!=null&&version.salary_max!=null
      ? version.salary_currency===currency&&version.salary_period===period
        ? `Compare against saved role salary: ${formatSalary(version)}. No second salary entry is needed.`
        : "Saved role salary uses a different currency or pay period; no salary comparison will be made."
      : "No saved role salary range. Research can proceed without a salary comparison."}</p>
    <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} />I confirm the saved role title, seniority, location, employment arrangement and experience range may be used in public web searches. Private project documents and applicant data are excluded.</label>
    <div className="flex flex-wrap gap-3"><button type="button" disabled={busy || running || dirty || !confirmed || invalid || roleMissing || !configured} onClick={() => void generate()} className={buttonClass()}>{busy || running ? <Spinner /> : <Search />}{running ? "Researching salary…" : "Research salary"}</button><button type="button" onClick={() => void load()} className={buttonClass({ variant: "ghost" })}><RefreshCw />Refresh research</button></div>
    {current && <p role="status" aria-live="polite" className="text-sm text-slate-500">{current.status === "queued" ? "Salary research queued. You can continue in other tabs." : current.status === "running" ? "Researching salary. You can continue in other tabs." : current.status === "succeeded" ? applied ? "Salary applied to draft." : dismissed ? "Salary research dismissed." : current.stale ? "Salary research needs updating." : "Salary research ready for review." : "Salary research failed. Review the error below."}</p>}
    {current && <div className="space-y-2 text-sm"><p>Research {current.status}</p>{current.failure_reason && <Alert>{current.failure_reason}</Alert>}
      {current.tool_calls.map(c => <p key={c.id} className="text-slate-500">Search call {c.id}: {c.status} · reported credits: {c.reported_credits ?? "unknown"}{c.error_code ? ` · ${c.error_code.replaceAll("_", " ")}` : ""}</p>)}
      {current.llm_calls?.flatMap(call => (call.validation_errors ?? []).map(e => {
        const cited = e.path?.[1] === "source_ids" && typeof e.path[2] === "number" ? e.path[2] + 1 : null;
        return cited ? `Cited source ${cited} rejected: ${e.type.replaceAll("_", " ")}` : `${e.type.replaceAll("_", " ")}${failureReasonLabel(call.failure_reason) ? ` · ${failureReasonLabel(call.failure_reason)}` : ""}`;
      })).map((text, i) => <p key={i} className="text-amber-700">Model validation: {text}</p>)}
      {current.llm_calls?.filter(call => !call.validation_errors?.length && call.failure_reason).map(call => <p key={call.id} className="text-amber-700">Model call: {failureReasonLabel(call.failure_reason)}</p>)}
    </div>}
    {result && calculation && <div className="space-y-4 rounded-2xl border border-slate-200 p-5">
      <p className="text-xs font-semibold uppercase tracking-wide text-brand-700">{calculation.method === "llm_evidence_based_proposal" ? "AI salary proposal" : "Historical median-based proposal"}</p>
      <h3 className="text-lg font-semibold">{calculation.status === "proposal" ? `${calculation.currency} ${calculation.minimum?.toLocaleString()}–${calculation.maximum?.toLocaleString()} / ${calculation.period}` : "Insufficient comparable base-pay evidence"}</h3>
      <p className="text-sm text-slate-500">Research date: {result.as_of} · {calculation.sample_count} comparable publisher samples · {calculation.required_sources} required</p>
      {calculation.proposal_issue
        ? <Alert tone="warning">{proposalIssueText(calculation)}</Alert>
        : <p className="text-sm leading-6"><SalarySummary text={result.interpretation.summary} /></p>}
      {result.interpretation.proposal&&!calculation.proposal_issue&&<div className="rounded-xl bg-surface p-4"><h4 className="text-sm font-semibold">Why AI proposed this range</h4><p className="mt-2 text-sm leading-6"><SalarySummary text={result.interpretation.proposal.rationale} /></p><p className="mt-2 text-xs text-slate-500">Supporting sources: {result.interpretation.proposal.source_ids.join(", ") || "None"}</p></div>}
      {calculation.benchmark?.minimum!=null&&calculation.benchmark.maximum!=null&&<p className="text-sm text-slate-500">Reference median only: {calculation.currency} {calculation.benchmark.minimum.toLocaleString()}–{calculation.benchmark.maximum.toLocaleString()} / {calculation.period}. This does not replace the AI proposal.</p>}
      {calculation.benchmark_comparison&&<p className="text-xs text-slate-500">AI minus reference median: minimum {calculation.benchmark_comparison.minimum_difference}, maximum {calculation.benchmark_comparison.maximum_difference} {calculation.currency}. Review differences alongside the rationale.</p>}
      {current.stale && !applied && !dismissed && <Alert tone="info">{staleMessage}</Alert>}
      {calculation.salary_reference&&<p className="text-sm text-slate-500">{calculation.salary_reference.basis==="saved_role_salary"?"Saved role salary at research time":"Historical salary reference"}: {calculation.salary_reference.currency} {calculation.salary_reference.minimum.toLocaleString()}–{calculation.salary_reference.maximum.toLocaleString()} / {calculation.salary_reference.period}</p>}
      {calculation.internal_band_conflict && <Alert>Proposed range extends outside the salary reference saved with this research. Review and explicitly acknowledge this conflict.</Alert>}
      <details><summary className="cursor-pointer text-sm font-semibold">Sources, extracted evidence and limitations</summary>
        <ul className="mt-3 space-y-4">{result.sources.map(s => <li key={s.source_id} className="min-w-0 rounded-xl bg-surface p-3 text-sm"><a href={s.url} target="_blank" rel="noopener noreferrer" className="break-words font-medium text-brand-600 underline">{s.title}</a><p className="mt-1 text-xs text-slate-500">{s.source_id} · Published: {s.published_date ?? "unknown"} · Retrieved: {s.retrieved_at}</p><blockquote className="mt-2 whitespace-pre-wrap break-words border-l-2 border-brand-200 pl-3">{s.excerpt}</blockquote>
          {result.interpretation.evidence.filter(e => e.source_id === s.source_id).map((e, i) => <p key={`${e.source_id}-${i}`} className="mt-2">{e.currency} {e.minimum}–{e.maximum}{e.period === "unspecified" ? " (period not stated)" : `/${e.period}`} · {e.basis} · {e.reason}</p>)}
          {calculation.excluded.filter(e => e.source_id === s.source_id).map((e, i) => <p key={`${e.source_id}-${i}`} className="mt-1 text-amber-700">Excluded: {e.reason.replaceAll("_", " ")}</p>)}
        </li>)}</ul>
        <ul className="mt-4 list-disc space-y-1 pl-5 text-sm text-slate-500">{[...result.interpretation.limitations, ...calculation.limitations].map((l, i) => <li key={i}>{l}</li>)}</ul>
        <p className="mt-2 text-xs text-slate-500">AI selects the proposed range from supported evidence. The separate reference benchmark converts month/year periods and takes median endpoints. No FX conversion or automatic experience uplift.</p>
      </details>
      {!applied && !dismissed && <div className="space-y-3 border-t border-slate-200 pt-4">
        <label className="flex items-start gap-2 text-sm"><input className="mt-1" type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} />I reviewed sources, comparability, dates, calculations and limitations.</label>
        {calculation.internal_band_conflict && <label className="flex items-start gap-2 text-sm"><input className="mt-1" type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)} />I acknowledge the salary-reference conflict.</label>}
        <div className="flex flex-wrap gap-2">
          <button disabled={busy || dirty || !reviewed || current.stale || calculation.status !== "proposal" || version.status !== "draft" || (calculation.internal_band_conflict && !ack)} onClick={() => void act("apply")} className={buttonClass()}>Apply salary to draft</button>
          <button disabled={busy || dirty || !reviewed || current.stale} onClick={() => void act("dismiss")} className={buttonClass({ variant: "ghost" })}>Dismiss</button></div>
        {version.status !== "draft" && <p className="text-xs text-slate-500">Approved configurations are immutable. Advertised pay can only be applied to a draft.</p>}
      </div>}
      {!!current.reviews.length && <ul className="space-y-1 text-sm">{current.reviews.map(r => <li key={r.action}>{r.action} · {r.created_at}{r.reason ? ` · ${r.reason}` : ""}</li>)}</ul>}
    </div>}
  </section>;
}
