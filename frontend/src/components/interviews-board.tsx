"use client";
import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useSearchParams } from "next/navigation";
import { CalendarClock, CalendarPlus, Check, Copy, MapPin, Video } from "lucide-react";
import { Alert, Badge, Skeleton, Spinner, type BadgeTone } from "@/components/ui/feedback";
import { useConfirm } from "@/components/ui/dialog";
import { useCenterNotice, type CenterMessage } from "@/components/ui/center-notice";
import { FormMark, SheetMark } from "@/components/ui/form-mark";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { whatsappNumber } from "@/components/ui/phone-link";
import { GoogleConnect } from "@/components/interview-panel";
import { InterviewDialog } from "@/components/interview-dialog";
import { GmailMark, GoogleMark, GoogleMeetMark } from "@/components/ui/google-mark";
import { copyFormatted, emailLabels, formatInterviewDuration, interviewApi, interviewSeconds, type GoogleStatus, type Interview, type InterviewInput, type InterviewOverview } from "@/lib/interviews";
import { DECISIONS, type Decision } from "@/lib/interview-feedback";
import { adminRequest as request } from "@/lib/admin-api";
import { WhatsAppMark } from "@/components/ui/social-mark";
import { LiveBadge, LiveBar, liveAt, useNow } from "@/components/interview-live";

type Row = Interview & { candidate: { name: string; email: string | null; phone: string | null }; vacancy: { id: number; title: string; status: string };
  feedback?: { form: boolean; submitted: number; total: number; decision: Decision | null } | null;
  /** The candidate's latest staff decision is still shortlist, so another round can be booked. */
  shortlisted?: boolean };
type Listing = { items: Row[]; google: GoogleStatus };
type Tone = "brand" | "amber" | "red";
/** stub: the three lines on the coloured date stub, e.g. ["TOMORROW", "23", "10:00"]. */
type Task = { row: Row; tone: Tone; title: string; detail: string; kind: "email" | "documents" | "soon" | "feedback" | "next_round"; rank: number; stub: [string, string, string] };

const flags: Record<string, { tone: "success" | "warning" | "info" | "danger"; text: string }> = {
  connected: { tone: "success", text: "Google connected. Interview emails can now be sent from your Gmail, with calendar events and Meet links." },
  partial: { tone: "warning", text: "Google connected, but not every permission was allowed. Connect again and tick Gmail and Calendar." },
  denied: { tone: "info", text: "Google connection cancelled. Nothing was changed." },
  failed: { tone: "danger", text: "Google connection did not complete. Try again." },
  invalid: { tone: "danger", text: "That Google sign-in link expired or came from another session. Start again here." },
};

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "Wed 23 Dec, 10:00 AM" from the Malaysia-time "YYYY-MM-DDTHH:MM" the API sends, without shifting timezones. */
function shortWhen(local: string, withTime = true) {
  const [date, time] = local.split("T");
  const [y, m, d] = date.split("-").map(Number);
  const day = DAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  const [h, min] = time.split(":").map(Number);
  return `${day} ${d} ${MONTHS[m - 1]}${withTime ? `, ${h % 12 || 12}:${String(min).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}` : ""}`;
}
const malaysiaToday = () => new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kuala_Lumpur" }).format(new Date());
const addDays = (iso: string, n: number) => new Date(Date.parse(`${iso}T00:00:00Z`) + n * 86_400_000).toISOString().slice(0, 10);
const daysBetween = (from: string, to: string) => Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);
/** The stub's date lines for a "YYYY-MM-DD[THH:MM]" value: month or a label on top, the day, then the time or month. */
function stubFor(local: string, top?: string, bottom?: string): [string, string, string] {
  const [y, m, d] = local.slice(0, 10).split("-").map(Number);
  return [top ?? MONTHS[m - 1].toUpperCase(), String(d), bottom ?? (local.length > 10 ? local.slice(11, 16) : String(y))];
}
const reviewHref = (row: Row) => `/staff/resumes?vacancy_id=${row.vacancy_id}&application_id=${row.application_id}`;
/** The candidate's review page, scrolled to this interview's card (highlighted there). */
const interviewHref = (row: Row) => `${reviewHref(row)}&interview=${row.id}`;
const isMeet = (link: string) => /^https:\/\/meet\.google\.com\//i.test(link);
/** Dark mode: secondary and ghost actions on cards and rows are solid light pills, like the primary button there. */
const solidDark = "dark:border-transparent dark:bg-[#ececec] dark:text-[#171717] dark:hover:bg-white dark:hover:text-[#171717]";
/** Under way right now: scheduled, its time has started and not yet ended. */
const liveOf = (row: Row, now: Date) => row.status === "scheduled" && !row.pending_email ? liveAt(row.starts_at, interviewSeconds(row), now) : null;
/** Join Meet (or the meeting) for an online interview with a link. */
function JoinButton({ row, primary = false }: { row: Row; primary?: boolean }) {
  if (row.mode !== "online" || !row.meeting_link) return null;
  return <a href={row.meeting_link} target="_blank" rel="noreferrer" className={buttonClass({ variant: primary ? "primary" : "secondary", size: "sm", className: primary ? undefined : solidDark })}>
    {isMeet(row.meeting_link) ? <><GoogleMeetMark />Join Meet</> : <><Video data-button-icon aria-hidden />Join meeting</>}</a>;
}
const nameOf = (row: Row) => row.candidate.name || `Application ${row.application_id}`;

/** What HR has to do next, most urgent first: emails to send, overdue documents, interviews today or tomorrow (one in
 * progress goes to the very top), then held interviews: the next round to book, the decision once all feedback is in,
 * or the feedback still missing. */
function tasksFor(rows: Row[], now = new Date()): Task[] {
  const today = malaysiaToday(), tomorrow = addDays(today, 1);
  const tasks: Task[] = [];
  // A round decided "next round" waits for a booking until a later interview exists for the same application.
  const later = (row: Row) => rows.some(r => r.application_id === row.application_id && r.id !== row.id && r.status === "scheduled" && r.starts_at > row.starts_at);
  for (const row of rows) {
    const day = row.starts_local.slice(0, 10);
    const docsOpen = row.documents.length > 0 && !row.documents_received_at && !!row.invite_sent_at;
    if (row.pending_email) {
      const title = { invite: "Send invitation", reschedule: "Send updated time", cancel: "Send cancellation" }[row.pending_email];
      tasks.push({ row, tone: "brand", kind: "email", rank: 0, title, detail: `${row.round_name} · ${row.vacancy.title}`, stub: stubFor(row.starts_local) });
    } else if (row.state === "documents_overdue" && row.documents_due) {
      const late = daysBetween(row.documents_due, today);
      tasks.push({ row, tone: "red", kind: "documents", rank: 1, title: "Documents overdue", stub: stubFor(row.documents_due, "DUE", MONTHS[Number(row.documents_due.slice(5, 7)) - 1].toUpperCase()),
        detail: `${row.vacancy.title} · ${late <= 0 ? "due today" : `${late} ${late === 1 ? "day" : "days"} late`} · interview ${shortWhen(row.starts_local, false)}` });
    } else if (row.status === "scheduled" && row.state !== "held" && (day === today || day === tomorrow)) {
      tasks.push({ row, tone: "amber", kind: "soon", rank: liveOf(row, now) ? -1 : 2, title: day === today ? "Interview today" : "Interview tomorrow",
        stub: stubFor(row.starts_local, day === today ? "TODAY" : "TOMORROW"),
        detail: `${row.vacancy.title} · ${docsOpen ? "documents not received" : row.round_name}` });
    } else if (row.status === "scheduled" && row.state === "held" && row.vacancy.status !== "archived" && row.feedback?.decision === "next_round"
      && row.shortlisted && !later(row)) {
      tasks.push({ row, tone: "brand", kind: "next_round", rank: 3, title: "Book the next round",
        stub: stubFor(row.starts_local, "HELD", MONTHS[Number(day.slice(5, 7)) - 1].toUpperCase()),
        detail: `After the ${row.round_name.toLowerCase()} · ${row.vacancy.title}` });
    } else if (row.status === "scheduled" && row.state === "held" && row.vacancy.status !== "archived" && row.feedback
      && row.feedback.submitted >= row.feedback.total && !row.feedback.decision) {
      // Everyone giving feedback has submitted (or nobody was asked to): what happens after this round is still to be decided.
      tasks.push({ row, tone: "brand", kind: "feedback", rank: 3, title: "Decision to make",
        stub: stubFor(row.starts_local, "HELD", MONTHS[Number(day.slice(5, 7)) - 1].toUpperCase()),
        detail: `${row.round_name} · ${row.vacancy.title} · ${row.feedback.total ? "all feedback in" : "no feedback asked for"}` });
    } else if (row.status === "scheduled" && row.state === "held" && row.vacancy.status !== "archived" && row.feedback && row.feedback.total > 0
      && row.feedback.submitted < row.feedback.total) {
      const fb = row.feedback;
      tasks.push({ row, tone: "brand", kind: "feedback", rank: 3, title: fb.form ? "Feedback to collect" : "Set up the feedback form",
        stub: stubFor(row.starts_local, "HELD", MONTHS[Number(day.slice(5, 7)) - 1].toUpperCase()),
        detail: `${row.round_name} · ${row.vacancy.title} · ${fb.form ? `${fb.submitted} of ${fb.total} submitted` : "not started"}` });
    }
  }
  return tasks.sort((a, b) => a.rank - b.rank || a.row.starts_at.localeCompare(b.row.starts_at));
}

const taskTone: Record<Tone, { stub: string; badge: BadgeTone }> = {
  brand: { stub: "from-[#7b5cf0] to-[#4c2fb8]", badge: "brand" },
  amber: { stub: "from-[#f3a63b] to-[#c46c06]", badge: "warning" },
  red: { stub: "from-[#ec6b5f] to-[#b3261e]", badge: "danger" },
};
const SHOWN = 6;

/** Day heading for the list: Today / Tomorrow / Yesterday / This week / Next week, then the date beside it. */
function dayLabel(day: string, today: string) {
  const diff = daysBetween(today, day);
  if (diff === 0) return "Today";
  if (diff === 1) return "Tomorrow";
  if (diff === -1) return "Yesterday";
  const weekday = (new Date(`${today}T00:00:00Z`).getUTCDay() + 6) % 7; // Monday = 0
  const week = Math.floor((diff + weekday) / 7);
  return week === 0 ? (diff > 0 ? "This week" : "Earlier this week") : week === 1 ? "Next week" : week === -1 ? "Last week" : "";
}
const timeOf = (local: string) => { const [h, m] = local.slice(11, 16).split(":").map(Number); return `${h % 12 || 12}:${String(m).padStart(2, "0")} ${h < 12 ? "AM" : "PM"}`; };

/** Sends the waiting email from the user's Gmail when connected; otherwise copies it and offers Mark as sent. */
function EmailAction({ row, google, onDone, onNotice }: { row: Row; google: GoogleStatus; onDone: (i: Interview) => void; onNotice: (message: CenterMessage) => void }) {
  const [busy, setBusy] = useState<"" | "send" | "copy" | "sent">("");
  const [error, setError] = useState("");
  const [confirm, confirmDialog] = useConfirm();
  const kind = row.pending_email!;
  const canSend = google.connected && google.gmail && !!row.candidate.email;
  async function run(which: typeof busy, action: () => Promise<void>) {
    setBusy(which); setError("");
    try { await action(); } catch (e) { setError((e as Error).message); } finally { setBusy(""); }
  }
  async function send() {
    if (!(await confirm({ title: `Send the ${emailLabels[kind]}?`, confirmLabel: "Send email", icon: <GmailMark bare className="h-auto w-10" />, plainIcon: true,
      message: `Sends it to ${row.candidate.email} from your Gmail (${google.email}). To check the wording first, open the review and use Preview.` }))) return;
    await run("send", async () => {
      const result = await interviewApi.send(row.id, kind);
      onNotice({ title: `${emailLabels[kind][0].toUpperCase()}${emailLabels[kind].slice(1)} sent`, text: `Sent to ${result.sent_to} from ${result.sent_from}. A copy is in your Gmail Sent folder.` });
      onDone(result.interview);
    });
  }
  return <>
    <div className="flex flex-wrap gap-1.5">
      {canSend
        ? <button type="button" disabled={!!busy} onClick={() => void send()} className={buttonClass({ size: "sm" })}>{busy === "send" ? <Spinner /> : <GmailMark bare />}Send from my Gmail</button>
        : <>
            <button type="button" disabled={!!busy} onClick={() => void run("copy", async () => { await copyFormatted(await interviewApi.email(row.id)); onNotice({ title: "Email copied", text: `Paste the ${emailLabels[kind]} for ${nameOf(row)} into a new Gmail message and send it, then mark it as sent.`, sticky: true }); })}
              className={buttonClass({ size: "sm" })}>{busy === "copy" ? <Spinner /> : <Copy data-button-icon aria-hidden />}Copy email</button>
            <button type="button" disabled={!!busy} onClick={() => void run("sent", async () => onDone((await interviewApi.sent(row.id)).interview))}
              className={buttonClass({ variant: "ghost", size: "sm", className: solidDark })}>{busy === "sent" ? <Spinner /> : <Check data-button-icon aria-hidden />}Mark as sent</button>
          </>}
      {!canSend && <Link href={reviewHref(row)} className={buttonClass({ variant: "ghost", size: "sm", className: solidDark })}>Open review</Link>}
    </div>
    {error && <p role="alert" className="mt-2 text-xs text-red-700">{error}</p>}
    {confirmDialog}
  </>;
}

function DocumentsButton({ row, onDone }: { row: Row; onDone: (i: Interview) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <>
    <button type="button" disabled={busy} onClick={async () => { setBusy(true); setError(""); try { onDone((await interviewApi.documents(row.id, true)).interview); } catch (e) { setError((e as Error).message); } finally { setBusy(false); } }}
      className={buttonClass({ variant: "ghost", size: "sm", className: solidDark })}>{busy ? <Spinner /> : <Check data-button-icon aria-hidden />}Documents received</button>
    {error && <span role="alert" className="text-xs text-red-700">{error}</span>}
  </>;
}

/** A mini ticket: the date on a coloured stub (purple email to send, amber soon, red overdue), then who, what and the action. */
function TaskCard({ task, google, now, onDone, onNotice, onBooked }: { task: Task; google: GoogleStatus; now: Date; onDone: (i: Interview) => void; onNotice: (message: CenterMessage) => void; onBooked: () => void }) {
  const { row } = task;
  const live = task.kind === "soon" ? liveOf(row, now) : null;
  const phone = row.candidate.phone ? whatsappNumber(row.candidate.phone) : null;
  const docsOpen = row.documents.length > 0 && !row.documents_received_at && !!row.invite_sent_at;
  const [top, big, bottom] = task.stub;
  return <li data-interview={row.id} className="grid scroll-mt-24 grid-cols-[4.75rem_1fr] overflow-hidden rounded-[1.4rem] bg-white ring-1 ring-inset ring-slate-200/80 transition-shadow dark:bg-white/[0.03] dark:ring-white/10">
    <div aria-hidden className={cn("relative flex flex-col items-center justify-center bg-linear-160 px-1.5 py-3 text-center text-white",
      "after:absolute after:inset-y-3 after:right-0 after:border-r-2 after:border-dashed after:border-white/35", live ? taskTone.brand.stub : taskTone[task.tone].stub)}>
      <span className="max-w-full truncate text-[10px] font-bold tracking-wide text-white/85">{live ? "NOW" : top}</span>
      <span className="text-[1.75rem] font-bold leading-tight tabular-nums">{big}</span>
      <span className="text-[11px] font-semibold tabular-nums text-white/90">{bottom}</span>
    </div>
    <div className="flex min-w-0 flex-col p-3.5 pl-4">
      {live ? <LiveBadge live={live} className="self-start" /> : <Badge tone={taskTone[task.tone].badge} className="self-start whitespace-normal">{task.title}</Badge>}
      <Link href={interviewHref(row)} className="mt-1.5 truncate text-[15px] font-semibold text-slate-900 hover:underline dark:text-white">{nameOf(row)}</Link>
      <p className="mt-0.5 line-clamp-2 text-xs leading-5 text-slate-500">{task.detail}</p>
      {live && <LiveBar live={live} className="mt-2" />}
      <p className="sr-only">{shortWhen(row.starts_local)}</p>
      <div className="mt-auto flex flex-wrap items-center gap-1.5 pt-3">
        {task.kind === "email" && <EmailAction row={row} google={google} onDone={onDone} onNotice={onNotice} />}
        {task.kind === "documents" && <>
          {phone && <a href={`https://wa.me/${phone}`} target="_blank" rel="noopener noreferrer" className={buttonClass({ variant: "secondary", size: "sm", className: solidDark })}><WhatsAppMark />WhatsApp</a>}
          <DocumentsButton row={row} onDone={onDone} />
        </>}
        {task.kind === "feedback" && <Link href={`/staff/interviews/${row.id}/feedback`} className={buttonClass({ variant: "secondary", size: "sm", className: solidDark })}>
          <FormMark />{task.title === "Decision to make" ? "Record the decision" : "Open feedback"}</Link>}
        {task.kind === "next_round" && <NextRoundButton row={row} onBooked={onBooked} onNotice={onNotice} />}
        {task.kind === "soon" && <>
          {row.mode === "online" && row.meeting_link
            ? <JoinButton row={row} primary={!!live} />
            : row.location && <span className="inline-flex min-w-0 items-center gap-1.5 text-xs text-slate-600 dark:text-slate-500"><MapPin aria-hidden className="size-3.5 shrink-0" /><span className="truncate">{row.location}</span></span>}
          {live ? <Link href={`/staff/interviews/${row.id}/prep`} className={buttonClass({ variant: "ghost", size: "sm", className: solidDark })}><SheetMark />Prep sheet</Link>
            : docsOpen ? <DocumentsButton row={row} onDone={onDone} /> : <Link href={reviewHref(row)} className={buttonClass({ variant: "ghost", size: "sm", className: solidDark })}>Open review</Link>}
        </>}
      </div>
    </div>
  </li>;
}

/** Opens the scheduling form for the candidate's next round (the round name starts on the next suggestion). */
function NextRoundButton({ row, onBooked, onNotice }: { row: Row; onBooked: () => void; onNotice: (message: CenterMessage) => void }) {
  const [overview, setOverview] = useState<InterviewOverview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function open() {
    setBusy(true); setError("");
    try { setOverview(await interviewApi.overview(row.application_id)); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  async function save(input: InterviewInput) {
    setBusy(true); setError("");
    try {
      const saved = await interviewApi.schedule(row.application_id, input);
      setOverview(null);
      onNotice({ title: "Interview scheduled", text: `${nameOf(row)} · ${saved.interview.round_name}, ${saved.interview.starts_display}. Next, send the invitation.` });
      onBooked();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <>
    <button type="button" disabled={busy} onClick={() => void open()} className={buttonClass({ size: "sm" })}>
      {busy && !overview ? <Spinner /> : <CalendarPlus data-button-icon aria-hidden />}Schedule next round</button>
    {error && !overview && <p role="alert" className="w-full text-xs text-red-600 dark:text-red-300">{error}</p>}
    {overview && <InterviewDialog open applicationId={row.application_id} overview={overview} interview={null} busy={busy} error={error}
      onClose={() => setOverview(null)} onSave={input => void save(input)} />}
  </>;
}

function feedbackLabel(row: Row) {
  const fb = row.feedback;
  return fb && fb.submitted > 0 && fb.submitted < fb.total ? `Feedback ${fb.submitted}/${fb.total}` : "Feedback";
}

function feedbackTitle(row: Row) {
  const fb = row.feedback;
  if (!fb || !fb.total) return "No one on this interview gives feedback";
  if (!fb.form) return "Feedback form not set up yet";
  return `${fb.submitted} of ${fb.total} interviewer${fb.total === 1 ? "" : "s"} submitted feedback`;
}

/** Invite → Documents → Interview → Feedback → Decision, with the step the interview is waiting on highlighted. */
function Progress({ row }: { row: Row }) {
  const held = row.state === "held";
  // Nothing to collect when nobody on the panel gives feedback (HR only viewing).
  const feedbackDone = !!row.feedback && (row.feedback.total ? row.feedback.submitted >= row.feedback.total : held);
  const decision = row.feedback?.decision ?? null;
  const steps = [
    { label: "Invite", done: !!row.invite_sent_at && row.pending_email !== "reschedule", title: row.pending_email === "reschedule" ? "Updated time not sent yet" : undefined },
    { label: "Documents", done: !row.documents.length || !!row.documents_received_at, title: row.documents.length ? undefined : "No documents requested" },
    { label: "Interview", done: held },
    { label: feedbackLabel(row), done: feedbackDone, title: feedbackTitle(row) },
    { label: decision ? DECISIONS[decision].done : "Decision", done: !!decision,
      title: decision ? `Decided: ${DECISIONS[decision].done}` : "What happens after this round: next round, offer, hold or reject" },
  ];
  const current = steps.findIndex(s => !s.done);
  return <ol aria-label="Progress" className="flex min-w-0 items-center">{steps.map((step, i) => {
    // Feedback and the decision are only waited on once the interview is over.
    const now = i === current && (i < 3 || held);
    return <li key={step.label} title={step.title} className="flex min-w-0 flex-1 items-center last:flex-none">
      <span className={cn("flex shrink-0 items-center gap-1.5 text-[11.5px] font-semibold", step.done ? "text-emerald-700 dark:text-emerald-300" : now ? "text-brand-700 dark:text-[#cfc6ff]" : "text-slate-400 dark:text-slate-400")}>
        <span aria-hidden className={cn("grid size-[18px] place-items-center rounded-full text-[10px]", step.done ? "bg-emerald-600 text-white" : now ? "bg-brand-600 text-white ring-4 ring-brand-100 dark:bg-[#a594ff] dark:text-[#1c1b21] dark:ring-[#a594ff]/20" : "bg-slate-100 text-slate-400 dark:bg-white/10")}>
          {step.done ? <Check className="size-2.5" strokeWidth={3.5} /> : i + 1}</span>
        <span className="hidden sm:inline">{step.label}</span><span className="sr-only">{step.done ? " done" : now ? " current" : ""}</span>
      </span>
      {i < steps.length - 1 && <span aria-hidden className={cn("mx-2 h-0.5 min-w-3 flex-1 rounded-full", steps[i].done && (steps[i + 1].done || i + 1 === current) ? "bg-emerald-500" : "bg-slate-200 dark:bg-white/10")} />}
    </li>;
  })}</ol>;
}

function GoogleAccount({ google, onChange }: { google: GoogleStatus; onChange: (g: GoogleStatus) => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  if (!google.configured) return null;
  if (!google.connected || !google.gmail || !google.calendar) return <GoogleConnect google={google} />;
  async function disconnect() {
    setBusy(true); setError("");
    try { onChange(await interviewApi.disconnectGoogle()); } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <div className="flex flex-wrap items-center gap-3 rounded-2xl bg-white/50 px-4 py-3 text-sm ring-1 ring-inset ring-slate-200/70 dark:bg-white/[0.03] dark:ring-white/10">
    <GoogleMark className="size-[18px]" />
    <span className="min-w-0 flex-1 text-slate-600 dark:text-slate-500">Google connected as <span className="font-medium text-slate-900 dark:text-white">{google.email}</span>. Interview emails are sent from your Gmail.</span>
    {error && <span role="alert" className="text-xs text-red-700">{error}</span>}
    <button type="button" disabled={busy} onClick={() => void disconnect()} className={buttonClass({ variant: "ghost", size: "sm" })}>{busy && <Spinner />}Disconnect</button>
  </div>;
}

const lists = [
  { key: "upcoming", label: "Upcoming", match: (r: Row) => r.status === "scheduled" && r.state !== "held" },
  { key: "held", label: "Held", match: (r: Row) => r.state === "held" },
  { key: "cancelled", label: "Cancelled", match: (r: Row) => r.status === "cancelled" },
] as const;

function Heading({ children, count }: { children: ReactNode; count?: number }) {
  return <p className="mb-2.5 flex items-center gap-2 px-0.5 text-xs font-semibold text-slate-500 dark:text-slate-400">{children}{count !== undefined && <span className="rounded-full bg-slate-100 px-1.5 tabular-nums dark:bg-label-neutral">{count}</span>}</p>;
}

/** The Interviews tab: what needs doing now on top, then every interview with its progress. */
export function InterviewsBoard() {
  const params = useSearchParams();
  const flag = params.get("google");
  const [data, setData] = useState<Listing | null>(null);
  const [error, setError] = useState("");
  const [notify, noticeWindow] = useCenterNotice(flag === "connected" ? { title: "Google connected", text: "Interview emails can now be sent from your Gmail, with calendar events and Meet links." } : null);
  const [list, setList] = useState<(typeof lists)[number]["key"]>("upcoming");
  const [allTasks, setAllTasks] = useState(false);

  // Opened with ?interview=ID (Home, notifications, the prep and feedback pages): show that interview's task, else open
  // the list it is in (Upcoming, Held or Cancelled), then scroll to it and ring it briefly.
  const wanted = params.get("interview");
  const picked = useRef(false);
  const load = useCallback(() => request<Listing>("/staff/interviews").then(next => {
    setData(next);
    if (!wanted || picked.current) return;
    picked.current = true;
    const id = Number(wanted);
    const at = tasksFor(next.items).findIndex(task => task.row.id === id);
    if (at >= SHOWN) setAllTasks(true);
    const row = at < 0 ? next.items.find(r => r.id === id) : undefined;
    const home = row && lists.find(l => l.match(row));
    if (home) setList(home.key);
  }, e => setError((e as Error).message)), [wanted]);
  useEffect(() => { void load(); }, [load]);
  const now = useNow(data?.items.some(row => row.state !== "held" && row.status === "scheduled" && interviewSeconds(row) < 60) ? 1000 : undefined);
  // When an interview's time ends, reload so it moves to Held and its feedback task appears.
  useEffect(() => {
    if (!data) return;
    const t = Date.now();
    const next = Math.min(...data.items.filter(r => r.status === "scheduled" && !r.pending_email && r.state !== "held")
      .map(r => Date.parse(r.starts_at) + interviewSeconds(r) * 1000).filter(end => end > t && end - t < 12 * 3_600_000));
    if (!Number.isFinite(next)) return;
    const timer = window.setTimeout(() => void load(), next - t + 100);
    return () => window.clearTimeout(timer);
  }, [data, load]);
  const focused = useRef(false);
  useEffect(() => {
    if (!data || !wanted || focused.current) return;
    const target = document.querySelector<HTMLElement>(`[data-interview="${CSS.escape(wanted)}"]`);
    if (!target) return;
    focused.current = true;
    target.scrollIntoView({ behavior: "smooth", block: "center" });
    target.classList.add("ring-2", "ring-[#9b85f5]");
    window.setTimeout(() => target.classList.remove("ring-2", "ring-[#9b85f5]"), 2400);
  }, [data, wanted, list, allTasks]);

  const tasks = useMemo(() => data ? tasksFor(data.items, now) : [], [data, now]);
  const counts = useMemo(() => Object.fromEntries(lists.map(l => [l.key, data ? data.items.filter(l.match).length : 0])), [data]);
  const rows = useMemo(() => data ? data.items.filter(lists.find(l => l.key === list)!.match) : [], [data, list]);
  // Upcoming reads soonest first; Held and Cancelled most recent first. Grouped under one heading per day.
  const groups = useMemo(() => {
    const sorted = [...rows].sort((a, b) => list === "upcoming" ? a.starts_at.localeCompare(b.starts_at) : b.starts_at.localeCompare(a.starts_at));
    const out: { day: string; rows: Row[] }[] = [];
    for (const row of sorted) {
      const day = row.starts_local.slice(0, 10);
      if (out.at(-1)?.day === day) out.at(-1)!.rows.push(row); else out.push({ day, rows: [row] });
    }
    return out;
  }, [rows, list]);
  const today = malaysiaToday();
  const replace = (interview: Interview) => setData(d => d && { ...d, items: d.items.map(r => r.id === interview.id ? { ...r, ...interview } : r) });

  return <div className="mt-6 space-y-4">
    {flag && flag !== "connected" && flags[flag] && <Alert tone={flags[flag].tone}>{flags[flag].text}</Alert>}
    {data && <GoogleAccount google={data.google} onChange={google => setData(d => d && { ...d, google })} />}
    {error && <Alert>{error}</Alert>}
    <section aria-label="Interviews" className={cn(cardClass, "space-y-7 p-4 sm:p-6")}>
      {!data ? <div className="space-y-3">{[0, 1, 2].map(n => <Skeleton key={n} className="h-20 rounded-2xl" />)}</div>
        : !data.items.length ? <div className="py-14 text-center">
            <CalendarClock aria-hidden className="mx-auto size-10 text-brand-300" />
            <p className="mt-4 font-semibold">No interviews yet</p>
            <p className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-slate-500">Shortlist an application in Applications, then use Schedule interview on its review.</p>
            <Link href="/staff/resumes" className={buttonClass({ variant: "secondary", className: "mt-5" })}>Go to Applications</Link>
          </div>
        : <>
          <div>
            <Heading count={tasks.length}>Needs your attention</Heading>
            {tasks.length
              ? <>
                <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{(allTasks ? tasks : tasks.slice(0, SHOWN)).map(task => <TaskCard key={`${task.kind}-${task.row.id}`} task={task} google={data.google} now={now} onDone={replace} onNotice={notify} onBooked={() => void load()} />)}</ul>
                {tasks.length > SHOWN && <button type="button" aria-expanded={allTasks} onClick={() => setAllTasks(v => !v)} className={buttonClass({ variant: "ghost", size: "sm", className: "mt-2" })}>
                  {allTasks ? "Show fewer" : `Show all ${tasks.length}`}</button>}
              </>
              : <p className="rounded-2xl bg-white/50 px-4 py-3 text-sm text-slate-500 ring-1 ring-inset ring-slate-200/70 dark:bg-white/[0.03] dark:ring-white/10">Nothing needs your attention. Emails are sent, documents are in and feedback is collected.</p>}
          </div>
          <div>
            <div role="tablist" aria-label="Interview list" className="mb-1 flex flex-wrap gap-1.5">
              {lists.map(l => <button key={l.key} type="button" role="tab" aria-selected={list === l.key} onClick={() => setList(l.key)}
                className={cn("inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-sm font-medium transition", list === l.key ? "bg-[#1c171d] text-white dark:bg-white dark:text-[#1c171d]" : "text-slate-700 hover:bg-slate-100 hover:text-slate-900 dark:text-[#d8d3e2] dark:hover:bg-white/10 dark:hover:text-white")}>
                {l.label}<span className={cn("min-w-5 rounded-full px-1.5 text-xs font-semibold tabular-nums", list === l.key ? "bg-white/25 text-white dark:bg-[#e4dbff] dark:text-[#2a1870]" : "bg-[#e6e1ee] text-[#2b2533] dark:bg-white/15 dark:text-white")}>{counts[l.key]}</span>
              </button>)}
            </div>
            {rows.length === 0 ? <p className="px-1 py-8 text-center text-sm text-slate-500">No {lists.find(l => l.key === list)!.label.toLowerCase()} interviews.</p>
              : <div className="space-y-1">{groups.map(group => {
                  const label = dayLabel(group.day, today);
                  return <section key={group.day} aria-label={`${label ? `${label}, ` : ""}${shortWhen(group.day + "T00:00", false)}`}>
                    <h3 className="mt-4 mb-1 flex items-center gap-2.5 text-[13px] font-semibold text-slate-900 after:h-px after:flex-1 after:bg-slate-200/80 dark:text-white dark:after:bg-white/[0.08]">
                      {label}<span className="font-normal text-slate-500 dark:text-slate-400">{shortWhen(group.day + "T00:00", false)}</span></h3>
                    <ul>{group.rows.map(row => {
                      const live = row.status === "scheduled" && row.state !== "held";
                      const running = liveOf(row, now);
                      return <li key={row.id} data-interview={row.id} className={cn("grid scroll-mt-24 items-center gap-x-6 gap-y-3 rounded-2xl px-2 py-3 transition md:grid-cols-[minmax(0,1.2fr)_minmax(0,1.6fr)_auto]",
                        running ? "bg-[#f3efff] ring-1 ring-inset ring-[#d9cdfb] dark:bg-[#a594ff]/[0.08] dark:ring-[#a594ff]/25" : "hover:bg-slate-50/70 dark:hover:bg-white/[0.03]")}>
                        <div className="flex min-w-0 items-center gap-4">
                          <div className={cn("w-24 shrink-0 border-l-[3px] pl-3", running ? "border-[#4c2fb8] dark:border-[#b3a4ff]" : live ? "border-brand-400 dark:border-[#a594ff]" : "border-slate-300 dark:border-white/20")}>
                            <p className="text-[15px] font-semibold tabular-nums whitespace-nowrap text-slate-900 dark:text-white">{timeOf(row.starts_local)}</p>
                            <p className="text-xs whitespace-nowrap text-slate-500 dark:text-slate-400">{formatInterviewDuration(interviewSeconds(row))} · {row.mode === "online" ? "Online" : "In person"}</p>
                            {running && <LiveBar live={running} className="mt-1.5" />}
                          </div>
                          <div className="min-w-0">
                            {running && <LiveBadge live={running} className="mb-1" />}
                            <Link href={interviewHref(row)} className="block truncate text-[15px] font-semibold text-slate-900 hover:underline dark:text-white">{nameOf(row)}</Link>
                            <p className="mt-0.5 truncate text-xs text-slate-500 dark:text-slate-400">{[row.round_name, row.vacancy.title, row.interviewers.map(p => p.name).join(", "), row.mode === "in_person" ? row.location : ""].filter(Boolean).join(" · ")}</p>
                          </div>
                        </div>
                        {row.status === "cancelled"
                          ? <p className="text-xs text-slate-500">Cancelled{row.cancelled_at ? ` on ${row.cancelled_at.slice(0, 10).split("-").reverse().join("/")}` : ""}{row.pending_email === "cancel" ? " · cancellation email not sent" : ""}</p>
                          : <Progress row={row} />}
                        <div className="flex flex-wrap gap-1.5 justify-self-start md:justify-self-end">
                          {running && <JoinButton row={row} primary />}
                          {row.status === "scheduled" && <Link href={`/staff/interviews/${row.id}/prep`} className={buttonClass({ variant: "lavender", size: "sm" })}><SheetMark />Prep sheet</Link>}
                          {/* While it runs, Join takes the Feedback button's place; feedback is for after. */}
                          {row.status === "scheduled" && !(running && row.mode === "online" && row.meeting_link) && <Link href={`/staff/interviews/${row.id}/feedback`} className={buttonClass({ variant: "lavender", size: "sm" })}><FormMark />{row.state === "held" ? "Feedback & decision" : "Feedback"}</Link>}
                          <Link href={interviewHref(row)} className={buttonClass({ variant: "secondary", size: "sm", className: solidDark })}>Open</Link>
                        </div>
                      </li>;
                    })}</ul>
                  </section>;
                })}</div>}
          </div>
        </>}
    </section>
    {noticeWindow}
  </div>;
}
