"use client";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { CalendarCheck, CalendarPlus, Check, Copy, ExternalLink, Eye, FileText, MapPin, PenLine, PenSquare, Users, Video, X } from "lucide-react";
import { SectionHeading } from "@/components/ui/section-heading";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { LiveBadge, LiveBar, liveAt, useNow } from "@/components/interview-live";
import { useConfirm } from "@/components/ui/dialog";
import { ActionMenu, type MenuAction } from "@/components/ui/menu";
import { GmailMark } from "@/components/ui/google-mark";
import { useCenterNotice, type CenterMessage } from "@/components/ui/center-notice";
import { SheetMark } from "@/components/ui/form-mark";
import { buttonClass, cn } from "@/components/ui/styles";
import { InterviewDialog } from "@/components/interview-dialog";
import { copyFormatted, currentPath, emailLabels, formatInterviewDuration, interviewApi, interviewSeconds, stateLabels, stubParts, type EmailContent, type GoogleStatus, type Interview, type InterviewInput, type InterviewOverview } from "@/lib/interviews";

/** Open a tab inside the click, then point it at a URL fetched afterwards, so pop-up blockers allow it. */
export async function openAfter(load: () => Promise<string>) {
  const tab = window.open("about:blank", "_blank");
  try {
    const url = await load();
    if (tab) { tab.opener = null; tab.location.href = url; } else window.open(url, "_blank", "noopener");
  } catch (error) { tab?.close(); throw error; }
}

/** Connect prompt for staff who have not linked Google yet; hidden until the server is set up. */
export function GoogleConnect({ google, compact = false }: { google: GoogleStatus; compact?: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!google.configured || (google.connected && google.gmail && google.calendar)) return null;
  const partial = google.connected;
  async function connect() {
    setBusy(true); setError("");
    try { await interviewApi.connectGoogle(currentPath()); } catch (e) { setError((e as Error).message); setBusy(false); }
  }
  return <div className={cn("flex flex-col gap-3 rounded-2xl bg-brand-50/70 p-4 ring-1 ring-inset ring-brand-100 sm:flex-row sm:items-center dark:bg-[#a594ff]/10 dark:ring-[#a594ff]/20", compact && "p-3.5")}>
    <div className="min-w-0 flex-1 text-sm">
      <p className="font-medium text-slate-900 dark:text-white">{partial ? "Allow Gmail and Calendar access" : "Connect your Google account"}</p>
      <p className="mt-0.5 text-xs leading-5 text-slate-600 dark:text-slate-500">{partial
        ? `Google did not grant every permission for ${google.email}. Connect again and allow Gmail drafts and Calendar events.`
        : "WeHire then saves interview emails as drafts in your Gmail and adds interviews to your Google Calendar with a Meet link. You still press Send yourself."}</p>
      {error && <p role="alert" className="mt-1.5 text-xs text-red-700">{error}</p>}
    </div>
    <button type="button" disabled={busy} onClick={() => void connect()} className={buttonClass({ size: "sm", className: "shrink-0" })}>{busy && <Spinner />}{partial ? "Connect again" : "Connect Google"}</button>
  </div>;
}

const sentTitle = { invite: "Invitation sent", reschedule: "Updated time sent", cancel: "Cancellation sent" } as const;

type Busy = "" | "send" | "draft" | "compose" | "copy" | "sent" | "preview" | "card";

const fact = "inline-flex min-w-0 max-w-full items-center gap-1.5 rounded-full bg-[#faf8ff] px-3 py-1.5 text-[13px] text-slate-700 ring-1 ring-inset ring-slate-200/80 dark:bg-white/5 dark:text-slate-600 dark:ring-white/10 [&>svg]:size-3.5 [&>svg]:shrink-0 [&>svg]:text-slate-500";

/**
 * One interview as a ticket: the date on a tear-off stub, details as pills, and a single "next step" strip
 * (send the email, or wait for documents). Everything else sits in the "More" menu.
 */
function InterviewCard({ interview, overview, onChange, onEdit, onNotice }: { interview: Interview; overview: InterviewOverview; onChange: (i: Interview, warning?: string | null) => void; onEdit: () => void; onNotice: (message: CenterMessage) => void }) {
  const [busy, setBusy] = useState<Busy>("");
  const [error, setError] = useState("");
  const [preview, setPreview] = useState<EmailContent | null>(null);
  const [confirm, confirmDialog] = useConfirm();
  const { google, candidate: { name: candidate, email } } = overview;
  const state = stateLabels[interview.state];
  const live = interview.status === "scheduled";
  const kind = interview.pending_email;
  const canDraft = google.connected && google.gmail;
  const canSend = !!(canDraft && email);
  const stub = stubParts(interview.starts_local);
  const waitingDocs = live && !kind && !!interview.invite_sent_at && interview.documents.length > 0 && !interview.documents_received_at;
  const overdue = interview.state === "documents_overdue";
  const duration = interviewSeconds(interview);
  const now = useNow(duration < 60 ? 1000 : undefined);
  const running = live && !kind ? liveAt(interview.starts_at, duration, now) : null;

  async function run(which: Busy, action: () => Promise<void>) {
    setBusy(which); setError("");
    try { await action(); } catch (e) { setError((e as Error).message); } finally { setBusy(""); }
  }
  const save = (which: Busy, action: () => Promise<{ interview: Interview; warning?: string | null }>) =>
    run(which, async () => { const saved = await action(); onChange(saved.interview, saved.warning); });

  const draft = () => run("draft", () => openAfter(async () => {
    const result = await interviewApi.draft(interview.id);
    onChange(result.interview);
    onNotice({ title: "Draft saved in your Gmail", text: "Check it and press Send there, then come back and mark it as sent.", sticky: true });
    return result.url;
  }));
  const compose = () => run("compose", () => openAfter(async () => {
    const content = await interviewApi.email(interview.id);
    onNotice({ title: "Gmail opened", text: "The email is there in plain text. Send it, then come back and mark it as sent.", sticky: true });
    return content.compose_url;
  }));
  const copy = () => run("copy", async () => {
    await copyFormatted(await interviewApi.email(interview.id));
    onNotice({ title: "Email copied", text: "Paste it into a new Gmail message to the candidate and send it, then mark it as sent here.", sticky: true });
  });
  const togglePreview = () => preview ? setPreview(null) : run("preview", async () => setPreview(await interviewApi.email(interview.id)));
  const sent = () => save("sent", () => interviewApi.sent(interview.id));
  const documents = (received: boolean) => save("card", () => interviewApi.documents(interview.id, received));
  async function send() {
    if (!kind) return;
    if (!(await confirm({ title: `Send the ${emailLabels[kind]}?`, confirmLabel: "Send email", icon: <GmailMark bare className="h-auto w-10" />, plainIcon: true,
      message: `Sends it to ${email} from your Gmail (${google.email}), exactly as in the preview. It appears in your Gmail Sent folder and replies come to you.` }))) return;
    await run("send", async () => {
      const result = await interviewApi.send(interview.id, kind);
      setPreview(null);
      onNotice({ title: sentTitle[kind], text: `Sent to ${result.sent_to} from ${result.sent_from}. A copy is in your Gmail Sent folder.` });
      onChange(result.interview);
    });
  }
  async function cancel() {
    const informed = !!interview.invite_sent_at;
    if (!(await confirm({ title: "Cancel this interview?", tone: "danger", confirmLabel: "Cancel interview",
      message: informed ? "The candidate already has the invitation, so WeHire prepares a cancellation email for you to send. A linked calendar event is removed." : "The invitation was not sent yet, so the candidate is not told. A linked calendar event is removed." }))) return;
    await save("card", () => interviewApi.cancel(interview.id, informed));
  }

  // Shown in the strip when Gmail sending is not available, or a draft is waiting in Gmail.
  const markVisible = !!kind && (!canSend || !!interview.gmail_draft);
  const actions: MenuAction[] = [
    ...(kind ? [
      ...(canDraft ? [{ label: interview.gmail_draft ? "Update Gmail draft" : "Create Gmail draft", icon: <PenLine />, onSelect: () => void draft() }] : []),
      ...(canSend ? [{ label: "Copy formatted email", icon: <Copy />, onSelect: () => void copy() }] : []),
      { label: "Open in Gmail", icon: <ExternalLink />, onSelect: () => void compose() },
      ...(markVisible ? [] : [{ label: "Mark as sent", icon: <Check />, onSelect: () => void sent() }]),
    ] : []),
    ...(live && interview.documents_received_at ? [{ label: "Documents not received yet", icon: <FileText />, onSelect: () => void documents(false) }] : []),
    ...(live ? [
      { label: "Edit or reschedule", icon: <PenSquare />, onSelect: onEdit, separatorBefore: !!kind },
      { label: "Cancel interview", icon: <X />, tone: "danger" as const, onSelect: () => void cancel() },
    ] : []),
  ];

  const where = interview.mode === "online"
    ? interview.meeting_link
      ? <a href={interview.meeting_link} target="_blank" rel="noreferrer" className={cn(fact, "font-medium text-brand-700 hover:ring-brand-200 dark:text-[#cfc6ff]")}><Video aria-hidden /><span className="truncate">{interview.meeting_link.replace(/^https:\/\//, "")}</span></a>
      : <span className={cn(fact, "text-slate-500")}><Video aria-hidden />Meeting link to be added</span>
    : <span className={fact}><MapPin aria-hidden /><span className="truncate">{interview.location}</span></span>;

  return <li id={`interview-${interview.id}`} className={cn("grid scroll-mt-24 overflow-hidden rounded-3xl bg-white ring-1 ring-inset ring-slate-200/80 transition-shadow sm:grid-cols-[9.5rem_1fr] dark:bg-white/[0.03] dark:ring-white/10", !live && !kind && "opacity-75")}>
    <div className={cn("relative flex items-center gap-4 px-5 py-4 text-white sm:flex-col sm:justify-center sm:gap-0 sm:px-4 sm:py-6 sm:text-center",
      "sm:after:absolute sm:after:inset-y-3.5 sm:after:right-0 sm:after:border-r-2 sm:after:border-dashed sm:after:border-white/35",
      live ? "bg-linear-160 from-[#7b5cf0] to-[#4c2fb8]" : "bg-linear-160 from-[#8f8697] to-[#6b6373] dark:from-[#4a4553] dark:to-[#302c37]")}>
      <div className="sm:contents">
        <p className="text-[11px] font-bold tracking-wide text-white/80">{stub.month} {stub.year}</p>
        <p className="text-4xl font-bold leading-none tabular-nums sm:my-1 sm:text-[2.75rem]">{stub.day}</p>
        <p className="text-[13px] text-white/85">{stub.weekday}</p>
      </div>
      <p className="ml-auto rounded-full bg-white/15 px-3 py-1 text-[13px] font-semibold whitespace-nowrap tabular-nums sm:mt-3 sm:ml-0">{stub.time}<span className="font-normal text-white/75"> · {formatInterviewDuration(duration)}</span></p>
    </div>

    <div className="min-w-0 space-y-3.5 p-4 sm:p-5">
      <div className="flex flex-wrap items-center gap-2">
        <p className="mr-auto text-base font-semibold tracking-tight text-slate-900 dark:text-white">{interview.round_name}</p>
        {running ? <LiveBadge live={running} /> : <Badge tone={state.tone} dot>{state.label}</Badge>}
        {live && <Link href={`/staff/interviews/${interview.id}/prep`} className={buttonClass({ variant: "lavender", size: "sm" })}><SheetMark />Prep sheet</Link>}
        {!kind && actions.length > 0 && <ActionMenu label={`More actions for ${interview.round_name}`} actions={actions} disabled={!!busy} />}
      </div>
      {running && <LiveBar live={running} />}
      <p className="sr-only">{interview.starts_display}, {formatInterviewDuration(duration)}</p>
      <div className="flex flex-wrap gap-2">
        {where}
        <span className={fact}><Users aria-hidden /><span className="truncate">{interview.interviewers.map(p => p.role ? `${p.name} (${p.role})` : p.name).join(", ")}</span></span>
        {interview.documents.length > 0 && <span className={fact}><FileText aria-hidden />{interview.documents_received_at
          ? "Documents received" : `${interview.documents.length} ${interview.documents.length === 1 ? "document" : "documents"}${interview.documents_due_display ? ` by ${interview.documents_due_display}` : ""}`}</span>}
        {interview.calendar.linked && <span className={fact}><CalendarCheck aria-hidden />In {interview.calendar.mine ? "Google Calendar" : `${interview.calendar.owner}'s calendar`}</span>}
      </div>

      {kind && <div className="flex flex-col gap-3 rounded-2xl bg-brand-50 p-3 sm:flex-row sm:items-center sm:pl-4 dark:bg-[#a594ff]/10">
        <div className="min-w-0 flex-1 text-sm">
          <p className="font-semibold text-slate-900 dark:text-white">Send the {emailLabels[kind]} to {candidate || "the candidate"}</p>
          <p className="mt-0.5 text-xs leading-5 text-slate-600 dark:text-slate-500">{canSend
            ? interview.gmail_draft ? "A draft is waiting in your Gmail. Send it there and mark it as sent, or send this version now." : `Sent from your Gmail${kind === "cancel" ? "" : ", with the calendar file attached"}.`
            : canDraft ? "There is no email address for this candidate. Copy the email, send it yourself, then mark it as sent."
              : "Copy the formatted email into Gmail and send it, then mark it as sent."}</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <button type="button" disabled={!!busy} aria-expanded={!!preview} onClick={() => void togglePreview()} className={buttonClass({ variant: "ghost", size: "sm" })}>{busy === "preview" ? <Spinner /> : <Eye data-button-icon aria-hidden />}{preview ? "Hide preview" : "Preview"}</button>
          {markVisible && <button type="button" disabled={!!busy} onClick={() => void sent()} className={buttonClass({ variant: "secondary", size: "sm" })}>{busy === "sent" ? <Spinner /> : <Check data-button-icon aria-hidden />}Mark as sent</button>}
          {canSend
            ? <button type="button" disabled={!!busy} onClick={() => void send()} className={buttonClass({ size: "sm" })}>{busy === "send" ? <Spinner /> : <GmailMark bare />}Send from my Gmail</button>
            : <button type="button" disabled={!!busy} onClick={() => void copy()} className={buttonClass({ size: "sm" })}>{busy === "copy" ? <Spinner /> : <Copy data-button-icon aria-hidden />}Copy formatted email</button>}
          <ActionMenu label="More ways to send, and interview actions" actions={actions} disabled={!!busy}
            triggerClassName="rounded-full bg-white text-slate-600 ring-1 ring-inset ring-slate-200 hover:text-slate-900 hover:ring-slate-300 dark:bg-white/10 dark:text-slate-600 dark:ring-white/15" />
        </div>
      </div>}

      {waitingDocs && <div className={cn("flex flex-col gap-3 rounded-2xl p-3 sm:flex-row sm:items-center sm:pl-4", overdue ? "bg-red-50 dark:bg-red-400/10" : "bg-amber-50/80 dark:bg-amber-400/10")}>
        <div className="min-w-0 flex-1 text-sm">
          <p className="font-semibold text-slate-900 dark:text-white">{overdue ? "Documents overdue" : `Waiting for documents from ${candidate || "the candidate"}`}</p>
          <p className="mt-0.5 text-xs leading-5 text-slate-600 dark:text-slate-500">{interview.documents.join(", ")}{interview.documents_due_display ? ` · ${overdue ? "were due" : "due"} ${interview.documents_due_display}` : ""}</p>
        </div>
        <button type="button" disabled={!!busy} onClick={() => void documents(true)} className={buttonClass({ variant: "secondary", size: "sm", className: "self-start sm:self-auto" })}>{busy === "card" ? <Spinner /> : <Check data-button-icon aria-hidden />}Mark as received</button>
      </div>}

      {error && <Alert>{error}</Alert>}
      {preview && <div className="overflow-hidden rounded-xl ring-1 ring-slate-200 dark:ring-white/10">
        <p className="border-b border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600 dark:border-white/10 dark:bg-white/5 dark:text-slate-500"><span className="font-medium">To:</span> {preview.to || "No email on file"} <span className="mx-1.5 text-slate-300">|</span><span className="font-medium">Subject:</span> {preview.subject}</p>
        <iframe title="Email preview" sandbox="" srcDoc={preview.html} className="h-[28rem] w-full bg-white" />
      </div>}
    </div>
    {confirmDialog}
  </li>;
}

/**
 * Interviews on the review page: shown once the application is shortlisted (or already has interviews).
 * Scheduling, the candidate email and the documents check all happen here.
 */
export function InterviewPanel({ applicationId, decision }: { applicationId: number; decision?: string }) {
  const [overview, setOverview] = useState<InterviewOverview | null>(null);
  const [error, setError] = useState("");
  const [warning, setWarning] = useState("");
  const [notify, noticeWindow] = useCenterNotice();
  const [editing, setEditing] = useState<Interview | "new" | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState("");

  const load = useCallback(() => interviewApi.overview(applicationId).then(setOverview, e => setError((e as Error).message)), [applicationId]);
  // Reload when the decision changes, so Shortlist shows the Schedule button straight away.
  useEffect(() => { void load(); }, [load, decision]);
  // Opened with ?interview=ID (Pipeline, Interviews tab): scroll to that interview once it is listed, and ring it briefly.
  // The page above keeps loading (resume, screening, reloads of this list), so the position is checked again for a few
  // seconds and corrected if the card was pushed away, until the user scrolls themselves. The timers are not tied to
  // the effect, because a reload of the list would otherwise cancel them.
  const focused = useRef(false);
  const timers = useRef<number[]>([]);
  useEffect(() => () => timers.current.forEach(t => window.clearTimeout(t)), []);
  useEffect(() => {
    if (!overview || focused.current) return;
    const wanted = new URLSearchParams(window.location.search).get("interview");
    if (!wanted || !document.getElementById(`interview-${wanted}`)) return;
    focused.current = true;
    let stopped = false;
    const stop = () => { stopped = true; };
    for (const type of ["wheel", "touchstart", "keydown"]) window.addEventListener(type, stop, { once: true, passive: true });
    const card = () => document.getElementById(`interview-${wanted}`);
    const align = () => {
      const el = card();
      // scroll-mt-24 leaves 96px for the sticky header; leave it alone if it is already about there.
      if (stopped || !el || Math.abs(el.getBoundingClientRect().top - 96) < 48) return;
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    };
    timers.current.push(window.setTimeout(() => {
      align();
      const el = card();
      el?.classList.add("ring-2", "ring-[#9b85f5]");
      timers.current.push(window.setTimeout(() => card()?.classList.remove("ring-2", "ring-[#9b85f5]"), 2600));
    }, 300));
    for (const at of [1200, 2400, 4000]) timers.current.push(window.setTimeout(align, at));
  }, [overview]);

  if (error) return <Alert>{error}</Alert>;
  if (!overview || (!overview.items.length && !overview.can_schedule)) return null;

  const replace = (interview: Interview, notice?: string | null) => {
    setOverview(o => o && { ...o, items: o.items.some(i => i.id === interview.id) ? o.items.map(i => i.id === interview.id ? interview : i) : [...o.items, interview] });
    setWarning(notice ?? "");
  };
  async function save(input: InterviewInput) {
    setSaving(true); setSaveError("");
    try {
      const saved = editing && editing !== "new" ? await interviewApi.update(editing.id, input) : await interviewApi.schedule(applicationId, input);
      const updating = editing && editing !== "new";
      replace(saved.interview, saved.warning);
      setEditing(null);
      void load();
      const pending = saved.interview.pending_email;
      notify({ title: updating ? "Interview updated" : "Interview scheduled",
        text: pending ? `Next, send the ${emailLabels[pending]} to ${overview?.candidate.name || "the candidate"}.` : `${saved.interview.starts_display}.` });
    } catch (e) { setSaveError((e as Error).message); } finally { setSaving(false); }
  }

  const upcoming = overview.items.filter(i => i.status === "scheduled").length;
  return <div className="space-y-4 pt-2">
    <SectionHeading title="Interviews" status={overview.items.length ? `${upcoming} scheduled` : "Shortlisted, not scheduled yet"} tone={overview.items.length ? "neutral" : "success"} />
    <GoogleConnect google={overview.google} compact />
    {warning && <Alert tone="warning">{warning}</Alert>}
    {overview.items.length > 0 && <ol className="space-y-4">{overview.items.map(i => <InterviewCard key={i.id} interview={i} overview={overview} onChange={replace} onNotice={notify} onEdit={() => { setSaveError(""); setEditing(i); }} />)}</ol>}
    {overview.can_schedule && (overview.items.length
      ? <button type="button" onClick={() => { setSaveError(""); setEditing("new"); }}
        className="flex w-full items-center gap-2.5 rounded-2xl border-[1.5px] border-dashed border-brand-200 bg-white/40 px-4 py-3.5 text-left text-sm font-semibold text-brand-700 transition hover:border-brand-300 hover:bg-brand-50/60 dark:border-[#a594ff]/30 dark:bg-white/[0.02] dark:text-[#cfc6ff] dark:hover:bg-[#a594ff]/10">
        <CalendarPlus aria-hidden className="size-4" />Schedule another interview</button>
      : <button type="button" onClick={() => { setSaveError(""); setEditing("new"); }} className={buttonClass()}><CalendarPlus data-button-icon aria-hidden />Schedule interview</button>)}
    {editing && <InterviewDialog key={editing === "new" ? "new" : editing.id} open applicationId={applicationId} overview={overview} interview={editing === "new" ? null : editing}
      busy={saving} error={saveError} onClose={() => setEditing(null)} onSave={input => void save(input)} />}
    {noticeWindow}
  </div>;
}
