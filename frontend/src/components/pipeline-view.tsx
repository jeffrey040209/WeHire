"use client";

import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import { Search } from "lucide-react";
import { Alert, Skeleton } from "@/components/ui/feedback";
import { useConfirm } from "@/components/ui/dialog";
import { useCenterNotice } from "@/components/ui/center-notice";
import { buttonClass, cn, inputClass } from "@/components/ui/styles";
import { muted } from "@/components/candidate-profile";
import { InterviewDialog } from "@/components/interview-dialog";
import { PipelineBoard } from "@/components/pipeline-board";
import { interviewApi, type InterviewInput, type InterviewOverview } from "@/lib/interviews";
import { OUTCOME_FOR, pipelineApi, type Board, type PipelineCard, type Stage } from "@/lib/pipeline";
import { setSearchParams } from "@/lib/url-state";

const VERB = { shortlist: "Shortlist", hold: "Put on hold", reject: "Reject" } as const;
const DONE = { shortlist: "shortlisted", hold: "put on hold", reject: "rejected" } as const;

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
  const [notify, noticeWindow] = useCenterNotice();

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
    const outcome = OUTCOME_FOR[to];
    if (!outcome) return;
    const ok = await confirm({ title: `${VERB[outcome]} ${card.name}?`, tone: outcome === "reject" ? "danger" : "default",
      message: `This records a ${outcome} decision for ${card.vacancy} under your name, as on the review page. The candidate is not notified.`,
      confirmLabel: VERB[outcome] });
    if (!ok) return;
    setBusy(card.application_id);
    // Move the card straight away; the reload puts it back if the server refuses.
    setBoard(b => b && { ...b, items: b.items.map(c => c.application_id === card.application_id ? { ...c, stage: to, decision: outcome } : c) });
    try {
      await pipelineApi.decide(card.application_id, outcome);
      notify({ title: `${card.name} ${DONE[outcome]}`, text: `For ${card.vacancy}.` });
    } catch (e) { setError(e instanceof Error ? e.message : "The decision could not be saved."); }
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
      {board === null ? <div className="grid grid-cols-6 gap-3">{[0, 1, 2, 3, 4, 5].map(i => <Skeleton key={i} className="h-[34rem] rounded-[1.4rem]" />)}</div>
        : board.vacancies.length === 0 ? <p className={cn("rounded-[1.4rem] bg-white px-6 py-14 text-center text-sm ring-1 ring-slate-200/70 dark:bg-[#18161d] dark:ring-white/10", muted)}>
          The pipeline shows applications for the live vacancies you are assigned to. You are not assigned to any yet.</p>
        : <PipelineBoard items={shown} busy={busy} onMove={(card, to) => void move(card, to)} />}
    </div>
    {board?.limited && <p className={cn("mt-3 text-xs", muted)}>Showing the newest 500 applications. Choose a vacancy to see all of its applications.</p>}

    {scheduling && <InterviewDialog key={scheduling.card.application_id} open applicationId={scheduling.card.application_id} overview={scheduling.overview} interview={null}
      busy={saving} error={saveError} onClose={() => setScheduling(null)} onSave={input => void schedule(input)} />}
    {confirmDialog}
    {noticeWindow}
  </div>;
}
