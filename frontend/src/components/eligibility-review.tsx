"use client";

import { useCallback, useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { formatDateTime } from "@/lib/datetime";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { buttonClass, cn } from "@/components/ui/styles";

type State = "met" | "not_met" | "unknown";
type Rule = { rule_id: number; name: string; requirement: string; state: State; reason: string; combination: string | null; questions: { question_id: number; question: string; position: number; answer: string | null; condition_state: State }[] };
type Evaluation = { state: State | "no_mandatory_checks"; notice: string; rules: Rule[]; counts: Record<State, number>; context_reason?: string };
type History = { id: number; sequence: number; created_at: string; answers: { question_id: number; answer: string }[]; evaluation_at_submission: Evaluation };
type View = { configuration_id: number | null; questionnaire_id: number | null; requirements_changed: boolean; resume_configuration_mismatch: boolean; current: Evaluation; history: { items: History[] } };
const tone = { met: "success", not_met: "warning", unknown: "neutral" } as const;
const labels = { yes: "Yes", no: "No", need_to_discuss: "Need to discuss" };
const reasons: Record<string, string> = { configuration_mismatch: "The application, answers or resume configuration do not match. Manual review is required.", configuration_unavailable: "The approved requirements are unavailable or inactive.", unpublished_questionnaire: "HR has not published this configuration's questionnaire.", manual_review_required: "This requirement has a review flag and remains unresolved.", missing_question: "No published question covers this requirement.", invalid_question_group: "Question coverage or All/Any policy needs review.", condition_declined: "At least one required condition was answered No.", alternative_confirmed: "At least one accepted alternative was answered Yes.", all_conditions_confirmed: "Every required condition was answered Yes.", all_alternatives_declined: "Every accepted alternative was answered No.", needs_discussion: "The candidate selected Need to discuss; HR review is required.", unanswered: "At least one unresolved condition has no answer." };

/** embedded: shown inside the review's eligibility section, which already has its own heading and summary. */
export function EligibilityReview({ applicationId, embedded = false }: { applicationId: number; embedded?: boolean }) {
  const [data, setData] = useState<View | null>(null);
  const [error, setError] = useState("");
  const [refresh, setRefresh] = useState(0);
  const load = useCallback(() => request<View>(`/staff/applications/${applicationId}/eligibility`), [applicationId]);
  useEffect(() => { let cancelled = false; load().then(value => { if (!cancelled) { setData(value); setError(""); } }).catch(e => { if (!cancelled) { setData(null); setError(e.message); } }); return () => { cancelled = true; }; }, [load, refresh]);
  return <section aria-label="Mandatory eligibility review" className={embedded ? "space-y-4" : "mt-7 space-y-4 border-t border-slate-200/70 pt-6"}><div className={cn("flex flex-wrap items-center gap-3", embedded ? "justify-end" : "justify-between")}>{!embedded && <h2 className="text-xl font-semibold">Mandatory requirement confirmations</h2>}<button onClick={() => setRefresh(value => value + 1)} className={buttonClass({ variant: "ghost", size: "sm" })}><RefreshCw aria-hidden />Refresh confirmations</button></div>
    {error && <Alert>{error}</Alert>}{!data && !error && <p role="status" className="flex items-center gap-2 text-sm"><Spinner />Loading confirmations…</p>}
    {data && <>{(!data.configuration_id || !data.questionnaire_id) && <p className="text-sm text-slate-500">{!data.configuration_id ? "This application is not linked to an approved vacancy version yet." : "The mandatory questions for this vacancy are not published yet."}</p>}
      {data.requirements_changed && <Alert tone="info">Newer vacancy requirements exist. This application remains on its original configuration; responses were not copied.</Alert>}{data.resume_configuration_mismatch && <Alert tone="warning">The latest resume uses a different configuration. Confirmations remain unresolved for manual review.</Alert>}
      {data.current.context_reason === "unconfirmed_configuration" && <Alert tone="info">The application has not confirmed a configuration. Mandatory requirements remain unknown.</Alert>}
      {data.current.state === "no_mandatory_checks" ? <Alert tone="info">No mandatory rules configured. This is not a hiring recommendation.</Alert> : <div className="flex flex-wrap gap-2">{(["met", "not_met", "unknown"] as const).map(state => <Badge key={state} tone={tone[state]}>{state.replaceAll("_", " ").toUpperCase()} {data.current.counts[state]}</Badge>)}</div>}
      {data.current.rules.map(rule => <article key={rule.rule_id} className="rounded-2xl border border-slate-200/70 bg-white/40 p-5"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="font-semibold">{rule.name}</h3><Badge tone={tone[rule.state]}>{rule.state.replaceAll("_", " ").toUpperCase()}</Badge></div><p className="mt-2 text-sm leading-6 text-slate-500">{rule.requirement}</p>{rule.combination && <p className="mt-2 text-xs font-medium text-brand-600">{rule.combination === "all" ? "All conditions required" : "Any condition accepted"}</p>}<ul className="mt-3 space-y-3">{rule.questions.map(question => <li key={question.question_id} className="rounded-xl bg-slate-50/70 p-3"><p className="text-sm leading-6">{question.question}</p><p className="mt-1 text-sm font-semibold">Candidate answer: {question.answer ? labels[question.answer as keyof typeof labels] : "Unanswered"}</p></li>)}</ul><p className="mt-3 text-xs leading-6 text-slate-500">{reasons[rule.reason] ?? "Manual HR review required."}</p></article>)}
      <details className="rounded-2xl border border-slate-200/70 p-4"><summary className="cursor-pointer text-sm font-semibold">Answer and evaluation history ({data.history.items.length})</summary><div className="mt-4 space-y-3">{data.history.items.length ? data.history.items.map(row => <details key={row.id} className="rounded-xl bg-slate-50/70 p-3"><summary className="cursor-pointer text-sm">Submission {row.sequence} · {formatDateTime(row.created_at)} · {row.answers.length} answers</summary><p className="mt-2 text-xs text-slate-500">Historical result: {row.evaluation_at_submission.state.replaceAll("_", " ")}. This snapshot does not replace current checks.</p><ul className="mt-2 space-y-1 text-xs">{row.answers.map(answer => <li key={answer.question_id}>Question {answer.question_id}: {labels[answer.answer as keyof typeof labels]}</li>)}</ul></details>) : <p className="text-sm text-slate-500">No candidate answers saved yet.</p>}</div></details>
    </>}
  </section>;
}
