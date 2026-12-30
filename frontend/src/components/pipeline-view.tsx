"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Search } from "lucide-react";
import { Alert, Skeleton } from "@/components/ui/feedback";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { useCenterNotice } from "@/components/ui/center-notice";
import { buttonClass, cn, inputClass } from "@/components/ui/styles";
import { muted } from "@/components/candidate-profile";
import { InterviewDialog } from "@/components/interview-dialog";
import { OfferDialog, useRoleFilled } from "@/components/offer-dialog";
import { PipelineBoard } from "@/components/pipeline-board";
import { feedbackApi } from "@/lib/interview-feedback";
import { interviewApi, type Interview, type InterviewInput, type InterviewOverview } from "@/lib/interviews";
import { offerApi } from "@/lib/offers";
import { OUTCOME_FOR, pipelineApi, type Board, type Outcome, type PipelineCard, type Stage } from "@/lib/pipeline";
import { setSearchParams } from "@/lib/url-state";

const VERB = { shortlist: "Shortlist", hold: "Put on hold", reject: "Reject" } as const;
const DONE = { shortlist: "shortlisted", hold: "put on hold", reject: "rejected" } as const;
type Stopping = { card: PipelineCard; to: Stage; outcome: "hold" | "reject"; upcoming: Interview[] };

/** Hold or reject for a candidate who still has interviews booked: say so, and offer to cancel them in the same step. */
function StopDialog({ stopping, onClose, onConfirm }: { stopping: Stopping | null; onClose: () => void; onConfirm: (cancel: boolean) => void }) {
  const [cancel, setCancel] = useState(true);
  const s = stopping;
  const many = (s?.upcoming.length ?? 0) > 1;
  const sent = s?.upcoming.some(i => i.invite_sent_at) ?? false;
  return <Dialog open={!!s} onClose={onClose} size="sm" title={s ? `${VERB[s.outcome]} ${s.card.name}?` : ""}
    description={s ? `This records a ${s.outcome} decision for ${s.card.vacancy} under your name. ${many ? "These interviews are" : "This interview is"} still booked:` : undefined}>
    {s && <>
      <ul className="mt-1 space-y-1.5">{s.upcoming.map(i => <li key={i.id} className="flex items-center justify-between gap-3 rounded-2xl bg-[#f6f3fd] px-3.5 py-2.5 text-[13px] dark:bg-white/[0.05]">
        <span className="min-w-0"><b className="font-semibold text-slate-900 dark:text-white">{i.round_name}</b><span className={muted}> · {i.starts_display}</span></span>
        <span className={cn("shrink-0 text-xs", muted)}>{i.invite_sent_at ? "Invite sent" : "Invite not sent"}</span></li>)}</ul>
      <label className="mt-4 flex cursor-pointer items-start gap-3 rounded-2xl px-1 text-[13.5px]">
        <input type="checkbox" checked={cancel} onChange={e => setCancel(e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-[#5532c9]" />
        <span><span className="font-semibold text-slate-900 dark:text-white">Also cancel {many ? `these ${s.upcoming.length} interviews` : "the interview"}</span>
          <span className={cn("mt-0.5 block text-xs leading-5", muted)}>Removes {many ? "them" : "it"} from the interviewers&apos; calendars.{sent ? " The candidate already has the invite, so a Send cancellation task appears in Interviews." : ""}</span></span>
      </label>
      {!cancel && <p className="mt-2 px-1 text-xs text-[#8a5300] dark:text-[#f3d58e]">The candidate still expects to attend. Cancel it later from Interviews if plans change.</p>}
      <div className="mt-5 flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
        <button type="button" autoFocus onClick={onClose} className={buttonClass({ variant: "secondary" })}>Keep editing</button>
        <button type="button" onClick={() => onConfirm(cancel)} className={buttonClass({ variant: s.outcome === "reject" ? "danger" : "primary" })}>{VERB[s.outcome]}</button>
      </div>
    </>}
  </Dialog>;
}

/** The staff Pipeline page: the board, filtered by vacancy and search, with moves saved as decisions or interviews. */
export function PipelineView() {
  const params = useSearchParams();
  const [vacancy, setVacancy] = useState(() => Number(params.get("vacancy")) || 0);
  const [query, setQuery] = useState("");
  const [board, setBoard] = useState<Board | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<number | null>(null);
  const [scheduling, setScheduling] = useState<{ card: PipelineCard; overview: InterviewOverview } | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [confirm, confirmDialog] = useConfirm();
  const [stopping, setStopping] = useState<Stopping | null>(null);
  const [notify, noticeWindow] = useCenterNotice();
  const [offering, setOffering] = useState<PipelineCard | null>(null);
  const [askFilled, filledDialog] = useRoleFilled(setError);

  const load = useCallback(() => pipelineApi.board(vacancy || undefined).then(data => { setBoard(data); setError(""); },
    e => setError(e instanceof Error ? e.message : "The pipeline could not be loaded.")), [vacancy]);
  useEffect(() => { void load(); }, [load]);

  const shown = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return (board?.items ?? []).filter(card => {
      const text = [card.name, card.vacancy, card.role?.title, card.role?.employer, card.level].filter(Boolean).join(" ").toLowerCase();
      return words.every(word => text.includes(word));
    });
  }, [board, query]);

  async function move(card: PipelineCard, to: Stage) {
    if (busy) return;
    if (to === "scheduled") {
      setBusy(card.application_id);
      try { setSaveError(""); setScheduling({ card, overview: await interviewApi.overview(card.application_id) }); }
      catch (e) { setError(e instanceof Error ? e.message : "The interview form could not be opened."); }
      finally { setBusy(null); }
      return;
    }
    if (to === "offer") { await offer(card); return; }
    if (to === "hired") { await accept(card); return; }
    const outcome = OUTCOME_FOR[to];
    if (!outcome) return;
    // Holding or rejecting someone with an interview still booked: offer to cancel it too.
    if (card.interview && outcome !== "shortlist") {
      setBusy(card.application_id);
      try {
        const overview = await interviewApi.overview(card.application_id);
        const upcoming = overview.items.filter(i => i.status === "scheduled" && Date.parse(i.starts_at) > Date.now());
        if (upcoming.length) { setStopping({ card, to, outcome, upcoming }); return; }
      } catch (e) { setError(e instanceof Error ? e.message : "The candidate's interviews could not be loaded."); return; }
      finally { setBusy(null); }
    }
    const ok = await confirm({ title: `${VERB[outcome]} ${card.name}?`, tone: outcome === "reject" ? "danger" : "default",
      message: `This records a ${outcome} decision for ${card.vacancy} under your name, as on the review page. The candidate is not notified.`,
      confirmLabel: VERB[outcome] });
    if (ok) await record(card, to, outcome, []);
  }

  /** Save the decision, then cancel the chosen interviews (only once the decision is in). */
  async function record(card: PipelineCard, to: Stage, outcome: Outcome, cancel: Interview[]) {
    setBusy(card.application_id);
    // Move the card straight away; the reload puts it back if the server refuses.
    setBoard(b => b && { ...b, items: b.items.map(c => c.application_id === card.application_id ? { ...c, stage: to, decision: outcome } : c) });
    try {
      await pipelineApi.decide(card.application_id, outcome);
      let tell = false;
      for (const interview of cancel) tell = (await interviewApi.cancel(interview.id, true)).interview.pending_email === "cancel" || tell;
      const cancelled = cancel.length ? ` ${cancel.length === 1 ? "Interview" : `${cancel.length} interviews`} cancelled${tell ? "; send the cancellation from Interviews" : ""}.` : "";
      notify({ title: `${card.name} ${DONE[outcome]}`, text: `For ${card.vacancy}.${cancelled}`, sticky: tell });
    } catch (e) { setError(e instanceof Error ? e.message : "The decision could not be saved."); }
    finally { setBusy(null); void load(); }
  }

  /** Offer is the decision after the latest round, saved exactly as on its feedback page. */
  async function offer(card: PipelineCard) {
    if (!card.interview_id) return;
    const ok = await confirm({ title: `Make an offer to ${card.name}?`, confirmLabel: "Make an offer",
      message: `This records "Make an offer" as the decision after their latest interview for ${card.vacancy}, under your name. The candidate is not notified.` });
    if (!ok) return;
    setBusy(card.application_id);
    setBoard(b => b && { ...b, items: b.items.map(c => c.application_id === card.application_id ? { ...c, stage: "offer", next_step: "offer" } : c) });
    try {
      await feedbackApi.decide(card.interview_id, "offer", "");
      setOffering(card); // prepare the offer straight away; closing it keeps the card in Offer as "Offer to prepare"
    } catch (e) { setError(e instanceof Error ? e.message : "The decision could not be saved."); }
    finally { setBusy(null); void load(); }
  }

  /** Hired: the candidate accepted the sent offer. Then offer to close the vacancy's intake. */
  async function accept(card: PipelineCard) {
    if (!card.offer) return;
    const ok = await confirm({ title: `Mark ${card.name} as hired?`, confirmLabel: "Offer accepted",
      message: `This records that ${card.name} accepted the offer for ${card.vacancy}, under your name. The candidate is not notified.` });
    if (!ok) return;
    setBusy(card.application_id);
    setBoard(b => b && { ...b, items: b.items.map(c => c.application_id === card.application_id ? { ...c, stage: "hired" } : c) });
    try {
      await offerApi.respond(card.offer.id, "accepted");
      setBusy(null);
      void load();
      const done = await askFilled(card.vacancy_id, card.vacancy);
      notify({ title: `${card.name} hired`, text: `For ${card.vacancy}.${done === "close" ? " Intake closed." : done === "archive" ? " Vacancy archived." : ""}` });
    } catch (e) { setError(e instanceof Error ? e.message : "The answer could not be saved."); }
    finally { setBusy(null); void load(); }
  }

  async function schedule(input: InterviewInput) {
    if (!scheduling) return;
    setSaving(true); setSaveError("");
    try {
      const saved = await interviewApi.schedule(scheduling.card.application_id, input);
      notify({ title: "Interview scheduled", text: `${scheduling.card.name} · ${saved.interview.starts_display}.` });
      setScheduling(null);
      void load();
    } catch (e) { setSaveError(e instanceof Error ? e.message : "The interview could not be saved."); }
    finally { setSaving(false); }
  }

  function chooseVacancy(id: number) {
    setVacancy(id); setSearchParams({ vacancy: id || null });
  }

  return <div className="mt-6">
    <div className="flex flex-col gap-2.5 sm:flex-row sm:flex-wrap sm:items-center">
      <label className="relative min-w-0 flex-1 sm:max-w-md">
        <span className="sr-only">Search candidates</span>
        <Search aria-hidden className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" />
        <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search by name, vacancy or role" className={cn(inputClass, "h-11 pl-11 text-[14px]")} />
      </label>
      <label className="sm:w-72">
        <span className="sr-only">Vacancy</span>
        <select value={vacancy} onChange={e => chooseVacancy(Number(e.target.value))} className={cn(inputClass, "h-11 text-[14px]")}>
          <option value={0}>All vacancies</option>
          {board?.vacancies.map(v => <option key={v.id} value={v.id}>{v.title}</option>)}
        </select>
      </label>
      <p className={cn("text-xs sm:ml-auto", muted)}>Drag a card to a lit column, or use its menu.</p>
    </div>

    {error && <Alert className="mt-4" action={<button type="button" onClick={() => { setError(""); void load(); }} className={buttonClass({ variant: "secondary", size: "sm" })}>Reload</button>}>{error}</Alert>}

    <div className="mt-4">
      {board === null ? <div className="grid grid-cols-5 gap-3">{[0, 1, 2, 3, 4].map(i => <Skeleton key={i} className="h-[34rem] rounded-[1.4rem]" />)}</div>
        : board.vacancies.length === 0 ? <p className={cn("rounded-[1.4rem] bg-white px-6 py-14 text-center text-sm ring-1 ring-slate-200/70 dark:bg-[#18161d] dark:ring-white/10", muted)}>
          The pipeline shows applications for the live vacancies you are assigned to. You are not assigned to any yet.</p>
        : <PipelineBoard items={shown} busy={busy} onMove={(card, to) => void move(card, to)} onOffer={setOffering} />}
    </div>
    {board?.limited && <p className={cn("mt-3 text-xs", muted)}>Showing the newest 500 applications. Choose a vacancy to see all of its applications.</p>}

    {scheduling && <InterviewDialog key={scheduling.card.application_id} open applicationId={scheduling.card.application_id} overview={scheduling.overview} interview={null}
      busy={saving} error={saveError} onClose={() => setScheduling(null)} onSave={input => void schedule(input)} />}
    <StopDialog key={stopping?.card.application_id ?? 0} stopping={stopping} onClose={() => setStopping(null)}
      onConfirm={cancel => { const s = stopping; setStopping(null); if (s) void record(s.card, s.to, s.outcome, cancel ? s.upcoming : []); }} />
    {offering && <OfferDialog key={offering.application_id} applicationId={offering.application_id}
      onClose={() => { setOffering(null); void load(); }} onChange={() => void load()} />}
    {confirmDialog}
    {filledDialog}
    {noticeWindow}
  </div>;
}
