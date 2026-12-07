"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, ClipboardList, RefreshCw, Send, ShieldCheck } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { formatDateTime } from "@/lib/datetime";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";

type Item = { id: number; rule_id: number; kind: "question" | "review_flag"; question: string | null; review_reason: string | null; position: number; combination: "all" | "any" | null };
type Questionnaire = { id: number; status: "draft" | "published"; stale: boolean; stale_at_completion: boolean; published_by: number | null; published_at: string | null; created_at: string; items: Item[] };
type Job = { id: number; status: string; failure_reason: string | null; stale: boolean; llm_usage?: { reported_totals: { total_tokens: number | null } } };
type Overview = { configuration_id: number; source_active: boolean; generation_available: boolean; can_publish: boolean; published_id: number | null; rules: { rule_id: number; name: string; requirement: string }[]; questionnaires: Questionnaire[]; jobs: Job[] };

export function QuestionnairePanel({ vacancyId, configurationId }: { vacancyId: number; configurationId: number }) {
  const base = `/staff/vacancies/${vacancyId}/versions/${configurationId}`;
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [instruction, setInstruction] = useState("");
  const [reviewed, setReviewed] = useState(false);
  const [busy, setBusy] = useState(false);
  const mounted = useRef(false);
  const pending = useRef<{ fingerprint: string; key: string } | null>(null);
  const load = useCallback(async () => {
    try {
      const result = await request<Overview>(`${base}/questionnaires`);
      if (mounted.current) { setData(result); setSelectedId(previous => result.questionnaires.some(item => item.id === previous) ? previous : result.questionnaires[0]?.id ?? null); setError(""); }
    } catch (e) { if (mounted.current) { setData(null); setError(e instanceof Error ? e.message : "Unable to load questionnaires."); } }
  }, [base]);
  useEffect(() => {
    const refresh = () => { void load(); };
    window.addEventListener("wehire:workflow-updated", refresh);
    return () => window.removeEventListener("wehire:workflow-updated", refresh);
  }, [load]);
  useEffect(() => { mounted.current = true; const timer = setTimeout(() => void load(), 0); return () => { mounted.current = false; clearTimeout(timer); }; }, [load]);
  const running = Boolean(data?.jobs.some(job => ["queued", "running"].includes(job.status)));
  useEffect(() => { if (!running) return; const timer = setInterval(() => void load(), 2500); return () => clearInterval(timer); }, [load, running]);
  const selected = data?.questionnaires.find(item => item.id === selectedId) ?? data?.questionnaires[0];
  const available = Boolean(data?.source_active && data.generation_available && data.rules.length && !data.published_id);
  async function generate(revision = false) {
    const body = revision ? { parent_questionnaire_id: selected?.id, instruction: instruction.trim() } : {};
    const fingerprint = JSON.stringify(body);
    if (pending.current?.fingerprint !== fingerprint) pending.current = { fingerprint, key: crypto.randomUUID() };
    setBusy(true); setError(""); setNotice("");
    try {
      await request(`${base}/questionnaire-jobs`, "POST", body, { "Idempotency-Key": pending.current.key });
      pending.current = null; setSelectedId(null); setReviewed(false); setInstruction(""); setNotice("Request received. Review saved drafts below after processing finishes."); await load();
    } catch (e) { setError(e instanceof Error ? e.message : "Unable to queue generation."); }
    finally { if (mounted.current) setBusy(false); }
  }
  async function publish() {
    if (!selected || !reviewed) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await request<Overview>(`${base}/questionnaires/${selected.id}/publish`, "POST", { review_confirmed: true });
      if (mounted.current) { setData(result); setReviewed(false); setNotice("Questionnaire published. Its questions and review flags are now immutable."); }
    } catch (e) { setError(e instanceof Error ? e.message : "Publication failed."); }
    finally { if (mounted.current) setBusy(false); }
  }
  return <div className="space-y-5">
    <section className={cn(cardClass, "p-5 sm:p-7")}>
      <div className="flex flex-wrap items-start justify-between gap-4"><div><p className="text-xs font-semibold uppercase tracking-wider text-brand-600">Mandatory requirements</p><h2 className="mt-2 text-2xl font-semibold">Prepare candidate questions</h2><p className="mt-3 max-w-xl text-sm leading-6 text-slate-500">Split each approved rule into clear condition questions. Review the wording and whether all or any conditions are required before publication.</p></div><button disabled={!available || busy || running} onClick={() => void generate()} className={buttonClass()}>{busy || running ? <Spinner /> : <ClipboardList aria-hidden />}Regenerate questions</button></div>
      <div className="mt-4 flex flex-wrap items-center gap-3"><button disabled={busy} onClick={() => void load()} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Refresh</button>{running && <span role="status" className="text-sm text-brand-600">Processing in background…</span>}</div>
      {error && <Alert className="mt-4">{error}</Alert>}{notice && <Alert tone="success" className="mt-4">{notice}</Alert>}
      {!data && !error && <div role="status" className="mt-5 flex items-center gap-2"><Spinner />Loading questionnaires…</div>}
      {data && <div className="mt-4 space-y-3">{!data.source_active && <Alert tone="info">This configuration is not the active approved version. Its questionnaire history is read-only.</Alert>}{!data.rules.length && <Alert tone="info">No mandatory rules. A questionnaire is not required.</Alert>}{!data.generation_available && <Alert>Configure the server-side model before generating questions.</Alert>}{data.published_id && <Alert tone="success">Questionnaire #{data.published_id} is published. Changes require a new approved vacancy configuration.</Alert>}<p className="text-xs leading-5 text-slate-500">Candidates answer published questions through resume submission. Assigned HR or hiring managers review their reported confirmations separately; publication does not contact candidates or start follow-up conversations.</p></div>}
    </section>
    {data && data.questionnaires.length > 0 && <section className={cn(cardClass, "space-y-5 p-5 sm:p-7")}>
      <div><h2 className="text-2xl font-semibold">Questionnaire review</h2><label className="mt-4 block text-sm font-medium">Saved draft / publication<select aria-label="Saved questionnaire" value={selected?.id ?? ""} onChange={e => { setSelectedId(Number(e.target.value)); setReviewed(false); setInstruction(""); }} className={cn(inputClass, "mt-2 h-12")} >{data.questionnaires.map(item => <option key={item.id} value={item.id}>#{item.id} · {item.status} · {formatDateTime(item.created_at)}{item.stale ? " · stale" : ""}</option>)}</select></label></div>
      {selected && <><div className="flex flex-wrap items-center gap-3"><Badge tone={selected.status === "published" ? "success" : "warning"}>{selected.status}</Badge><span className="text-sm text-slate-500">{new Set(selected.items.map(item => item.rule_id)).size} rules · {selected.items.filter(item => item.kind === "question").length} questions · {selected.items.filter(item => item.kind === "review_flag").length} review flags</span>{selected.stale && <Badge tone="warning">Stale source</Badge>}</div>
      <div className="space-y-4">{selected.items.map(item => { const rule = data.rules.find(rule => rule.rule_id === item.rule_id); return <article key={item.id} className={cn("rounded-2xl border p-5", item.kind === "review_flag" ? "border-amber-200 bg-amber-50/50" : "border-slate-200/70 bg-white/40")}><p className="text-xs font-semibold text-slate-500">Rule #{item.rule_id} · {rule?.name ?? "Mandatory rule"}</p><p className="mt-2 text-sm leading-6 text-slate-500">{rule?.requirement}</p>{item.kind === "review_flag" ? <><Badge tone="warning">Manual review required</Badge><p className="mt-3 text-base leading-7">{item.review_reason}</p><p className="mt-2 text-xs text-slate-500">No candidate question. This rule remains unresolved for manual review.</p></> : <><div className="mt-3 flex flex-wrap items-center gap-2"><Badge tone="brand">{item.combination === "any" ? "Any condition may satisfy this rule" : "All conditions required for this rule"}</Badge><span className="text-xs text-slate-500">Condition {item.position} of {selected.items.filter(other => other.rule_id === item.rule_id && other.kind === "question").length} · Question #{item.id}</span></div><h3 className="mt-4 text-lg font-semibold leading-7">{item.question}</h3><div className="mt-4 flex flex-wrap gap-2" aria-label="Candidate options, preview only">{["Yes", "No", "Need to discuss"].map(answer => <span key={answer} className="rounded-full border border-slate-200 px-4 py-2 text-sm text-slate-500">{answer}</span>)}</div><p className="mt-2 text-xs text-slate-400">Answer preview only</p></>}</article>; })}</div>
      {selected.status === "published" ? <p className="flex items-center gap-2 text-sm text-emerald-700"><Check aria-hidden className="size-4" />Published by user #{selected.published_by} · {formatDateTime(selected.published_at)}</p> : <>
        <div className="border-t border-slate-200/70 pt-5"><label className="block text-sm font-medium">Request a revision<textarea aria-label="Revision instruction" value={instruction} maxLength={4000} rows={3} onChange={e => setInstruction(e.target.value)} placeholder="For example: use simpler wording while preserving each rule." className={cn(autoTextareaClass, "mt-2")} /></label><button disabled={!available || busy || running || selected.stale || !instruction.trim()} onClick={() => void generate(true)} className={buttonClass({ variant: "secondary", className: "mt-3" })}><Send aria-hidden />Create revised draft</button></div>
        <div className="rounded-2xl bg-slate-50/70 p-5"><h3 className="font-semibold">Questionnaire approval</h3><p className="mt-2 text-sm leading-6 text-slate-500">Check that every question is neutral, expresses one positive condition, and Yes confirms that individual condition. Check that all required conditions are covered and that the All / Any policy matches the original rule. Review flags stay unresolved for manual handling.</p>{data.can_publish ? <><label className="mt-4 flex items-start gap-3 text-sm leading-6"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} disabled={busy || selected.stale || Boolean(data.published_id) || !data.source_active} className="mt-1 size-4 shrink-0" />I have reviewed all questions, All / Any policies and flags and approve this immutable questionnaire.</label><button disabled={!reviewed || busy || selected.stale || Boolean(data.published_id) || !data.source_active} onClick={() => void publish()} className={buttonClass({ className: "mt-4" })}><ShieldCheck aria-hidden />Approve and publish</button></> : <p className="mt-4 text-sm text-slate-500">An assigned HR or hiring manager must approve publication.</p>}</div>
      </>}</>}
    </section>}
    {data && !data.questionnaires.length && !running && <div className={cn(cardClass, "p-8 text-center text-slate-500")}>No saved questionnaire yet.</div>}
    {Boolean(data?.jobs.length) && <section className={cn(cardClass, "p-5 sm:p-7")}><h2 className="text-lg font-semibold">Generation history</h2><div className="mt-4 space-y-3">{data?.jobs.map(job => <div key={job.id} className="rounded-xl border border-slate-200/70 p-4"><div className="flex flex-wrap justify-between gap-2"><p className="text-sm font-medium">Request #{job.id} · {job.status}{job.stale ? " · stale" : ""}</p><p className="text-xs text-slate-500">Reported tokens: {job.llm_usage?.reported_totals.total_tokens ?? "not reported"}</p></div>{job.failure_reason && <p className="mt-2 text-sm text-red-700">{job.failure_reason}</p>}</div>)}</div></section>}
  </div>;
}
