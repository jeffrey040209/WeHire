"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Clock, Copy, Link2, Lock, Mail, Settings2 } from "lucide-react";
import { OverallBar, ScoreSheet, missing, progress, showMissing, type SheetValue } from "@/components/feedback-sheet";
import { CandidatePhoto } from "@/components/ui/candidate-photo";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { SheetMark } from "@/components/ui/form-mark";
import { buttonClass, cn } from "@/components/ui/styles";
import { LEAVE, feedbackApi, type FeedbackForm, type FeedbackView, type FormKind, type PanelMember } from "@/lib/interview-feedback";
import type { GoogleStatus } from "@/lib/interviews";
import { useLeaveGuard } from "@/lib/use-leave-guard";
import { levelLabel } from "@/lib/vacancies";

const muted = "text-slate-500 dark:text-[#a9a3b5]";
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
  if (person.status === "submitted" || state === "none") return null;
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
  const [choosing, setChoosing] = useState(false);
  // Unsaved ratings on the open sheet: leaving the page, or switching interviewer or form, asks first.
  const [unsaved, setUnsaved] = useState(false);
  const [confirmLeave, leaveDialog] = useConfirm();
  useLeaveGuard(unsaved, proceed => void confirmLeave(LEAVE).then(leave => { if (leave) proceed(); }));
  const guarded = (go: () => void) => void (unsaved ? confirmLeave({ ...LEAVE, title: "Switch without saving?", confirmLabel: "Switch without saving" }) : Promise.resolve(true))
    .then(ok => { if (ok) { setUnsaved(false); go(); } });
  const load = useCallback(() => feedbackApi.get(interviewId).then(next => { setView(next); setError(""); },
    e => setError(message(e, "The feedback could not be loaded."))), [interviewId]);
  useEffect(() => { void load(); }, [load]);

  if (!view) return error ? <Alert className="mt-6">{error}</Alert>
    : <div className={cn("mt-8 flex items-center gap-2 text-sm", muted)}><Spinner />Loading the feedback…</div>;

  const accept = (next: FeedbackView) => { setView(next); setError(""); setChoosing(false); };
  const form = view.form;
  const level = form?.level ?? view.choices?.level ?? "";
  const selectedKey = picked ?? (form ? view.me : null);
  const selected = view.panel.find(p => p.key === selectedKey) ?? null;
  const mine = view.panel.find(p => p.is_me);

  return <div className="mt-5 space-y-4">
    <header className={cn(card, "flex flex-wrap items-center gap-x-4 gap-y-3 px-5 py-4")}>
      <CandidatePhoto applicationId={view.candidate.application_id} email={view.candidate.name} size="lg" />
      <div className="min-w-0 flex-1 basis-64">
        <h1 className="text-lg font-semibold tracking-tight text-slate-900 dark:text-[#f4f1fa]">{view.candidate.name}</h1>
        <p className={cn("text-sm", muted)}>{[view.role.title, levelLabel(level), view.interview.round_name].filter(Boolean).join(" · ")}</p>
      </div>
      <p className={cn("flex items-center gap-1.5 text-[13px]", muted)}><Clock aria-hidden className="size-4" />{view.interview.starts_display}</p>
      {mine && <StatusBadge status={mine.status} />}
      <Link href={`/staff/interviews/${interviewId}/prep`} className={buttonClass({ variant: "lavender", size: "sm" })}><SheetMark />Prep sheet</Link>
    </header>

    {error && <Alert>{error}</Alert>}
    {view.interview.status === "cancelled" && <Alert tone="info">This interview was cancelled, so there is no feedback to give.</Alert>}

    {(!form || choosing) && view.choices && view.can_manage
      ? <FormChooser view={view} interviewId={interviewId} onChosen={accept} onCancel={form ? () => setChoosing(false) : undefined} />
      : !form && <Alert tone="info">The feedback form for this interview hasn&apos;t been chosen yet.</Alert>}

    {form && !choosing && <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <div className="min-w-0 space-y-3">
        {!view.open && <Alert tone="info">Feedback opens when the interview starts: {view.opens_at}. You can look through the form now.</Alert>}
        {form.outdated && <Alert tone="info">This form uses the questions from when it was set up. The Question Bank has changed since, but saved ratings stay tied to the questions that were asked.</Alert>}
        {selected
          ? selected.visible && selected.feedback
            ? <PersonSheet key={`${selected.key}:${selected.feedback.revision}`} person={selected} form={form} interviewId={interviewId} onSaved={accept} onError={setError} onDirty={setUnsaved} />
            : <div className={cn(card, "flex items-start gap-3 px-5 py-4 text-sm text-slate-700 dark:text-[#d9d3e6]")}><Lock aria-hidden className="mt-0.5 size-4 shrink-0" />
                {selected.name}&apos;s ratings stay hidden until you submit your own feedback.</div>
          : <div className={cn(card, "px-5 py-6 text-sm", muted)}>Choose someone on the panel to see or enter their feedback.</div>}
        {view.hidden > 0 && <p className={cn("flex items-center gap-2 px-1 text-[13px]", muted)}><Lock aria-hidden className="size-3.5" />
          {view.hidden === 1 ? "1 other rating is" : `${view.hidden} other ratings are`} hidden until you submit yours, so your scores stay your own.</p>}
      </div>
      <PanelCard view={view} selectedKey={selected?.key ?? null} onSelect={key => guarded(() => setPicked(key))} onShare={setSharing} onChangeForm={() => guarded(() => setChoosing(true))} />
    </div>}

    {sharing && <ShareDialog key={sharing.key} person={sharing} interviewId={interviewId} google={view.google}
      onChange={next => { setView(next); setSharing(next.panel.find(p => p.key === sharing.key) ?? null); }} onClose={() => setSharing(null)} />}
    {leaveDialog}
  </div>;
}

function PanelCard({ view, selectedKey, onSelect, onShare, onChangeForm }: {
  view: FeedbackView; selectedKey: string | null; onSelect: (key: string) => void; onShare: (person: PanelMember) => void; onChangeForm: () => void;
}) {
  const submitted = view.panel.filter(p => p.status === "submitted").length;
  const form = view.form as FeedbackForm;
  const kind = form.kind === "both" ? "Technical + Behavioural" : form.kind === "technical" ? "Technical questions" : "Behavioural";
  return <aside className={cn(card, "p-4 lg:sticky lg:top-4")} aria-label="Interview panel">
    <div className="flex items-center justify-between gap-2 px-1">
      <h2 className="text-[15px] font-semibold text-slate-900 dark:text-[#f4f1fa]">Panel</h2>
      <Badge tone="brand">{submitted} of {view.panel.length} in</Badge>
    </div>
    <ul className="mt-2 divide-y divide-[#efeaf7] dark:divide-white/[0.07]">
      {view.panel.map((person, index) => {
        const on = person.key === selectedKey;
        const note = linkText(person);
        const canShare = view.can_manage && !person.is_me && !person.removed && person.status !== "submitted";
        return <li key={person.key} className="py-2.5">
          <div className={cn("flex items-center gap-2.5 rounded-2xl px-1.5 py-1", on && "bg-[#f6f3fd] dark:bg-white/[0.05]")}>
            <Avatar name={person.name} index={index} />
            <button type="button" onClick={() => onSelect(person.key)} aria-pressed={on} className="min-w-0 flex-1 rounded-lg text-left outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]">
              <span className="block truncate text-[13.5px] font-semibold text-slate-900 dark:text-[#f4f1fa]">{person.is_me ? `${person.name} (you)` : person.name}</span>
              <span className={cn("block truncate text-xs", muted)}>{[person.role, person.removed && "no longer on the panel"].filter(Boolean).join(" · ")}</span>
            </button>
            <StatusBadge status={person.status} />
          </div>
          {(note || person.via === "hr" || person.via === "link" || canShare) && <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 pl-[2.9rem] text-xs">
            {person.via === "hr" && person.entered_by && <span className={muted}>Entered by {person.entered_by}</span>}
            {person.via === "link" && <span className={muted}>Through the shared link</span>}
            {note && <span className={muted}>{note}</span>}
            {canShare && <button type="button" onClick={() => onShare(person)} className="inline-flex items-center gap-1 font-semibold text-[#4c2fb8] outline-none hover:underline focus-visible:ring-2 focus-visible:ring-[#b9a6f5] dark:text-[#d6ceff]">
              <Link2 aria-hidden className="size-3.5" />Share form</button>}
          </div>}
        </li>;
      })}
    </ul>
    <div className={cn("mt-2 flex flex-wrap items-center justify-between gap-2 border-t border-[#efeaf7] px-1 pt-3 text-xs dark:border-white/[0.07]", muted)}>
      <span>{kind}{form.level ? ` · ${levelLabel(form.level)}` : ""}</span>
      {view.can_change_form && <button type="button" onClick={onChangeForm} className="font-semibold text-[#4c2fb8] hover:underline dark:text-[#d6ceff]">Change form</button>}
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
      <h2 className="text-[15px] font-semibold text-slate-900 dark:text-[#f4f1fa]">{person.is_me ? "Your feedback" : `${person.name}'s feedback`}</h2>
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

const KIND_TEXT: Record<FormKind, { title: string; body: string }> = {
  technical: { title: "Technical questions", body: "Rate the level's technical questions, with model answers and key points." },
  hr: { title: "Behavioural", body: "Rate the vacancy's approved behavioural competencies." },
  both: { title: "Both", body: "Technical questions first, then the behavioural competencies." },
};

function FormChooser({ view, interviewId, onChosen, onCancel }: { view: FeedbackView; interviewId: number; onChosen: (view: FeedbackView) => void; onCancel?: () => void }) {
  const choices = view.choices!;
  const reason = (kind: FormKind) => kind === "both" ? choices.technical.reason ?? choices.hr.reason : choices[kind].reason;
  const detail = (kind: FormKind) => {
    const level = levelLabel(choices.level);
    const technical = `${choices.technical.count} ${level ? `${level} ` : ""}question${choices.technical.count === 1 ? "" : "s"}`;
    const hr = `${choices.hr.count} competenc${choices.hr.count === 1 ? "y" : "ies"}`;
    return kind === "technical" ? technical : kind === "hr" ? hr : `${technical} and ${hr}`;
  };
  const current = view.form?.kind;
  const [kind, setKind] = useState<FormKind | null>(() => {
    const start = current ?? choices.suggested;
    return start && !reason(start) ? start : null;
  });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Nothing to rate yet (the interview was booked before the vacancy's Interview tab was set up): send HR there.
  const none = (["technical", "hr", "both"] as FormKind[]).every(option => reason(option));
  const missing = Boolean(choices.technical.reason || choices.hr.reason);
  const setupHref = `/staff/vacancies?id=${view.interview.vacancy_id}&tab=interview`;
  async function choose() {
    if (!kind) return;
    setBusy(true); setError("");
    try { onChosen(await feedbackApi.chooseForm(interviewId, kind)); }
    catch (e) { setError(message(e, "The form could not be chosen.")); }
    finally { setBusy(false); }
  }
  return <section className={cn(card, "p-5")} aria-labelledby="form-chooser">
    <h2 id="form-chooser" className="text-[15px] font-semibold text-slate-900 dark:text-[#f4f1fa]">What should the interviewers rate?</h2>
    <p className={cn("mt-1 max-w-2xl text-sm", muted)}>Every interviewer on this round rates the same list. You can change it until someone saves feedback.</p>
    <div role="radiogroup" aria-labelledby="form-chooser" className="mt-4 grid gap-2.5 md:grid-cols-3">
      {(["technical", "hr", "both"] as FormKind[]).map(option => {
        const why = reason(option);
        const on = kind === option;
        return <button key={option} type="button" role="radio" aria-checked={on} disabled={Boolean(why)} onClick={() => setKind(option)}
          className={cn("rounded-2xl border p-4 text-left transition outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5] disabled:cursor-not-allowed",
            on ? "border-[#5b3bd0] bg-[#f0ebff] shadow-[inset_0_0_0_1px_#5b3bd0] dark:border-[#a594ff] dark:bg-[#a594ff]/15 dark:shadow-[inset_0_0_0_1px_#a594ff]"
              : "border-[#e7e1f3] bg-white hover:border-[#cfc6e4] disabled:opacity-60 dark:border-white/10 dark:bg-white/[0.03]")}>
          <span className="flex items-center gap-2 text-[14px] font-semibold text-slate-900 dark:text-[#f4f1fa]">{KIND_TEXT[option].title}
            {choices.suggested === option && !why && <Badge tone="brand">Suggested</Badge>}</span>
          <span className={cn("mt-1 block text-[13px] leading-5", muted)}>{why ?? `${KIND_TEXT[option].body} ${detail(option)}.`}</span>
        </button>;
      })}
    </div>
    {error && <Alert className="mt-3">{error}</Alert>}
    <div className="mt-4 flex flex-wrap gap-2">
      {none
        ? <Link href={setupHref} className={buttonClass()}><Settings2 data-button-icon aria-hidden />Set up interview questions</Link>
        : <button type="button" disabled={!kind || busy || kind === current} onClick={() => void choose()} className={buttonClass()}>{busy && <Spinner />}Use this form</button>}
      {!none && missing && <Link href={setupHref} className={buttonClass({ variant: "secondary" })}>Set up the rest</Link>}
      {onCancel && <button type="button" onClick={onCancel} className={buttonClass({ variant: "secondary" })}>Cancel</button>}
    </div>
  </section>;
}

function ShareDialog({ person, interviewId, google, onChange, onClose }: {
  person: PanelMember; interviewId: number; google: GoogleStatus; onChange: (view: FeedbackView) => void; onClose: () => void;
}) {
  const [url, setUrl] = useState("");
  const [busy, setBusy] = useState<"link" | "email" | "revoke" | null>(null);
  const [note, setNote] = useState("");
  const [error, setError] = useState("");
  const canEmail = Boolean(person.email) && google.connected && google.gmail;
  const active = person.link.state === "active";

  async function run(kind: "link" | "email" | "revoke") {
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
        <input readOnly value={url} aria-label="Feedback link" onFocus={e => e.currentTarget.select()} className="min-w-0 flex-1 bg-transparent font-mono text-xs text-slate-600 outline-none dark:text-[#d9d3e6]" />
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
        A new link works for 14 days and turns off any earlier one. Once {person.name} submits, it becomes read-only.
      </p>
    </div>
  </Dialog>;
}

