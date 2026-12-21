"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, Check, ClipboardList, History, RefreshCw, Save } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { formatDateTime } from "@/lib/datetime";
import { Alert, Spinner } from "@/components/ui/feedback";
import { Dialog } from "@/components/ui/dialog";
import { useLeaveGuard } from "@/lib/use-leave-guard";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";

type Answer = "yes" | "no" | "need_to_discuss";
type Question = { question_id: number; rule_id: number; question: string; position: number; combination: "all" | "any" };
type View = { application_id: number; configuration_id: number | null; questionnaire_id: number | null; previous_submission_id: number | null; role_title: string | null; role_context: { location: string; employment_type: string; jd: string } | null; requires_configuration_confirmation: boolean; can_confirm_configuration: boolean; requirements_changed: boolean; can_answer: boolean; no_mandatory_rules: boolean; blocked_rule_count: number; questions: Question[]; answers: { question_id: number; answer: Answer; note?: string | null }[]; notice: string };
type HistoryRow = { id: number; sequence: number; created_at: string; answers: { question_id: number; answer: Answer; note?: string | null }[] };
/** A note explains a No or Need to discuss answer for HR ("I can start on 15 April"); Yes needs none. */
const NOTED: Answer[] = ["no", "need_to_discuss"];
const NOTE_LIMIT = 1000;
const options: { value: Answer; label: string }[] = [{ value: "yes", label: "Yes" }, { value: "no", label: "No" }, { value: "need_to_discuss", label: "Need to discuss" }];

/** Candidate answers to the published mandatory questions. Every question must be answered and saved before the candidate can leave the page. */
export function MandatoryAnswers({ applicationId, onPendingChange, onSubmitted }: {
  applicationId: number; onPendingChange?: (pending: boolean) => void; onSubmitted?: (applicationId: number) => void;
}) {
  const base = `/applications/${applicationId}`;
  const [data, setData] = useState<View | null>(null);
  const [draft, setDraft] = useState<Record<number, Answer>>({});
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [history, setHistory] = useState<HistoryRow[] | null>(null);
  const [attempted, setAttempted] = useState(false);
  const [showSavedNotice, setShowSavedNotice] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const mounted = useRef(false);
  const pending = useRef<{ body: string; key: string } | null>(null);
  function accept(value: View) {
    setData(value); setDraft(Object.fromEntries(value.answers.map(item => [item.question_id, item.answer])));
    setNotes(Object.fromEntries(value.answers.filter(item => item.note).map(item => [item.question_id, item.note!])));
  }
  // The note sent with an answer: only for No / Need to discuss, trimmed, and left out when empty.
  const noteFor = (id: number) => NOTED.includes(draft[id]) ? (notes[id] ?? "").trim() || null : null;
  const load = useCallback(async () => {
    try { const value = await request<View>(`${base}/mandatory-questions`); if (mounted.current) { accept(value); setError(""); } }
    catch (e) { if (mounted.current) { setData(null); setDraft({}); setNotes({}); setError((e as Error).message); } }
  }, [base]);
  useEffect(() => { mounted.current = true; const timer = setTimeout(() => void load(), 0); return () => { mounted.current = false; clearTimeout(timer); }; }, [load]);
  useEffect(() => {
    if (!showSavedNotice) return;
    const timer = setTimeout(() => setShowSavedNotice(false), 5000);
    return () => clearTimeout(timer);
  }, [showSavedNotice]);
  async function confirm() {
    if (!data?.configuration_id) return;
    setBusy(true); setError("");
    try { const value = await request<View>(`${base}/mandatory-context`, "POST", { configuration_id: data.configuration_id, confirmed: true }); if (mounted.current) { accept(value); onSubmitted?.(applicationId); } }
    catch (e) { if (mounted.current) setError((e as Error).message); }
    finally { if (mounted.current) setBusy(false); }
  }
  const questions = data?.questions ?? [];
  const answerable = Boolean(data?.can_answer && data.questionnaire_id && questions.length);
  const saved = Object.fromEntries((data?.answers ?? []).map(item => [item.question_id, item.answer]));
  const savedNotes = Object.fromEntries((data?.answers ?? []).map(item => [item.question_id, item.note ?? null]));
  const answered = questions.filter(item => draft[item.question_id]).length;
  const unanswered = questions.filter(item => !draft[item.question_id]);
  const unsaved = questions.some(item => draft[item.question_id] !== saved[item.question_id] || noteFor(item.question_id) !== (savedNotes[item.question_id] ?? null));
  const savedComplete = questions.every(item => saved[item.question_id]);
  // Unconfirmed requirements also count: the questions only appear after confirming.
  const mustStay = Boolean(data && ((data.requires_configuration_confirmation && data.can_confirm_configuration) || (answerable && (!savedComplete || unsaved))));
  useLeaveGuard(mustStay, () => setLeaving(true));
  useEffect(() => { onPendingChange?.(mustStay); }, [mustStay, onPendingChange]);
  useEffect(() => () => onPendingChange?.(false), [onPendingChange]);
  function focusFirstOpen() {
    const target = data?.requires_configuration_confirmation ? "mandatory-confirm" : unanswered[0] ? `question-${unanswered[0].question_id}` : "mandatory-save";
    const element = document.getElementById(target);
    element?.scrollIntoView({ behavior: "smooth", block: "center" });
    element?.querySelector<HTMLElement>("input, button")?.focus({ preventScroll: true });
    if (element instanceof HTMLButtonElement) element.focus({ preventScroll: true });
  }
  async function save() {
    if (!data?.can_answer) return;
    if (unanswered.length) {
      setAttempted(true);
      setError(`Please answer all ${questions.length} questions. ${unanswered.length} still ${unanswered.length === 1 ? "needs" : "need"} an answer.`);
      focusFirstOpen(); return;
    }
    const body = { configuration_id: data.configuration_id, questionnaire_id: data.questionnaire_id, previous_submission_id: data.previous_submission_id, answers: data.questions.filter(item => draft[item.question_id]).map(item => {
      const note = noteFor(item.question_id);
      return { question_id: item.question_id, answer: draft[item.question_id], ...(note ? { note } : {}) };
    }) };
    const serialized = JSON.stringify(body);
    if (pending.current?.body !== serialized) pending.current = { body: serialized, key: crypto.randomUUID() };
    setBusy(true); setError("");
    try { const value = await request<View>(`${base}/mandatory-answers`, "POST", body, { "Idempotency-Key": pending.current.key }); if (mounted.current) { accept(value); pending.current = null; setHistory(null); setAttempted(false); setShowSavedNotice(true); onSubmitted?.(applicationId); } }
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
    <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-semibold uppercase tracking-wider text-brand-600">Your application · Requirements</p><h2 className="mt-2 text-2xl font-semibold">A few confirmations</h2><p className="mt-2 max-w-xl text-sm leading-6 text-slate-500">Answer every question honestly for this role, then save. Your application cannot be processed until all questions are answered. Submitted answers are final.</p></div><button type="button" disabled={busy} onClick={() => void load()} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Reload saved answers</button></div>
    {error && <Alert className="mt-4">{error}</Alert>}
    {!data && !error && <p role="status" className="mt-5 flex items-center gap-2"><Spinner />Loading questions…</p>}
    {data && <div className="mt-5 space-y-5">
      <p className="text-sm text-slate-500">{data.role_title} · Requirements {data.configuration_id ?? "unavailable"}</p>
      {data.requirements_changed && <Alert tone="info">This vacancy has newer requirements. Your application keeps the requirements you previously confirmed; answers are not copied to a different set.</Alert>}
      {data.requires_configuration_confirmation ? <div className="rounded-2xl bg-brand-50/60 p-5"><h3 className="font-semibold">Confirm your application requirements</h3><p className="mt-2 text-sm leading-6 text-slate-500">Your existing application has not confirmed a requirements set yet. This selection will stay linked to your application.</p>{data.role_context && <div className="mt-3 space-y-2 text-sm"><p>{data.role_context.employment_type.replaceAll("_", " ")} · {data.role_context.location}</p><details><summary className="cursor-pointer font-medium">View role details</summary><p className="mt-2 whitespace-pre-wrap leading-6">{data.role_context.jd}</p></details></div>}<button id="mandatory-confirm" type="button" disabled={busy || !data.can_confirm_configuration} onClick={() => void confirm()} className={buttonClass({ className: "mt-4" })}><ClipboardList aria-hidden />Confirm these requirements</button>{!data.can_confirm_configuration && <p className="mt-3 text-sm text-slate-500">Requirements are currently unavailable. Contact recruitment for assistance.</p>}</div> : data.no_mandatory_rules ? <Alert tone="info">No mandatory questions for these requirements.</Alert> : !data.questionnaire_id ? <Alert tone="info">HR has not published questions for these application requirements yet. Your resume can still be submitted independently.</Alert> : <>
        {data.blocked_rule_count > 0 && <Alert tone="info">Some requirements need manual HR review. Answer the available questions below.</Alert>}
        {showSavedNotice && <Alert tone="warning">Answers saved. Submitted answers are final.</Alert>}
        <form noValidate onSubmit={event => { event.preventDefault(); void save(); }} className="space-y-4">
          {answerable && <div className="flex flex-wrap items-center gap-3 text-sm">
            <div role="progressbar" aria-label="Questions answered" aria-valuemin={0} aria-valuemax={questions.length} aria-valuenow={answered} className="h-1.5 w-40 overflow-hidden rounded-full bg-slate-100 dark:bg-white/10"><div className="h-full rounded-full bg-brand-600 transition-[width] duration-300" style={{ width: `${answered / questions.length * 100}%` }} /></div>
            <span className="tabular-nums text-slate-500"><span className="font-semibold text-slate-800">{answered}</span> of {questions.length} answered · all required</span>
          </div>}
          {/* A floated legend sits inside the card instead of on its border, and stays the group's accessible name. */}
          {data.questions.map((item, index) => <fieldset key={item.question_id} id={`question-${item.question_id}`} aria-required="true" aria-invalid={attempted && !draft[item.question_id] ? true : undefined} disabled={busy || !data.can_answer} className={cn("min-w-0 scroll-mt-24 rounded-2xl border p-5 transition-colors sm:p-6", draft[item.question_id] ? "border-brand-200 bg-brand-50/40" : attempted ? "border-red-300 bg-red-50/40 dark:border-red-400/40 dark:bg-red-400/5" : "border-slate-200/70 bg-white/40")}>
            <legend className="float-left flex w-full items-start gap-3">
              <span aria-hidden className={cn("mt-0.5 grid size-7 shrink-0 place-items-center rounded-full text-xs font-semibold transition-colors", draft[item.question_id] ? "bg-brand-600 text-white" : "bg-brand-100 text-brand-700")}>{draft[item.question_id] ? <Check className="size-3.5" /> : index + 1}</span>
              <span className="min-w-0 text-base font-semibold leading-7 text-slate-900">{item.question}<span aria-hidden className="ml-1 text-red-500">*</span></span>
            </legend>
            <div className="clear-left pt-3 sm:pl-10">
              <p className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-xs text-slate-600">{item.combination === "all" ? "All conditions for this requirement are needed" : "Any one condition for this requirement is sufficient"} · Condition {item.position}</p>
              <div className="mt-4 flex flex-wrap gap-2">{options.map(option => <label key={option.value} className={cn("relative inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-4 py-2.5 text-sm transition focus-within:ring-2 focus-within:ring-brand-400", draft[item.question_id] === option.value ? "border-brand-500 bg-brand-50 font-semibold text-brand-700" : "border-slate-200 bg-surface text-slate-600 hover:border-brand-200 hover:text-slate-900")}><input type="radio" className="sr-only" name={`question-${item.question_id}`} value={option.value} checked={draft[item.question_id] === option.value} onChange={() => setDraft(value => ({ ...value, [item.question_id]: option.value }))} />{draft[item.question_id] === option.value && <Check aria-hidden className="size-3.5" />}{option.label}</label>)}</div>
              {NOTED.includes(draft[item.question_id]) && <div className="mt-4">
                <label htmlFor={`note-${item.question_id}`} className="flex items-baseline justify-between gap-3 text-sm font-medium text-slate-700">
                  <span>Add a note for HR <span className="font-normal text-slate-500">(optional)</span></span>
                  <span className="text-xs font-normal tabular-nums text-slate-400">{(notes[item.question_id] ?? "").length}/{NOTE_LIMIT}</span>
                </label>
                <textarea id={`note-${item.question_id}`} rows={2} maxLength={NOTE_LIMIT} value={notes[item.question_id] ?? ""}
                  onChange={event => { const text = event.target.value; setNotes(value => ({ ...value, [item.question_id]: text })); }}
                  placeholder={draft[item.question_id] === "no" ? "For example: I can start on 15 April, after my notice period." : "What would you like to discuss with HR?"}
                  className="mt-2 w-full resize-y rounded-2xl border border-slate-200 bg-surface px-4 py-3 text-sm leading-6 text-slate-800 outline-none transition placeholder:text-slate-400 focus:border-brand-300 focus:ring-2 focus:ring-brand-200 disabled:opacity-60 dark:border-white/10 dark:focus:ring-brand-500/30" />
              </div>}
              {attempted && !draft[item.question_id] && <p className="mt-3 flex items-center gap-1.5 text-xs font-medium text-red-600 dark:text-red-300"><AlertCircle aria-hidden className="size-3.5" />An answer is required</p>}
            </div>
          </fieldset>)}
          {data.questions.length > 0 && <><p className="text-xs leading-6 text-slate-500">{data.notice}</p><div className="flex flex-wrap items-center gap-3"><button id="mandatory-save" type="submit" disabled={busy || !data.can_answer} className={buttonClass()}>{busy ? <Spinner /> : <Save aria-hidden />}Save answers</button>{answerable && mustStay && <span className="text-xs text-slate-500">{unanswered.length ? `${unanswered.length} ${unanswered.length === 1 ? "question" : "questions"} left` : "Not saved yet"}</span>}</div></>}
        </form>
      </>}
      <button type="button" disabled={busy} onClick={() => void showHistory()} className={buttonClass({ variant: "ghost", size: "sm" })}><History aria-hidden />View answer history</button>
      {history && <div className="space-y-3">{history.length ? history.map(row => <details key={row.id} className="rounded-xl border border-slate-200/70 p-4"><summary className="cursor-pointer text-sm font-medium">Submission {row.sequence} · {formatDateTime(row.created_at)} · {row.answers.length} answers</summary><ul className="mt-3 space-y-2 text-sm text-slate-500">{row.answers.map(item => <li key={item.question_id}>Question {item.question_id}: {options.find(option => option.value === item.answer)?.label}{item.note && <span className="block pl-4 text-slate-600">Note: {item.note}</span>}</li>)}</ul></details>) : <p className="text-sm text-slate-500">No saved answers yet.</p>}</div>}
    </div>}
    <Dialog open={leaving} onClose={() => setLeaving(false)} size="sm" icon={<ClipboardList />} title="Please finish your mandatory questions"
      description={data?.requires_configuration_confirmation ? "Confirm your application requirements and answer the questions before leaving. Your application cannot be processed without them."
        : unanswered.length ? `${unanswered.length} of ${questions.length} ${questions.length === 1 ? "question still needs" : "questions still need"} an answer. Your application cannot be processed until every question is answered and saved.`
        : "Your answers are not saved yet. Save them before leaving so your application can be processed."}>
      <button type="button" autoFocus onClick={() => { setLeaving(false); setTimeout(focusFirstOpen, 200); }} className={buttonClass({ className: "w-full" })}>{unanswered.length || data?.requires_configuration_confirmation ? "Answer now" : "Review and save"}</button>
    </Dialog>
  </section>;
}
