"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { CalendarPlus, CirclePause, CircleX, Clock, Copy, Handshake, Link2, Lock, Mail, Send, Settings2 } from "lucide-react";
import { OverallBar, ScoreSheet, missing, progress, showMissing, type SheetValue } from "@/components/feedback-sheet";
import { CandidatePhoto } from "@/components/ui/candidate-photo";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { InterviewDialog } from "@/components/interview-dialog";
import { OfferDialog } from "@/components/offer-dialog";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { SheetMark } from "@/components/ui/form-mark";
import { GmailMark } from "@/components/ui/google-mark";
import { buttonClass, cn, textareaClass } from "@/components/ui/styles";
import { DECISIONS, LEAVE, feedbackApi, type Decision, type FeedbackForm, type FeedbackView, type PanelMember } from "@/lib/interview-feedback";
import { interviewApi, type GoogleStatus, type InterviewInput, type InterviewOverview } from "@/lib/interviews";
import { useLeaveGuard } from "@/lib/use-leave-guard";
import { levelLabel } from "@/lib/vacancies";

const muted = "text-slate-500 dark:text-slate-500";
const card = "rounded-3xl border border-[#e7e1f3] bg-white dark:border-white/10 dark:bg-[#1d1b22]";
const AVATAR_COLOURS = ["#6d4ee0", "#17805a", "#c06a1b", "#2f6fd6", "#b3407e", "#4c2fb8"];
const message = (e: unknown, fallback: string) => e instanceof Error ? e.message : fallback;

const initials = (name: string) => name.split(/\s+/).filter(Boolean).slice(0, 2).map(part => part[0]?.toUpperCase()).join("") || "?";

function Avatar({ name, index, size = "md" }: { name: string; index: number; size?: "md" | "lg" }) {
  return <span aria-hidden style={{ background: AVATAR_COLOURS[index % AVATAR_COLOURS.length] }}
    className={cn("grid shrink-0 place-items-center rounded-full font-bold text-white", size === "lg" ? "size-11 text-sm" : "size-8 text-[11.5px]")}>{initials(name)}</span>;
}

function StatusBadge({ status }: { status: PanelMember["status"] }) {
  return status === "submitted" ? <Badge tone="success" dot>Submitted</Badge>
    : status === "draft" ? <Badge tone="warning" dot>Draft</Badge> : <Badge>Not started</Badge>;
}

function linkText(person: PanelMember) {
  const { state, expires, emailed } = person.link;
  if (!person.rates || person.status === "submitted" || state === "none") return null;
  if (state === "expired") return "Link expired";
  if (state === "revoked") return "Link turned off";
  return emailed ? `Link emailed · expires ${expires}` : `Link created · expires ${expires}`;
}

/** The interview's feedback: the form it rates, the panel with each interviewer's status and personal link, and the
 * score sheet of whoever is selected. */
export function InterviewFeedback({ interviewId }: { interviewId: number }) {
  const [view, setView] = useState<FeedbackView | null>(null);
  const [error, setError] = useState("");
  const [picked, setPicked] = useState<string | null>(null);
  const [sharing, setSharing] = useState<PanelMember | null>(null);
  // Unsaved ratings on the open sheet: leaving the page, or switching interviewer or form, asks first.
  const [unsaved, setUnsaved] = useState(false);
  const [confirmLeave, leaveDialog] = useConfirm();
  useLeaveGuard(unsaved, proceed => void confirmLeave(LEAVE).then(leave => { if (leave) proceed(); }));
  const guarded = (go: () => void) => void (unsaved ? confirmLeave({ ...LEAVE, title: "Switch without saving?", confirmLabel: "Switch without saving" }) : Promise.resolve(true))
    .then(ok => { if (ok) { setUnsaved(false); go(); } });
  const load = useCallback(() => feedbackApi.get(interviewId).then(next => { setView(next); setError(""); },
    e => setError(message(e, "The feedback could not be loaded."))), [interviewId]);
  useEffect(() => { void load(); }, [load]);
  // Every interview rates both parts: technical questions, then behavioural competencies. Set that form up as soon as
  // both are ready, while nobody has saved feedback (this also moves an older one-part form over).
  const settingUp = useRef(false);
  const needsBoth = Boolean(view?.can_manage && view.can_change_form && view.choices && view.form?.kind !== "both"
    && !view.choices.technical.reason && !view.choices.hr.reason);
  useEffect(() => {
    if (!needsBoth || settingUp.current) return;
    settingUp.current = true;
    feedbackApi.chooseForm(interviewId, "both").then(next => { setView(next); setError(""); },
      e => setError(message(e, "The feedback form could not be set up."))).finally(() => { settingUp.current = false; });
  }, [needsBoth, interviewId]);

  if (!view) return error ? <Alert className="mt-6">{error}</Alert>
    : <div className={cn("mt-8 flex items-center gap-2 text-sm", muted)}><Spinner />Loading the feedback…</div>;

  const accept = (next: FeedbackView) => { setView(next); setError(""); };
  const form = view.form;
  const level = form?.level ?? view.choices?.level ?? "";
  // Your own sheet first; staff who only view start on the first interviewer giving feedback.
  const selectedKey = picked ?? (form ? view.me ?? view.panel.find(p => p.rates && !p.removed)?.key ?? null : null);
  const selected = view.panel.find(p => p.key === selectedKey) ?? null;
  const mine = view.panel.find(p => p.is_me);

  return <div className="mt-5 space-y-4">
    <header className={cn(card, "flex flex-wrap items-center gap-x-4 gap-y-3 px-5 py-4")}>
      <CandidatePhoto applicationId={view.candidate.application_id} email={view.candidate.name} size="lg" />
      <div className="min-w-0 flex-1 basis-64">
        <h1 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-slate-900">
          <Link href={`/staff/resumes?vacancy_id=${view.interview.vacancy_id}&application_id=${view.candidate.application_id}&interview=${interviewId}`}
            title="Open their review at this interview" className="hover:underline">{view.candidate.name}</Link></h1>
        <p className={cn("text-sm", muted)}>{[view.role.title, levelLabel(level), view.interview.round_name].filter(Boolean).join(" · ")}</p>
      </div>
      <p className={cn("flex items-center gap-1.5 text-[13px]", muted)}><Clock aria-hidden className="size-4" />{view.interview.starts_display}</p>
      {mine && <StatusBadge status={mine.status} />}
      <Link href={`/staff/interviews/${interviewId}/prep`} className={buttonClass({ variant: "lavender", size: "sm" })}><SheetMark />Prep sheet</Link>
    </header>

    {error && <Alert>{error}</Alert>}
    {view.interview.status === "cancelled" && <Alert tone="info">This interview was cancelled, so there is no feedback to give.</Alert>}

    {!form && (view.choices && view.can_manage
      ? needsBoth ? <div className={cn("flex items-center gap-2 text-sm", muted)}><Spinner />Setting up the feedback form…</div> : <FormSetup view={view} />
      : <Alert tone="info">The feedback form for this interview isn&apos;t ready yet.</Alert>)}

    {form && <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="min-w-0 space-y-3">
        {!view.open && <Alert tone="info">Feedback opens when the interview starts: {view.opens_at}. You can look through the form now.</Alert>}
        {form.outdated && <Alert tone="info">This form uses the questions from when it was set up. The Question Bank has changed since, but saved ratings stay tied to the questions that were asked.</Alert>}
        {selected
          ? !selected.rates && selected.status === "not_started"
            ? <div className={cn(card, "px-5 py-4 text-sm text-slate-700 dark:text-slate-700")}>{selected.name} is HR and only views this interview&apos;s feedback. Hiring managers rate the candidate.</div>
            : selected.visible && selected.feedback
            ? <PersonSheet key={`${selected.key}:${selected.feedback.revision}`} person={selected} form={form} interviewId={interviewId} onSaved={accept} onError={setError} onDirty={setUnsaved} />
            : <div className={cn(card, "flex items-start gap-3 px-5 py-4 text-sm text-slate-700 dark:text-slate-700")}><Lock aria-hidden className="mt-0.5 size-4 shrink-0" />
                {selected.name}&apos;s ratings stay hidden until you submit your own feedback.</div>
          : <div className={cn(card, "px-5 py-6 text-sm", muted)}>Choose someone on the panel to see or enter their feedback.</div>}
        {view.hidden > 0 && <p className={cn("flex items-center gap-2 px-1 text-[13px]", muted)}><Lock aria-hidden className="size-3.5" />
          {view.hidden === 1 ? "1 other rating is" : `${view.hidden} other ratings are`} hidden until you submit yours, so your scores stay your own.</p>}
      </div>
      <div className="space-y-4 lg:sticky lg:top-4">
        <PanelCard view={view} selectedKey={selected?.key ?? null} onSelect={key => guarded(() => setPicked(key))} onShare={setSharing} />
        <DecisionCard view={view} interviewId={interviewId} onChange={accept} />
      </div>
    </div>}

    {sharing && <ShareDialog key={sharing.key} person={sharing} interviewId={interviewId} google={view.google} days={view.link_days}
      onChange={next => { setView(next); setSharing(next.panel.find(p => p.key === sharing.key) ?? null); }} onClose={() => setSharing(null)} />}
    {leaveDialog}
  </div>;
}

function PanelCard({ view, selectedKey, onSelect, onShare }: {
  view: FeedbackView; selectedKey: string | null; onSelect: (key: string) => void; onShare: (person: PanelMember) => void;
}) {
  // Only hiring managers are counted; HR only views.
  const { submitted, total } = view.summary;
  const form = view.form as FeedbackForm;
  const kind = form.kind === "both" ? "Technical + Behavioural" : form.kind === "technical" ? "Technical questions" : "Behavioural";
  return <aside className={cn(card, "p-4")} aria-label="Interview panel">
    <div className="flex items-center justify-between gap-2 px-1">
      <h2 className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-900">Panel</h2>
      <Badge tone="brand">{total ? `${submitted} of ${total} in` : "No one rating"}</Badge>
    </div>
    <ul className="mt-2 divide-y divide-[#efeaf7] dark:divide-white/[0.07]">
      {view.panel.map((person, index) => {
        const on = person.key === selectedKey;
        const note = linkText(person);
        const canShare = view.can_manage && person.rates && !person.is_me && !person.removed && person.status !== "submitted";
        return <li key={person.key} className="py-2.5">
          <div className={cn("flex items-center gap-2.5 rounded-2xl px-1.5 py-1", on && "bg-[#f6f3fd] dark:bg-white/[0.05]")}>
            <Avatar name={person.name} index={index} />
            <button type="button" onClick={() => onSelect(person.key)} aria-pressed={on} className="min-w-0 flex-1 rounded-lg text-left outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]">
              <span className="block truncate text-[13.5px] font-semibold text-slate-900 dark:text-slate-900">{person.is_me ? `${person.name} (you)` : person.name}</span>
              <span className={cn("block truncate text-xs", muted)}>{[person.role, person.removed && "no longer on the panel"].filter(Boolean).join(" · ")}</span>
            </button>
            {person.rates || person.status !== "not_started" ? <StatusBadge status={person.status} /> : <Badge dot={false}>Views only</Badge>}
          </div>
          {(note || person.via === "hr" || person.via === "link") && <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 pl-[2.9rem] text-xs">
            {person.via === "hr" && person.entered_by && <span className={muted}>Entered by {person.entered_by}</span>}
            {person.via === "link" && <span className={muted}>Through the shared link</span>}
            {note && <span className={muted}>{note}</span>}
          </div>}
          {canShare && <div className="mt-1.5 pl-[2.9rem]">
            <button type="button" onClick={() => onShare(person)} aria-label={`Send the feedback form to ${person.name}`}
              className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-full bg-[#6d4ee0] text-[13px] font-semibold text-white outline-none transition hover:bg-[#5b3dcc] focus-visible:ring-2 focus-visible:ring-[#b9a6f5] dark:bg-[#ececec] dark:text-[#171717] dark:hover:bg-white">
              <Send aria-hidden className="size-3.5" />Send feedback form</button>
          </div>}
        </li>;
      })}
    </ul>
    <div className={cn("mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[#efeaf7] px-1 pt-3 text-xs dark:border-white/[0.07]", muted)}>
      <span>{kind}{form.level ? ` · ${levelLabel(form.level)}` : ""}</span>
    </div>
  </aside>;
}

function PersonSheet({ person, form, interviewId, onSaved, onError, onDirty }: {
  person: PanelMember; form: FeedbackForm; interviewId: number; onSaved: (view: FeedbackView) => void; onError: (text: string) => void;
  onDirty: (dirty: boolean) => void;
}) {
  const saved = person.feedback!;
  const initial: SheetValue = { answers: saved.answers, recommendation: saved.recommendation, summary: saved.summary };
  const [value, setValue] = useState<SheetValue>(initial);
  const [busy, setBusy] = useState<"save" | "submit" | null>(null);
  const [check, setCheck] = useState(false);
  const scope = useRef<HTMLElement>(null);
  const [confirm, confirmDialog] = useConfirm();
  const editable = person.can_edit;
  const dirty = JSON.stringify(value) !== JSON.stringify(initial);
  useEffect(() => { onDirty(dirty); }, [dirty, onDirty]);
  useEffect(() => () => onDirty(false), [onDirty]);
  const { done, total } = progress(form.items, value.answers);
  const whose = person.is_me ? "your" : `${person.name}'s`;

  async function save(submit: boolean) {
    const gaps = missing(form.items, value);
    if (submit && (gaps.rows.length > 0 || gaps.overall)) {
      // Point at what is missing on the form itself rather than send it and show an error at the top.
      onError(""); setCheck(true); showMissing(scope.current);
      return;
    }
    if (submit && !(await confirm({ title: `Submit ${whose} feedback?`, confirmLabel: "Submit feedback",
      message: person.is_me ? "You can't change it after submitting. Then you'll see the other interviewers' ratings."
        : `It is saved as entered by you for ${person.name}, and can't be changed after submitting.` }))) return;
    setBusy(submit ? "submit" : "save");
    try { onSaved(await feedbackApi.save(interviewId, person.key, { ...value, revision: saved.revision, submit })); }
    catch (e) { onError(message(e, "The feedback could not be saved.")); }
    finally { setBusy(null); }
  }

  const actions = editable ? <>
    <button type="button" disabled={!dirty || busy !== null} onClick={() => void save(false)} className={buttonClass({ variant: "secondary", size: "md" })}>
      {busy === "save" && <Spinner />}Save draft</button>
    <button type="button" disabled={busy !== null} onClick={() => void save(true)} className={buttonClass({ size: "md" })}>
      {busy === "submit" && <Spinner />}Submit feedback</button>
  </> : null;

  return <section ref={scope} aria-label={`${person.name}'s feedback`}>
    <div className="mb-2.5 flex flex-wrap items-center gap-x-3 gap-y-1 px-1">
      <h2 className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-900">{person.is_me ? "Your feedback" : `${person.name}'s feedback`}</h2>
      <span className={cn("text-[13px]", muted)}>{done} of {total} rated</span>
      {!person.is_me && editable && <span className={cn("text-[13px]", muted)}>· You&apos;re entering it for them</span>}
      {person.status === "submitted" && person.submitted_at && <span className={cn("text-[13px]", muted)}>· Submitted {person.submitted_at}</span>}
      {dirty && <span className="text-[13px] font-medium text-amber-700 dark:text-[#f5c96a]" role="status">· Unsaved changes</span>}
    </div>
    <ScoreSheet items={form.items} value={value} onChange={editable ? setValue : undefined} readOnly={!editable} check={check}
      footer={<OverallBar value={value} onChange={editable ? setValue : undefined} readOnly={!editable} actions={actions} check={check} />} />
    {confirmDialog}
  </section>;
}

const VERDICT_TONE: Record<string, string> = {
  "Strong yes": "bg-[#e3f6ec] text-[#146c47] dark:bg-[#123828] dark:text-[#8be3b6]", Yes: "bg-[#e3f6ec] text-[#146c47] dark:bg-[#123828] dark:text-[#8be3b6]",
  Mixed: "bg-[#fff4e0] text-[#8a5300] dark:bg-[#33270f] dark:text-[#f3d58e]",
  No: "bg-[#fdecec] text-[#a1302b] dark:bg-[#3a1715] dark:text-[#f3a29c]", "Strong no": "bg-[#fdecec] text-[#a1302b] dark:bg-[#3a1715] dark:text-[#f3a29c]",
};
const DECISION_ICON: Record<Decision, typeof CalendarPlus> = { next_round: CalendarPlus, offer: Handshake, hold: CirclePause, reject: CircleX };
const DECISION_ACTION: Record<Decision, string> = { next_round: "Save and schedule", offer: "Save and prepare the offer", hold: "Save decision", reject: "Reject candidate" };

/** A 1 to 4 average as four segments, the last one filled in part. Empty until someone has rated. */
function ScoreMeter({ label, value }: { label: string; value: number | null }) {
  return <div>
    <div className="flex items-baseline justify-between text-[14px]">
      <span className="font-medium text-slate-800 dark:text-slate-800">{label}</span>
      <span className="font-semibold tabular-nums text-slate-900 dark:text-slate-900">{value == null ? "–" : <>{value.toFixed(1)}<span className={cn("font-normal", muted)}> / 4</span></>}</span>
    </div>
    <div className="mt-1.5 grid grid-cols-4 gap-1" aria-hidden>{[1, 2, 3, 4].map(n => {
      const fill = value == null ? 0 : Math.max(0, Math.min(1, value - (n - 1)));
      return <span key={n} className="h-1.5 overflow-hidden rounded-full bg-[#eeeaf7] dark:bg-white/10">
        <span className="block h-full rounded-full bg-[#6d4ae0] dark:bg-[#a594ff]" style={{ width: `${fill * 100}%` }} /></span>;
    })}</div>
  </div>;
}

/** After the round: the panel's scores at a glance, then what happens next. Next round saves and opens the scheduling form. */
function DecisionCard({ view, interviewId, onChange }: { view: FeedbackView; interviewId: number; onChange: (view: FeedbackView) => void }) {
  const { summary, decision } = view;
  const [editing, setEditing] = useState(false);
  const [choice, setChoice] = useState<Decision | null>(null);
  const [remark, setRemark] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [booking, setBooking] = useState<InterviewOverview | null>(null);
  const [booked, setBooked] = useState("");
  const [offering, setOffering] = useState(false);
  const [confirm, confirmDialog] = useConfirm();
  const choosing = view.can_decide && (!decision || editing);
  const waiting = view.panel.filter(p => p.rates && !p.removed && p.status !== "submitted").map(p => p.is_me ? "you" : p.name);

  function edit() { setChoice(decision?.decision ?? null); setRemark(decision?.remark ?? ""); setError(""); setEditing(true); }
  async function save() {
    if (!choice) return;
    if (choice === "reject" && !await confirm({ title: `Reject ${view.candidate.name}?`, tone: "danger", confirmLabel: "Reject",
      message: `This records a reject decision for ${view.role.title} under your name. The candidate is not notified.` })) return;
    setBusy(true); setError("");
    try {
      onChange(await feedbackApi.decide(interviewId, choice, remark.trim()));
      setEditing(false);
      if (choice === "next_round") setBooking(await interviewApi.overview(view.candidate.application_id));
      if (choice === "offer") setOffering(true);
    } catch (e) { setError(message(e, "The decision could not be saved.")); }
    finally { setBusy(false); }
  }
  async function openBooking() {
    setBusy(true); setError("");
    try { setBooking(await interviewApi.overview(view.candidate.application_id)); }
    catch (e) { setError(message(e, "The scheduling form could not be opened.")); }
    finally { setBusy(false); }
  }
  async function book(input: InterviewInput) {
    setBusy(true); setError("");
    try {
      const saved = await interviewApi.schedule(view.candidate.application_id, input);
      setBooking(null); setBooked(`${saved.interview.round_name} booked for ${saved.interview.starts_display}. Send the invitation from the Interviews tab.`);
    } catch (e) { setError(message(e, "The interview could not be saved.")); }
    finally { setBusy(false); }
  }

  return <section className={cn(card, "p-4")} aria-labelledby="round-decision">
    <div className="flex items-center justify-between gap-2 px-1">
      <h2 id="round-decision" className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-900">Decision</h2>
      {summary.verdict && <span title="Overall recommendation from the panel's feedback"
        className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", VERDICT_TONE[summary.verdict])}>Recommended: {summary.verdict}</span>}
    </div>
    <div className="mt-3.5 space-y-3 px-1">
      <ScoreMeter label="Technical" value={summary.technical} />
      <ScoreMeter label="Behavioural" value={summary.behavioural} />
    </div>
    <p className={cn("mt-3 flex items-start gap-1.5 px-1 text-xs leading-5", muted)}><Clock aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      <span>{summary.submitted} of {summary.total} feedback in{waiting.length ? ` · waiting on ${waiting.join(", ")}` : ""}</span></p>

    {!view.can_decide && !decision && <p className={cn("mt-3 px-1 text-xs", muted)}>{view.open ? "This interview can no longer be decided here." : "Record the decision once the interview has started."}</p>}

    {decision && !choosing && <div className="mt-4 rounded-2xl bg-[#f6f3fd] px-3.5 py-3 text-[13px] dark:bg-white/[0.05]">
      <p className="flex items-center gap-2 font-semibold text-slate-900 dark:text-slate-900">
        {(() => { const Icon = DECISION_ICON[decision.decision]; return <Icon aria-hidden className="size-4 text-[#5532c9] dark:text-[#c9bcff]" />; })()}
        {DECISIONS[decision.decision].done}</p>
      <p className={cn("mt-0.5 text-xs", muted)}>{[decision.by, decision.at].filter(Boolean).join(" · ")}</p>
      {decision.remark && <p className="mt-1.5 whitespace-pre-line text-xs text-slate-700 dark:text-slate-700">{decision.remark}</p>}
    </div>}
    {decision && !choosing && view.can_decide && <div className="mt-3 flex flex-wrap gap-2">
      {decision.decision === "next_round" && !booked && <button type="button" disabled={busy} onClick={() => void openBooking()} className={buttonClass({ size: "sm" })}>
        {busy ? <Spinner /> : <CalendarPlus data-button-icon aria-hidden />}Schedule the next round</button>}
      {decision.decision === "offer" && <button type="button" onClick={() => setOffering(true)} className={buttonClass({ size: "sm" })}>
        <Handshake data-button-icon aria-hidden />Open the offer</button>}
      <button type="button" onClick={edit} className={buttonClass({ variant: "secondary", size: "sm" })}>Change decision</button>
    </div>}
    {booked && <Alert tone="success" className="mt-3">{booked}</Alert>}

    {choosing && <div role="radiogroup" aria-labelledby="round-decision" className="mt-4 space-y-2">
      {(Object.keys(DECISIONS) as Decision[]).map(key => {
        const on = choice === key, danger = key === "reject", Icon = DECISION_ICON[key];
        return <div key={key} className={cn("rounded-2xl border transition", on
          ? danger ? "border-[#e8a19c] bg-[#fdf6f5] dark:border-[#f3a29c]/50 dark:bg-[#f3a29c]/[0.06]" : "border-[#c4b4f7] bg-[#faf8ff] dark:border-[#a594ff]/45 dark:bg-[#a594ff]/[0.07]"
          : "border-[#efeaf7] hover:border-[#ddd3f3] dark:border-white/10 dark:hover:border-white/20")}>
          <button type="button" role="radio" aria-checked={on} onClick={() => setChoice(key)}
            className="flex w-full items-center gap-3 rounded-2xl px-3.5 py-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]">
            <span aria-hidden className={cn("grid size-[18px] shrink-0 place-items-center rounded-full border-2",
              on ? danger ? "border-[#c0392b] dark:border-[#f3a29c]" : "border-[#5532c9] dark:border-[#a594ff]" : "border-slate-300 dark:border-white/25")}>
              {on && <span className={cn("size-2 rounded-full", danger ? "bg-[#c0392b] dark:bg-[#f3a29c]" : "bg-[#5532c9] dark:bg-[#a594ff]")} />}</span>
            <span className="min-w-0 flex-1">
              <span className="block text-[13.5px] font-semibold text-slate-900 dark:text-slate-900">{DECISIONS[key].label}</span>
              <span className={cn("block text-xs leading-5", muted)}>{DECISIONS[key].hint}</span></span>
            <Icon aria-hidden className={cn("size-4 shrink-0", on ? danger ? "text-[#c0392b] dark:text-[#f3a29c]" : "text-[#5532c9] dark:text-[#c9bcff]" : "text-slate-300 dark:text-white/25")} />
          </button>
          {on && <div className="space-y-2.5 px-3.5 pb-3.5">
            <label className="block"><span className="sr-only">Reason</span>
              <textarea value={remark} maxLength={2000} rows={2} onChange={e => setRemark(e.target.value)} placeholder="Reason (optional)" className={cn(textareaClass, "text-[13px]")} /></label>
            <div className="flex flex-wrap gap-2">
              <button type="button" disabled={busy} onClick={() => void save()} className={buttonClass({ variant: danger ? "danger" : "primary", size: "sm" })}>{busy && <Spinner />}{DECISION_ACTION[key]}</button>
              {decision && <button type="button" onClick={() => setEditing(false)} className={buttonClass({ variant: "secondary", size: "sm" })}>Cancel</button>}
            </div>
          </div>}
        </div>;
      })}
    </div>}
    {error && <Alert className="mt-3">{error}</Alert>}
    {booking && <InterviewDialog open applicationId={view.candidate.application_id} overview={booking} interview={null} busy={busy} error={error}
      onClose={() => setBooking(null)} onSave={input => void book(input)} />}
    {offering && <OfferDialog applicationId={view.candidate.application_id} onClose={() => setOffering(false)} />}
    {confirmDialog}
  </section>;
}

/** The form rates the technical questions and the behavioural competencies; until both are ready, say what is missing. */
function FormSetup({ view }: { view: FeedbackView }) {
  const { technical, hr } = view.choices!;
  return <section className={cn(card, "p-5")} aria-labelledby="form-setup">
    <h2 id="form-setup" className="text-[17px] font-semibold tracking-tight text-slate-900 dark:text-slate-900">The feedback form isn&apos;t ready yet</h2>
    <p className={cn("mt-1 max-w-2xl text-sm", muted)}>Interviewers rate the technical questions first, then the behavioural competencies. Both need to be set up for this vacancy.</p>
    <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-slate-700 dark:text-slate-700">
      {technical.reason && <li>{technical.reason}</li>}
      {hr.reason && <li>{hr.reason}</li>}
    </ul>
    <Link href={`/staff/vacancies?id=${view.interview.vacancy_id}&tab=interview`} className={buttonClass({ className: "mt-4" })}><Settings2 data-button-icon aria-hidden />Set up the Interview tab</Link>
  </section>;
}

function ShareDialog({ person, interviewId, google, days, onChange, onClose }: {
  person: PanelMember; interviewId: number; google: GoogleStatus; days: number; onChange: (view: FeedbackView) => void; onClose: () => void;
}) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState<"link" | "email" | "revoke" | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const canEmail = Boolean(person.email) && google.connected && google.gmail;
  const active = person.link.state === "active";
  const [confirm, confirmDialog] = useConfirm();

  async function run(kind: "link" | "email" | "revoke") {
    // Emailing goes out from the staff member's own Gmail, so they confirm the recipient first.
    if (kind === "email" && !(await confirm({
      title: `Email the feedback form to ${person.name}?`, confirmLabel: "Send email", icon: <GmailMark bare className="h-auto w-10" />, plainIcon: true,
      message: `Sends a personal feedback link to ${person.email} from your Gmail${google.email ? ` (${google.email})` : ""}.${active ? " The link they already have will stop working." : ""}`,
    }))) return;
    setBusy(kind); setError(""); setNote("");
    try {
      if (kind === "link") {
        const made = await feedbackApi.createLink(interviewId, person.key);
        const full = `${window.location.origin}${made.path}`;
        setUrl(full); onChange(made.feedback);
        const copied = await navigator.clipboard?.writeText(full).then(() => true, () => false);
        setNote(copied ? "Copied. Paste it into WhatsApp, Teams or an email." : "Copy the link below.");
      } else if (kind === "email") {
        const sent = await feedbackApi.emailLink(interviewId, person.key);
        setUrl(""); onChange(sent.feedback); setNote(`Sent to ${sent.sent_to} from ${sent.sent_from}.`);
      } else {
        setUrl(""); onChange(await feedbackApi.revokeLink(interviewId, person.key)); setNote("The link no longer works.");
      }
    } catch (e) { setError(message(e, "That didn't work. Try again.")); }
    finally { setBusy(null); }
  }

  return <Dialog open onClose={onClose} title={`Share the form with ${person.name}`} icon={<Link2 />} dismissible={busy === null}
    description="A personal link for this interview only. No sign-in is needed, and it shows no contact details or other interviewers' ratings.">
    <div className="space-y-3">
      {url && <div className="flex items-center gap-2 rounded-full border border-[#e7e1f3] bg-[#fcfbfe] py-1 pr-1 pl-4 dark:border-white/10 dark:bg-white/[0.04]">
        <input readOnly value={url} aria-label="Feedback link" onFocus={e => e.currentTarget.select()} className="min-w-0 flex-1 bg-transparent font-mono text-xs text-slate-600 outline-none dark:text-slate-700" />
        <button type="button" onClick={() => void navigator.clipboard?.writeText(url).then(() => setNote("Copied."))} className={buttonClass({ variant: "secondary", size: "sm" })}><Copy data-button-icon aria-hidden />Copy</button>
      </div>}
      {note && <p className="text-sm text-[#17805a] dark:text-[#7fd8b0]" role="status">{note}</p>}
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={busy !== null || !canEmail} onClick={() => void run("email")} className={buttonClass()}>
          {busy === "email" ? <Spinner /> : <Mail data-button-icon aria-hidden />}Send by email</button>
        <button type="button" disabled={busy !== null} onClick={() => void run("link")} className={buttonClass({ variant: "secondary" })}>
          {busy === "link" ? <Spinner /> : <Copy data-button-icon aria-hidden />}{url ? "New link" : "Copy link"}</button>
        {active && <button type="button" disabled={busy !== null} onClick={() => void run("revoke")} className={buttonClass({ variant: "ghost" })}>
          {busy === "revoke" && <Spinner />}Turn off link</button>}
      </div>
      <p className={cn("text-xs leading-5", muted)}>
        {!person.email ? `There is no email address for ${person.name}, so copy the link and send it yourself. `
          : !google.connected || !google.gmail ? "Connect Google on the Interviews page to send from your Gmail. " : `Sends from your Gmail to ${person.email}. `}
        A new link works for {days === 1 ? "1 day" : `${days} days`} and turns off any earlier one. Once {person.name} submits, it becomes read-only.
      </p>
    </div>
    {confirmDialog}
  </Dialog>;
}

