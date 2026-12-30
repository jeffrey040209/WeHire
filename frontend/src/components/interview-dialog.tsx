"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { CalendarClock, Check, Plus, X } from "lucide-react";
import { Dialog, useChoice } from "@/components/ui/dialog";
import { Alert, Spinner } from "@/components/ui/feedback";
import { buttonClass, cn, inputClass, textareaClass } from "@/components/ui/styles";
import { formatInterviewDuration, interviewApi, interviewSeconds, type Interview, type InterviewInput, type InterviewOverview, type Interviewer } from "@/lib/interviews";

const testDuration = 10;
const durations = [30 * 60, 45 * 60, 60 * 60, 90 * 60, 120 * 60, testDuration];

function durationLabel(seconds: number) {
  if (seconds === testDuration) return "10 sec (testing)";
  if (seconds === 5400) return "1½ hours";
  if (seconds === 3600 || seconds === 7200) return seconds === 3600 ? "1 hour" : "2 hours";
  return formatInterviewDuration(seconds);
}
export const field = cn(inputClass, "h-11 text-[15px]");
const pill = (on: boolean) => cn("inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-[13px] font-semibold ring-1 ring-inset transition",
  on ? "bg-brand-600 text-white ring-brand-600 dark:bg-[#a594ff] dark:text-[#1c1b21] dark:ring-[#a594ff]" : "bg-white text-slate-700 ring-slate-200 hover:ring-brand-300 dark:bg-white/5 dark:text-slate-600 dark:ring-white/15");

export function Section({ title, children, id }: { title: string; children: ReactNode; id?: string }) {
  return <section id={id} className="space-y-3 border-t border-slate-200/70 pt-5 first:border-t-0 first:pt-0 dark:border-white/10">
    <h3 className="text-[13px] font-semibold text-brand-700 dark:text-[#cfc6ff]">{title}</h3>
    {children}
  </section>;
}

export function Label({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return <span className="mb-1.5 flex items-baseline justify-between gap-2 text-[13px] font-medium text-slate-700 dark:text-slate-600">{children}{hint && <span className="text-xs font-normal text-slate-400">{hint}</span>}</span>;
}

/** Editable rows, numbered or bulleted, with an add box at the end; Enter adds the typed line. */
export function ListEditor({ items, onChange, numbered, addLabel, label }: { items: string[]; onChange: (items: string[]) => void; numbered?: boolean; addLabel: string; label: string }) {
  const [draft, setDraft] = useState("");
  const add = () => { const value = draft.trim(); if (value) { onChange([...items, value]); setDraft(""); } };
  return <div className="space-y-1.5">
    {items.map((item, i) => <div key={i} className="flex items-start gap-2.5 rounded-2xl bg-white px-3.5 py-2 ring-1 ring-inset ring-slate-200/90 focus-within:ring-brand-300 dark:bg-white/[0.04] dark:ring-white/10">
      <span aria-hidden className="mt-[3px] w-4 shrink-0 text-[13px] font-semibold tabular-nums text-brand-700 dark:text-[#cfc6ff]">{numbered ? `${i + 1}` : "•"}</span>
      <textarea aria-label={`${label} ${i + 1}`} rows={1} value={item} maxLength={400} onChange={e => onChange(items.map((v, j) => j === i ? e.target.value : v))}
        className="field-sizing-content min-h-6 flex-1 resize-none bg-transparent py-0 text-sm leading-6 text-slate-800 outline-none dark:text-slate-700" />
      <button type="button" aria-label={`Remove ${label.toLowerCase()} ${i + 1}`} onClick={() => onChange(items.filter((_, j) => j !== i))} className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-white/10"><X className="size-3.5" /></button>
    </div>)}
    <div className="flex gap-2">
      <input aria-label={addLabel} value={draft} maxLength={400} placeholder={`+ ${addLabel}`} onChange={e => setDraft(e.target.value)}
        onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); add(); } }} onBlur={add} className={cn(inputClass, "h-10 flex-1 text-sm")} />
    </div>
  </div>;
}

/** The same document, ignoring case and spacing (the server compares documents the same way). */
const sameDoc = (a: string, b: string) => a.trim().replace(/\s+/g, " ").toLowerCase() === b.trim().replace(/\s+/g, " ").toLowerCase();

/** Why a typed meeting link cannot be used, or null. A bare "meet.google.com/..." gets https:// added on save. */
function linkProblem(value: string) {
  const text = value.trim();
  if (!text) return null;
  const url = /^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `https://${text}`;
  if (!url.toLowerCase().startsWith("https://")) return "use a secure meeting link starting with https://";
  try {
    const host = new URL(url).hostname;
    return host.includes(".") && !host.endsWith(".") ? null : "check the meeting link, e.g. https://meet.google.com/abc-defg-hij";
  } catch { return "check the meeting link, e.g. https://meet.google.com/abc-defg-hij"; }
}

/** Tomorrow at 10:00, local wall-clock time, as the datetime-local default. */
function tomorrowAtTen() {
  const day = new Date(Date.now() + 86_400_000);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${day.getFullYear()}-${pad(day.getMonth() + 1)}-${pad(day.getDate())}T10:00`;
}

function initial(overview: InterviewOverview, interview?: Interview | null): InterviewInput {
  if (interview) return {
    round_name: interview.round_name, starts_at: interview.starts_local, duration_seconds: interviewSeconds(interview),
    mode: interview.mode, meeting_link: interview.meeting_link ?? "", location: interview.location ?? "",
    interviewers: interview.interviewers, documents: interview.documents, documents_due: interview.documents_due,
    additional_info: interview.additional_info, preparation: interview.preparation, agenda: interview.agenda,
    signature: overview.signature, calendar: interview.calendar.linked,
  };
  const d = overview.defaults;
  // A later round starts on the next suggestion this candidate hasn't had yet (First, then Technical, then Final).
  const had = new Set(overview.items.filter(i => i.status !== "cancelled").map(i => i.round_name));
  return { round_name: d.rounds.find(r => !had.has(r)) ?? (had.size ? "" : "First interview"), starts_at: tomorrowAtTen(), duration_seconds: d.duration_minutes * 60, mode: "online",
    meeting_link: "", location: "", interviewers: [], documents: d.documents, documents_due: null, additional_info: d.additional_info,
    preparation: d.preparation, agenda: d.agenda, signature: overview.signature, calendar: overview.google.connected && overview.google.calendar };
}

/** The candidate's email for the form as it stands, built by the server from the same template that sends it. */
function EmailPreview({ applicationId, form, kind, onEdit }: { applicationId: number; form: InterviewInput; kind: "invite" | "reschedule"; onEdit: () => void }) {
  const [email, setEmail] = useState<{ to: string; subject: string; html: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [height, setHeight] = useState(560);
  const frame = useRef<HTMLIFrameElement>(null);
  const body = JSON.stringify({ ...form, kind });
  useEffect(() => {
    let live = true;
    const timer = window.setTimeout(() => {
      setLoading(true);
      interviewApi.preview(applicationId, JSON.parse(body)).then(result => { if (live) setEmail(result); }, () => undefined).finally(() => { if (live) setLoading(false); });
    }, 450);
    return () => { live = false; window.clearTimeout(timer); };
  }, [applicationId, body]);

  return <div className="flex min-h-full flex-col gap-3">
    <p className="flex items-center gap-2 text-[13px] font-semibold text-slate-600 dark:text-slate-500">Email preview<span className="font-normal text-slate-400">· updates as you type</span>{loading && <Spinner className="size-3.5 text-brand-500" />}</p>
    <div className="overflow-hidden rounded-2xl bg-white shadow-[0_1px_3px_rgb(0_0_0/0.06)] ring-1 ring-slate-200/70 dark:ring-white/10">
      <p className="border-b border-slate-200/80 px-4 py-2.5 text-xs text-slate-600 dark:border-white/10 dark:bg-[#2b292d]">
        <span className="font-semibold text-slate-800">To</span> {email?.to || "No email on file"}
        <span aria-hidden className="mx-2 text-slate-300 dark:text-slate-500">·</span>
        <span className="font-semibold text-slate-800">Subject</span> {email?.subject ?? "…"}
      </p>
      {email ? <iframe ref={frame} title="Email preview" sandbox="allow-same-origin" srcDoc={`<style>body{margin:16px}</style>${email.html}`} style={{ height }}
          onLoad={() => { const doc = frame.current?.contentDocument; if (doc) setHeight(doc.documentElement.scrollHeight + 4); }} className="block w-full bg-white" />
        : <div className="grid h-80 place-items-center"><Spinner className="text-brand-500" /></div>}
    </div>
    <button type="button" onClick={onEdit} className="self-start text-[13px] font-semibold text-brand-700 hover:underline dark:text-[#cfc6ff]">Edit preparation, agenda and signature ›</button>
  </div>;
}

/**
 * Schedule or edit an interview: the form on the left, the candidate's email on the right, updating as HR types.
 * Times are Malaysia time.
 */
export function InterviewDialog({ open, applicationId, overview, interview, busy, error, onClose, onSave }: {
  open: boolean; applicationId: number; overview: InterviewOverview; interview?: Interview | null; busy: boolean; error: string;
  onClose: () => void; onSave: (input: InterviewInput) => void;
}) {
  const [form, setForm] = useState<InterviewInput>(() => initial(overview, interview));
  const [otherRound, setOtherRound] = useState(() => !overview.defaults.rounds.includes(form.round_name));
  const [adding, setAdding] = useState<Interviewer | null>(null);
  const [details, setDetails] = useState(false);
  const [openedAt] = useState(() => Date.now());
  // The form as it opened (the dialog mounts fresh each time), so closing can ask before throwing changes away.
  const [opened] = useState(() => JSON.stringify(form));
  const [choose, choice] = useChoice<"discard" | "save">();
  const formPane = useRef<HTMLDivElement>(null);
  const set = <K extends keyof InterviewInput>(key: K, value: InterviewInput[K]) => setForm(f => ({ ...f, [key]: value }));
  const google = overview.google;
  const received = overview.received_documents ?? [];
  const canCalendar = google.connected && google.calendar;
  const useCalendar = canCalendar && form.calendar;
  const moved = !!interview?.invite_sent_at && (interview.starts_local !== form.starts_at || interview.mode !== form.mode
    || (interview.meeting_link ?? "") !== form.meeting_link || (interview.location ?? "") !== form.location || interviewSeconds(interview) !== form.duration_seconds);

  const picked = (email: string) => form.interviewers.some(p => p.email === email);
  const toggleStaff = (person: { name: string; email: string; role: string }) => set("interviewers", picked(person.email)
    ? form.interviewers.filter(p => p.email !== person.email) : [...form.interviewers, { name: person.name, role: person.role, email: person.email }]);
  const staffEmails = new Set(overview.staff.map(p => p.email));
  const others = form.interviewers.map((p, i) => ({ p, i })).filter(({ p }) => !p.email || !staffEmails.has(p.email));
  // "Someone else": a hiring manager or colleague outside WeHire. Their email is required: it is how the feedback link
  // reaches them, and it adds them to the calendar invite. A WeHire staff email picks that staff member instead. Their
  // role is Hiring Manager (rates the candidate) or HR (only views feedback), the same labels as WeHire staff.
  const addingEmail = (adding?.email ?? "").trim();
  const addingProblem = !addingEmail ? "" : !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(addingEmail) ? "Check the email address."
    : form.interviewers.some(p => p.email?.toLowerCase() === addingEmail.toLowerCase()) ? "That email is already on the panel." : "";
  const addOther = () => {
    if (!adding?.name.trim() || !addingEmail || addingProblem) return;
    const staff = overview.staff.find(p => p.email.toLowerCase() === addingEmail.toLowerCase());
    if (staff) toggleStaff(staff);
    else set("interviewers", [...form.interviewers, { name: adding.name.trim(), role: adding.role === "HR" ? "HR" : "Hiring Manager", email: addingEmail }]);
    setAdding(null);
  };

  function openDetails() {
    setDetails(true);
    requestAnimationFrame(() => document.getElementById("interview-email-details")?.scrollIntoView({ behavior: "smooth", block: "start" }));
  }

  const badLink = form.mode === "online" ? linkProblem(form.meeting_link) : null;
  const past = !!form.starts_at && !moved && interview == null && new Date(form.starts_at).getTime() < openedAt - 5 * 60_000;
  const missing = [
    !form.starts_at && "choose a date and time",
    past && "choose a time in the future",
    badLink,
    !form.round_name.trim() && "name the interview round",
    form.mode === "online" && !form.meeting_link.trim() && !useCalendar && "add the meeting link",
    form.mode === "in_person" && !form.location.trim() && "add the location",
    !form.interviewers.some(p => p.name.trim()) && "add an interviewer",
    !form.signature.name.trim() && "add your name to the signature",
  ].filter(Boolean) as string[];

  const changed = JSON.stringify(form) !== opened || !!adding?.name.trim();
  useEffect(() => {
    if (!changed) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [changed]);

  async function close() {
    if (busy) return;
    if (!changed) return onClose();
    const saveLabel = interview ? "Save changes" : "Schedule interview";
    const answer = await choose({
      title: interview ? "Save your changes?" : "Schedule this interview?",
      message: <>{interview ? "Your changes to this interview aren't saved yet." : "This interview isn't scheduled yet, and what you've entered will be lost."}
        {missing.length > 0 && <> To save it, first {missing.join(", ")}.</>}</>,
      cancelLabel: "Keep editing",
      choices: [{ value: "discard", label: interview ? "Discard changes" : "Discard", variant: "danger" },
        ...(missing.length ? [] : [{ value: "save" as const, label: saveLabel, variant: "primary" as const }])],
    });
    if (answer === "discard") onClose();
    else if (answer === "save") save();
  }

  function submit(event: React.FormEvent) {
    event.preventDefault();
    save();
  }

  function save() {
    if (missing.length) return;
    onSave({ ...form, calendar: useCalendar, documents_due: form.documents.length ? form.documents_due || null : null,
      meeting_link: form.mode === "online" ? form.meeting_link : "", location: form.mode === "in_person" ? form.location : "",
      interviewers: form.interviewers.filter(p => p.name.trim()) });
  }

  return <><Dialog open={open} onClose={() => void close()} dismissible={!busy} size="xl" icon={<CalendarClock />}
    title={interview ? "Edit interview" : "Schedule interview"}
    description={<>{overview.candidate.name || "Candidate"} · {overview.role} · Malaysia time</>}>
    <form onSubmit={submit} className="flex min-h-0 flex-1 flex-col">
      <div className="grid min-h-0 flex-1 overflow-y-auto lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:overflow-hidden">
        <div ref={formPane} className="space-y-6 px-6 py-6 sm:px-7 lg:overflow-y-auto lg:border-r lg:border-slate-200/70 lg:overscroll-contain dark:lg:border-white/10">
          <Section title="When and where">
            <div className="grid gap-3 sm:grid-cols-[1fr_11rem]">
              <label className="block"><Label>Date and time</Label><input required type="datetime-local" value={form.starts_at} onChange={e => set("starts_at", e.target.value)} className={field} /></label>
              <label className="block"><Label>Duration</Label>
                <select value={form.duration_seconds} onChange={e => set("duration_seconds", Number(e.target.value))} className={field}>
                  {!durations.includes(form.duration_seconds) && <option value={form.duration_seconds}>{durationLabel(form.duration_seconds)}</option>}
                  {durations.map(seconds => <option key={seconds} value={seconds}>{durationLabel(seconds)}</option>)}
                </select>
              </label>
            </div>
            <div role="radiogroup" aria-label="Interview round" className="flex flex-wrap gap-1.5">
              {overview.defaults.rounds.map(r => <button key={r} type="button" role="radio" aria-checked={!otherRound && form.round_name === r} onClick={() => { setOtherRound(false); set("round_name", r); }} className={pill(!otherRound && form.round_name === r)}>{r}</button>)}
              <button type="button" role="radio" aria-checked={otherRound} onClick={() => { setOtherRound(true); set("round_name", ""); }} className={pill(otherRound)}>Other</button>
            </div>
            {otherRound && <input autoFocus aria-label="Round name" maxLength={80} placeholder="e.g. Case study presentation" value={form.round_name} onChange={e => set("round_name", e.target.value)} className={field} />}
            <div role="radiogroup" aria-label="Interview type" className="grid grid-cols-2 gap-1 rounded-full bg-slate-100 p-1 dark:bg-white/[0.06]">
              {(["online", "in_person"] as const).map(mode => <button key={mode} type="button" role="radio" aria-checked={form.mode === mode} onClick={() => set("mode", mode)}
                className={cn("h-9 rounded-full text-sm font-semibold transition", form.mode === mode ? "bg-white text-slate-900 shadow-sm dark:bg-white/15 dark:text-white" : "text-slate-500 hover:text-slate-900 dark:hover:text-white")}>
                {mode === "online" ? (useCalendar && !form.meeting_link.trim() ? "Online · Google Meet" : "Online") : "In person"}</button>)}
            </div>
            {canCalendar && <label className="flex cursor-pointer items-start gap-3 rounded-2xl bg-brand-50/70 px-4 py-3 text-[13px] ring-1 ring-inset ring-brand-100 dark:bg-[#a594ff]/10 dark:ring-[#a594ff]/20">
              <input type="checkbox" checked={form.calendar} onChange={e => set("calendar", e.target.checked)} className="mt-0.5 size-4 shrink-0 accent-brand-600" />
              <span className="leading-5 text-slate-700 dark:text-slate-600">{form.calendar
                ? form.mode === "online" && !form.meeting_link.trim() ? "Meet link created with the Google Calendar event, and interviewers invited." : "Added to your Google Calendar, and interviewers invited."
                : `Add to your Google Calendar (${google.email}) and invite the interviewers.`}</span>
            </label>}
            {form.mode === "online"
              ? <label className="block"><Label hint={useCalendar ? "Optional" : undefined}>{useCalendar ? "Use your own meeting link instead" : "Meeting link"}</Label>
                  <input type="text" inputMode="url" maxLength={500} placeholder="meet.google.com/abc-defg-hij" value={form.meeting_link} aria-invalid={!!badLink} onChange={e => set("meeting_link", e.target.value)} className={field} />
                  {badLink && <span className="mt-1.5 block text-xs text-red-700">Please {badLink}.</span>}</label>
              : <label className="block"><Label>Location</Label><input maxLength={300} placeholder="Office address and meeting room" value={form.location} onChange={e => set("location", e.target.value)} className={field} /></label>}
            {!canCalendar && google.configured && <p className="text-xs leading-5 text-slate-500">Connect your Google account to create the calendar event and a Meet link automatically.</p>}
          </Section>

          <Section title="Interviewers">
            <div className="flex flex-wrap gap-1.5">
              {overview.staff.map(person => <button key={person.user_id} type="button" aria-pressed={picked(person.email)} onClick={() => toggleStaff(person)} className={pill(picked(person.email))}>
                {picked(person.email) && <Check aria-hidden className="size-3.5" strokeWidth={3} />}{person.name}<span className="text-xs font-medium opacity-70">· {person.role}</span></button>)}
              {others.map(({ p, i }) => <span key={i} className={pill(true)}>{p.name}{p.role && <span className="text-xs font-medium opacity-70">· {p.role}</span>}
                <button type="button" aria-label={`Remove ${p.name}`} onClick={() => set("interviewers", form.interviewers.filter((_, j) => j !== i))} className="-mr-1 grid size-4 place-items-center rounded-full hover:bg-white/20"><X className="size-3" /></button></span>)}
              {!adding && <button type="button" onClick={() => setAdding({ name: "", role: "Hiring Manager", email: "" })} className={pill(false)}><Plus aria-hidden className="size-3.5" />Someone else</button>}
            </div>
            {adding && <div className="space-y-2">
              <div className="flex flex-wrap gap-2">
                <input autoFocus aria-label="Name" placeholder="Name" maxLength={80} value={adding.name} onChange={e => setAdding({ ...adding, name: e.target.value })} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); addOther(); } }} className={cn(inputClass, "h-10 min-w-0 flex-1 text-sm")} />
                <select aria-label="Role" value={adding.role === "HR" ? "HR" : "Hiring Manager"} onChange={e => setAdding({ ...adding, role: e.target.value })} className={cn(inputClass, "h-10 min-w-0 flex-1 text-sm")}>
                  <option value="Hiring Manager">Hiring Manager</option>
                  <option value="HR">HR</option>
                </select>
              </div>
              <div className="flex flex-wrap gap-2">
                <input type="email" aria-label="Email" aria-required placeholder="Email" maxLength={254} value={adding.email ?? ""} aria-invalid={!!addingProblem}
                  onChange={e => setAdding({ ...adding, email: e.target.value })} onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); addOther(); } }} className={cn(inputClass, "h-10 min-w-0 flex-1 text-sm")} />
                <button type="button" onClick={addOther} disabled={!adding.name.trim() || !addingEmail || !!addingProblem} className={buttonClass({ size: "sm", className: "h-10" })}>Add</button>
                <button type="button" onClick={() => setAdding(null)} className={buttonClass({ variant: "ghost", size: "sm", className: "h-10" })}>Cancel</button>
              </div>
              <p className={cn("px-1 text-xs leading-5", addingProblem ? "text-red-700 dark:text-red-300" : "text-slate-500")}>
                {addingProblem || "Needed to send them the feedback form, and to add them to the calendar invite."}</p>
            </div>}
            <p className="px-1 text-xs leading-5 text-slate-500">Hiring managers rate the candidate after the interview. HR can view their feedback but doesn&apos;t rate.</p>
          </Section>

          <Section title="Documents">
            {!interview && received.length > 0 && <div className="rounded-2xl bg-[#effaf4] px-4 py-3 text-[13px] ring-1 ring-inset ring-[#cdeedd] dark:bg-[#123828]/60 dark:ring-[#1d7a51]/40">
              <p className="flex items-center gap-1.5 font-semibold text-[#146c47] dark:text-[#8be3b6]"><Check aria-hidden className="size-3.5" strokeWidth={3} />Already received in an earlier round</p>
              <p className="mt-0.5 text-xs text-slate-600 dark:text-white/60">Not asked for again. Choose one to ask for it again in this round.</p>
              <div className="mt-2 flex flex-wrap gap-1.5">{received.map(doc => {
                const asked = form.documents.some(d => sameDoc(d, doc));
                return <button key={doc} type="button" disabled={asked} onClick={() => set("documents", [...form.documents, doc])} title={asked ? "Already in this round's list" : "Ask for it again"}
                  className="inline-flex max-w-full items-center gap-1.5 rounded-full bg-white px-3 py-1 text-xs font-medium text-slate-700 ring-1 ring-inset ring-[#cdeedd] transition enabled:hover:ring-[#1f9d63] disabled:opacity-55 dark:bg-white/5 dark:text-white/80 dark:ring-white/15">
                  <span className="truncate">{doc}</span>{asked ? <Check aria-hidden className="size-3 shrink-0" /> : <Plus aria-hidden className="size-3 shrink-0" />}</button>;
              })}</div>
            </div>}
            {form.documents.length === 0 && <p className="text-xs text-slate-500 dark:text-white/55">No documents to ask for in this round. Add one if you need it.</p>}
            <ListEditor label="Document" items={form.documents} onChange={items => set("documents", items)} numbered addLabel="Add document" />
            {form.documents.length > 0 && <label className="flex items-center gap-3"><span className="shrink-0 text-[13px] font-medium text-slate-700 dark:text-slate-600">Submit by</span>
              <input type="date" value={form.documents_due ?? ""} onChange={e => set("documents_due", e.target.value || null)} className={cn(field, "max-w-[13rem]")} /></label>}
          </Section>

          {details ? <Section id="interview-email-details" title="Email content and signature">
              <label className="block"><Label>Additional info</Label><textarea rows={2} maxLength={2000} value={form.additional_info} onChange={e => set("additional_info", e.target.value)} className={cn(textareaClass, "field-sizing-content min-h-20 py-3 text-sm leading-6")} /></label>
              <div><Label>Preparation required</Label><ListEditor label="Preparation point" items={form.preparation} onChange={items => set("preparation", items)} addLabel="Add preparation point" /></div>
              <div><Label>Interview agenda</Label><ListEditor label="Agenda step" items={form.agenda} onChange={items => set("agenda", items)} numbered addLabel="Add agenda step" /></div>
              <div><Label hint="Saved for your next emails">Your signature</Label>
                <div className="grid gap-2 sm:grid-cols-3">
                  <input aria-label="Signature name" placeholder="Name" maxLength={80} value={form.signature.name} onChange={e => set("signature", { ...form.signature, name: e.target.value })} className={cn(inputClass, "h-10 text-sm")} />
                  <input aria-label="Job title" placeholder="Job title" maxLength={120} value={form.signature.title} onChange={e => set("signature", { ...form.signature, title: e.target.value })} className={cn(inputClass, "h-10 text-sm")} />
                  <input aria-label="Mobile" placeholder="Mobile" maxLength={40} value={form.signature.phone} onChange={e => set("signature", { ...form.signature, phone: e.target.value })} className={cn(inputClass, "h-10 text-sm")} />
                </div>
              </div>
            </Section>
            : <button type="button" onClick={openDetails} className="flex w-full items-center justify-between rounded-2xl px-4 py-3 text-left text-sm ring-1 ring-inset ring-slate-200/80 transition hover:ring-brand-300 dark:ring-white/10">
                <span><span className="font-medium text-slate-900 dark:text-white">Email content and signature</span>
                  <span className="block text-xs text-slate-500">{form.preparation.length} preparation points · {form.agenda.length}-step agenda · signed {form.signature.name || "—"}{form.signature.title ? `, ${form.signature.title}` : ""}</span></span>
                <span className="text-xs font-semibold text-brand-700 dark:text-[#cfc6ff]">Edit</span>
              </button>}
          {moved && <Alert tone="warning">The candidate already has the invitation. After saving, send them the updated time.</Alert>}
        </div>

        <div className="bg-slate-50/80 px-6 py-6 sm:px-7 lg:overflow-y-auto lg:overscroll-contain dark:bg-white/[0.02]">
          <EmailPreview applicationId={applicationId} form={form} kind={moved ? "reschedule" : "invite"} onEdit={openDetails} />
        </div>
      </div>

      <div className="flex shrink-0 flex-col gap-3 border-t border-slate-200/70 bg-white/70 px-6 py-4 sm:flex-row sm:items-center sm:px-7 dark:border-white/10 dark:bg-transparent">
        {error && !missing.length
          ? <p role="alert" className="min-w-0 flex-1 text-[13px] font-medium text-red-700 dark:text-red-300">Not saved: {error}</p>
          : <p role="status" className="min-w-0 flex-1 text-[13px] text-amber-800 dark:text-amber-300">{missing.length ? `To continue, ${missing.join(", ")}.` : ""}</p>}
        <div className="flex flex-col-reverse gap-2 sm:flex-row">
          <button type="button" disabled={busy} onClick={() => void close()} className={buttonClass({ variant: "ghost" })}>Cancel</button>
          <button type="submit" disabled={busy || missing.length > 0} className={buttonClass()}>{busy && <Spinner />}{interview ? "Save changes" : "Schedule interview"}</button>
        </div>
      </div>
    </form>
  </Dialog>{choice}</>;
}
