"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, ClipboardList, History, RefreshCw, Save } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { Alert, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";

type Answer = "yes" | "no" | "need_to_discuss";
type Question = { question_id: number; rule_id: number; question: string; position: number; combination: "all" | "any" };
type View = { application_id: number; configuration_id: number | null; questionnaire_id: number | null; previous_submission_id: number | null; role_title: string | null; role_context: { location: string; employment_type: string; jd: string } | null; requires_configuration_confirmation: boolean; can_confirm_configuration: boolean; requirements_changed: boolean; can_answer: boolean; no_mandatory_rules: boolean; blocked_rule_count: number; questions: Question[]; answers: { question_id: number; answer: Answer }[]; notice: string };
type HistoryRow = { id: number; sequence: number; created_at: string; answers: { question_id: number; answer: Answer }[] };
const options: { value: Answer; label: string }[] = [{ value: "yes", label: "Yes" }, { value: "no", label: "No" }, { value: "need_to_discuss", label: "Need to discuss" }];

export function MandatoryAnswers({ applicationId }: { applicationId: number }) {
  const base = `/applications/${applicationId}`;
  const [data, setData] = useState<View | null>(null);
  const [draft, setDraft] = useState<Record<number, Answer>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<HistoryRow[] | null>(null);
  const mounted = useRef(false);
  const pending = useRef<{ body: string; key: string } | null>(null);
  function accept(value: View) { setData(value); setDraft(Object.fromEntries(value.answers.map(item => [item.question_id, item.answer]))); }
  const load = useCallback(async () => {
    try { const value = await request<View>(`${base}/mandatory-questions`); if (mounted.current) { accept(value); setError(""); } }
    catch (e) { if (mounted.current) { setData(null); setDraft({}); setError((e as Error).message); } }
  }, [base]);
  useEffect(() => { mounted.current = true; const timer = setTimeout(() => void load(), 0); return () => { mounted.current = false; clearTimeout(timer); }; }, [load]);
  async function confirm() {
    if (!data?.configuration_id) return;
    setBusy(true); setError("");
    try { const value = await request<View>(`${base}/mandatory-context`, "POST", { configuration_id: data.configuration_id, confirmed: true }); if (mounted.current) { accept(value); setNotice("Application requirements confirmed."); } }
    catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { if (mounted.current) setBusy(false); }
  }
  async function save() {
    if (!data?.can_answer) return;
    const body = { configuration_id: data.configuration_id, questionnaire_id: data.questionnaire_id, previous_submission_id: data.previous_submission_id, answers: data.questions.filter(item => draft[item.question_id]).map(item => ({ question_id: item.question_id, answer: draft[item.question_id] })) };
    const serialized = JSON.stringify(body);
    if (pending.current?.body !== serialized) pending.current = { body: serialized, key: crypto.randomUUID() };
    setBusy(true); setError(""); setNotice("");
    try { const value = await request<View>(`${base}/mandatory-answers`, "POST", body, { "Idempotency-Key": pending.current.key }); if (mounted.current) { accept(value); pending.current = null; setHistory(null); setNotice("Your answers are saved. Earlier responses remain in your history."); } }
    catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { if (mounted.current) setBusy(false); }
  }
  async function showHistory() {
    setBusy(true);
    try { const value = await request<{ items: HistoryRow[] }>(`${base}/mandatory-answers/history`); if (mounted.current) setHistory(value.items); }
    catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { if (mounted.current) setBusy(false); }
  }
  return <section id="mandatory-questions" aria-label="Mandatory-rule answers" className={cn(cardClass, "mt-6 min-w-0 p-5 sm:p-7")}>
    <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-wider text-brand-600">Your application · Requirements</p><h2 className="mt-2 text-2xl font-semibold">A few confirmations</h2><p className="mt-2 max-w-xl text-sm leading-6 text-slate-500">Answer honestly for this role. You can upload your resume independently and update your answers later.</p></div><button type="button" disabled={busy} onClick={() => void load()} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Reload saved answers</button></div>
    {error && <Alert className="mt-4">{error}</Alert>}{notice && <Alert tone="success" className="mt-4"><Check aria-hidden className="mr-2 inline size-4" />{notice}</Alert>}
    {!data && !error && <p role="status" className="mt-5 flex items-center gap-2"><Spinner />Loading questions…</p>}
    {data && <div className="mt-5 space-y-5">
      <p className="text-sm text-slate-500">{data.role_title} · Requirements #{data.configuration_id ?? "unavailable"}</p>
      {data.requirements_changed && <Alert tone="info">This vacancy has newer requirements. Your application keeps the requirements you previously confirmed; answers are not copied to a different set.</Alert>}
      {data.requires_configuration_confirmation ? <div className="rounded-2xl bg-brand-50/60 p-5"><h3 className="font-semibold">Confirm your application requirements</h3><p className="mt-2 text-sm leading-6 text-slate-500">Your existing application has not confirmed a requirements set yet. This selection will stay linked to your application.</p>{data.role_context && <div className="mt-3 space-y-2 text-sm"><p>{data.role_context.employment_type.replaceAll("_", " ")} · {data.role_context.location}</p><details><summary className="cursor-pointer font-medium">View role details</summary><p className="mt-2 whitespace-pre-wrap leading-6">{data.role_context.jd}</p></details></div>}<button type="button" disabled={busy || !data.can_confirm_configuration} onClick={() => void confirm()} className={buttonClass({ className: "mt-4" })}><ClipboardList aria-hidden />Confirm these requirements</button>{!data.can_confirm_configuration && <p className="mt-3 text-sm text-slate-500">Requirements are currently unavailable. Contact recruitment for assistance.</p>}</div> : data.no_mandatory_rules ? <Alert tone="info">No mandatory questions for these requirements.</Alert> : !data.questionnaire_id ? <Alert tone="info">HR has not published questions for these application requirements yet. Your resume can still be submitted independently.</Alert> : <>
        {data.blocked_rule_count > 0 && <Alert tone="info">Some requirements need manual HR review. Answer the available questions below.</Alert>}
        {!data.can_answer && <Alert tone="warning">These questions are currently read-only. Contact recruitment if you need to update your confirmations.</Alert>}
        <form onSubmit={event => { event.preventDefault(); void save(); }} className="space-y-4">
          {data.questions.map(item => <fieldset key={item.question_id} disabled={busy || !data.can_answer} className="min-w-0 rounded-2xl border border-slate-200/70 bg-white/40 p-5"><legend className="max-w-full px-1 text-base font-semibold leading-7">{item.question}</legend><p className="mb-3 text-xs text-slate-500">{item.combination === "all" ? "All conditions for this requirement are needed" : "Any one condition for this requirement is sufficient"} · Condition {item.position}</p><div className="flex flex-wrap gap-2">{options.map(option => <label key={option.value} className={cn("relative cursor-pointer rounded-full border px-4 py-2.5 text-sm transition focus-within:ring-2 focus-within:ring-brand-400", draft[item.question_id] === option.value ? "border-brand-500 bg-brand-50 font-semibold text-brand-700" : "border-slate-200 text-slate-600")}><input type="radio" className="sr-only" name={`question-${item.question_id}`} value={option.value} checked={draft[item.question_id] === option.value} onChange={() => setDraft(value => ({ ...value, [item.question_id]: option.value }))} />{option.label}</label>)}</div><button type="button" disabled={busy || !data.can_answer || !draft[item.question_id]} onClick={() => setDraft(value => { const next = { ...value }; delete next[item.question_id]; return next; })} className="mt-3 text-xs text-slate-500 underline">Clear answer</button></fieldset>)}
          {data.questions.length > 0 && <><p className="text-xs leading-6 text-slate-500">{data.notice}</p><button type="submit" disabled={busy || !data.can_answer} className={buttonClass()}>{busy ? <Spinner /> : <Save aria-hidden />}Save answers</button></>}
        </form>
      </>}
      <button type="button" disabled={busy} onClick={() => void showHistory()} className={buttonClass({ variant: "ghost", size: "sm" })}><History aria-hidden />View answer history</button>
      {history && <div className="space-y-3">{history.length ? history.map(row => <details key={row.id} className="rounded-xl border border-slate-200/70 p-4"><summary className="cursor-pointer text-sm font-medium">Submission {row.sequence} · {row.created_at} MYT · {row.answers.length} answers</summary><ul className="mt-3 space-y-2 text-sm text-slate-500">{row.answers.map(item => <li key={item.question_id}>Question #{item.question_id}: {options.find(option => option.value === item.answer)?.label}</li>)}</ul></details>) : <p className="text-sm text-slate-500">No saved answers yet.</p>}</div>}
    </div>}
  </section>;
}
