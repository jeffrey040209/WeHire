"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, Clock, Lock } from "lucide-react";
import { OverallBar, ScoreSheet, missing, progress, showMissing, type SheetValue } from "@/components/feedback-sheet";
import { Brand } from "@/components/ui/brand";
import { useCenterNotice } from "@/components/ui/center-notice";
import { useConfirm } from "@/components/ui/dialog";
import { Alert, Spinner } from "@/components/ui/feedback";
import { FormMark } from "@/components/ui/form-mark";
import { buttonClass, cn } from "@/components/ui/styles";
import { LEAVE, linkRequest, type FeedbackEdit, type PublicFeedbackView } from "@/lib/interview-feedback";
import { useLeaveGuard } from "@/lib/use-leave-guard";

const muted = "text-slate-500 dark:text-slate-500";
const card = "rounded-3xl border border-[#e7e1f3] bg-white dark:border-white/10 dark:bg-[#1d1b22]";

/** The feedback form an interviewer without a WeHire login opens from their personal link. */
export function PublicFeedback({ token }: { token: string }) {
  const [view, setView] = useState<PublicFeedbackView | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => linkRequest<PublicFeedbackView>(token).then(setView,
    e => setError(e instanceof Error ? e.message : "The feedback form could not be loaded.")), [token]);
  useEffect(() => { void load(); }, [load]);
  // Submitting gets a message in the middle of the screen, not only the banner at the top. It stays until closed.
  const [notify, notice] = useCenterNotice();
  const saved = (next: PublicFeedbackView, submitted: boolean) => {
    setView(next);
    if (!submitted) return;
    window.scrollTo({ top: 0, behavior: "smooth" });
    notify({ title: `Thank you, ${next.interviewer.name.split(/\s+/)[0] || "your feedback is in"}`, sticky: true,
      text: `Your feedback on ${next.candidate.name} for the ${next.interview.round_name} is submitted, and HR can see it now. Nothing else is needed: you can close this page.` });
  };

  return <div className="min-h-dvh text-slate-900 dark:text-slate-900">
    <header className="mx-auto flex w-full max-w-6xl items-center justify-between gap-3 px-4 pt-5 sm:px-6">
      <Brand />
      <span className={cn("flex items-center gap-2 text-sm", muted)}><FormMark className="size-[18px]" />Interview feedback</span>
    </header>
    <main id="main" className="mx-auto w-full max-w-6xl px-4 pt-6 pb-16 sm:px-6">
      {!view ? error
        ? <div className={cn(card, "mx-auto mt-10 max-w-lg px-6 py-8 text-center")}><Lock aria-hidden className="mx-auto size-6 text-[#5b3bd0] dark:text-[#a594ff]" />
            <h1 className="mt-3 text-lg font-semibold">This form isn&apos;t available</h1><p className={cn("mt-1 text-sm", muted)}>{error}</p></div>
        : <div className={cn("mt-10 flex items-center justify-center gap-2 text-sm", muted)} role="status"><Spinner />Loading your feedback form…</div>
        : <Form key={view.feedback.revision} view={view} token={token} onSaved={saved} />}
    </main>
    {notice}
  </div>;
}

function Form({ view, token, onSaved }: { view: PublicFeedbackView; token: string; onSaved: (view: PublicFeedbackView, submitted: boolean) => void }) {
  const saved = view.feedback;
  const initial: SheetValue = { answers: saved.answers, recommendation: saved.recommendation, summary: saved.summary };
  const [value, setValue] = useState<SheetValue>(initial);
  const [busy, setBusy] = useState<"save" | "submit" | null>(null);
  const [check, setCheck] = useState(false);
  const scope = useRef<HTMLDivElement>(null);
  const [error, setError] = useState("");
  const [confirm, confirmDialog] = useConfirm();
  const editable = view.can_edit;
  const dirty = JSON.stringify(value) !== JSON.stringify(initial);
  // Unsaved ratings: reloading or closing the tab asks the browser to confirm; a link or Back asks here.
  useLeaveGuard(dirty, proceed => void confirm(LEAVE).then(leave => { if (leave) proceed(); }));
  const first = view.interviewer.name.split(/\s+/)[0] || "there";
  const form = view.form;
  const { done, total } = form ? progress(form.items, value.answers) : { done: 0, total: 0 };

  async function save(submit: boolean) {
    if (submit && form) {
      const gaps = missing(form.items, value);
      // Point at what is missing on the form itself rather than send it and show an error at the top.
      if (gaps.rows.length > 0 || gaps.overall) { setError(""); setCheck(true); showMissing(scope.current); return; }
    }
    if (submit && !(await confirm({ title: "Submit your feedback?", confirmLabel: "Submit feedback",
      message: "You can't change it after submitting. HR sees it straight away." }))) return;
    setBusy(submit ? "submit" : "save"); setError("");
    const body: FeedbackEdit = { ...value, revision: saved.revision, submit };
    try { onSaved(await linkRequest<PublicFeedbackView>(token, "PUT", body), submit); }
    catch (e) { setError(e instanceof Error ? e.message : "Your feedback could not be saved."); }
    finally { setBusy(null); }
  }

  return <div ref={scope} className="space-y-4">
    <section className={cn(card, "grid gap-4 px-5 py-5 md:grid-cols-[minmax(0,1fr)_auto] md:items-center")}>
      <div className="min-w-0">
        <h1 className="text-xl font-semibold tracking-tight">{view.candidate.name}</h1>
        <p className={cn("text-sm", muted)}>{view.role.title} · {view.interview.round_name}</p>
        <p className={cn("mt-1 flex items-center gap-1.5 text-[13px]", muted)}><Clock aria-hidden className="size-4" />{view.interview.starts_display}</p>
      </div>
      <div className="max-w-md rounded-2xl bg-[#f6f3fd] px-4 py-3 text-[13px] leading-5 text-slate-700 dark:bg-white/[0.05] dark:text-slate-700">
        Hi {first}, this form is just for you. Others&apos; ratings stay hidden{view.expires ? `, and the link works until ${view.expires}` : ""}.
      </div>
    </section>

    {saved.status === "submitted" && <Alert tone="success" title="Thank you, your feedback is in.">{view.submitted_at ? `Submitted ${view.submitted_at}. ` : ""}It can&apos;t be changed now; ask HR if something needs correcting.</Alert>}
    {!form && <Alert tone="info">HR hasn&apos;t set up this form yet. Try the link again later.</Alert>}
    {form && !view.open && <Alert tone="info">The form opens when the interview starts: {view.interview.starts_display}. You can look through it now.</Alert>}
    {error && <Alert>{error}</Alert>}

    {form && <>
      <p className={cn("px-1 text-[13px]", muted)}>{done} of {total} rated{dirty ? " · Unsaved changes" : ""}</p>
      <ScoreSheet items={form.items} value={value} onChange={editable ? setValue : undefined} readOnly={!editable} check={check}
        footer={<OverallBar value={value} onChange={editable ? setValue : undefined} readOnly={!editable} check={check} actions={editable ? <>
          <button type="button" disabled={!dirty || busy !== null} onClick={() => void save(false)} className={buttonClass({ variant: "secondary" })}>{busy === "save" && <Spinner />}Save draft</button>
          <button type="button" disabled={busy !== null} onClick={() => void save(true)} className={buttonClass()}>{busy === "submit" ? <Spinner /> : <CheckCircle2 data-button-icon aria-hidden />}Submit feedback</button>
        </> : undefined} />} />
    </>}
    {confirmDialog}
  </div>;
}
