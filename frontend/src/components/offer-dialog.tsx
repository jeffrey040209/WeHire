"use client";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Archive, Check, CircleX, Copy, ExternalLink, FileText, Handshake, Paperclip, Send, X } from "lucide-react";
import { Dialog, useChoice, useConfirm } from "@/components/ui/dialog";
import { Alert, Badge, Spinner, type BadgeTone } from "@/components/ui/feedback";
import { GmailMark } from "@/components/ui/google-mark";
import { ActionMenu, type MenuAction } from "@/components/ui/menu";
import { buttonClass, cn, inputClass, textareaClass } from "@/components/ui/styles";
import { Label, ListEditor, Section, field } from "@/components/interview-dialog";
import { openAfter } from "@/components/interview-panel";
import { copyFormatted } from "@/lib/interviews";
import { OFFER_STATUS, offerApi, parseSalary, salaryLabel, type Offer, type OfferInput, type OfferOverview } from "@/lib/offers";

type Busy = "" | "load" | "save" | "send" | "copy" | "compose" | "sent" | "upload" | "remove" | "respond" | "intake";
const FILE_TYPES = ".pdf,.doc,.docx,.xls,.xlsx,.png,.jpg,.jpeg";
const pill = (on: boolean) => cn("h-9 rounded-full px-4 text-sm font-semibold transition",
  on ? "bg-white text-slate-900 shadow-sm dark:bg-white/15 dark:text-white" : "text-slate-500 hover:text-slate-900 dark:hover:text-white");

function initial(view: OfferOverview): OfferInput {
  const o = view.offer, d = view.defaults;
  return o
    ? { position: o.position, salary: o.salary == null ? null : String(Number(o.salary)), salary_period: o.salary_period, start_date: o.start_date, reply_by: o.reply_by,
        documents: o.documents, guideline: o.guideline, password_hint: o.password_hint, cc: o.cc, signature: view.signature }
    : { position: d.position, salary: null, salary_period: "month", start_date: null, reply_by: d.reply_by, documents: d.documents,
        guideline: d.guideline, password_hint: d.password_hint, cc: [], signature: view.signature };
}

const salaryText = (value: string | null) => value == null ? "" : String(Number(value));
const emailProblem = (value: string) => /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.trim()) ? null : value;

/**
 * After an accepted offer: the role is filled, so offer to close the vacancy's intake or archive it.
 * Returns [ask, element]; ask() resolves once HR has chosen (or skipped).
 */
export function useRoleFilled(onError: (message: string) => void) {
  const [choose, element] = useChoice<"close" | "archive">();
  async function ask(vacancyId: number, role: string) {
    const answer = await choose({ title: "Role filled?", icon: <Handshake />, cancelLabel: "Not now", message: <>
      If this hire fills <b>{role}</b>, close its intake so no new candidates apply. Archive it to also make it read-only.
      You can still do either later from the vacancy page.</>,
      choices: [{ value: "archive", label: "Archive vacancy", variant: "secondary" }, { value: "close", label: "Close intake", variant: "primary" }] });
    if (!answer) return null;
    try {
      if (answer === "close") await offerApi.closeIntake(vacancyId); else await offerApi.archive(vacancyId);
      return answer;
    } catch (e) { onError((e as Error).message); return null; }
  }
  return [ask, element] as const;
}

/** The candidate's offer email for the form as it stands (a draft), or as it was sent. */
function OfferPreview({ applicationId, form, offer, editable }: { applicationId: number; form: OfferInput; offer: Offer | null; editable: boolean }) {
  const [email, setEmail] = useState<{ to: string; cc: string[]; subject: string; html: string } | null>(null);
  const [loading, setLoading] = useState(false);
  const [height, setHeight] = useState(560);
  const frame = useRef<HTMLIFrameElement>(null);
  const body = JSON.stringify(form);
  const offerId = offer?.id;
  useEffect(() => {
    let live = true;
    const timer = window.setTimeout(() => {
      setLoading(true);
      const load = editable || !offerId ? offerApi.preview(applicationId, JSON.parse(body)) : offerApi.email(offerId);
      load.then(result => { if (live) setEmail(result); }, () => undefined).finally(() => { if (live) setLoading(false); });
    }, editable ? 450 : 0);
    return () => { live = false; window.clearTimeout(timer); };
  }, [applicationId, body, editable, offerId]);

  return <div className="flex min-h-full flex-col gap-3">
    <p className="flex items-center gap-2 text-[13px] font-semibold text-slate-600 dark:text-slate-500">Email preview
      {editable && <span className="font-normal text-slate-400">· updates as you type</span>}{loading && <Spinner className="size-3.5 text-brand-500" />}</p>
    <div className="overflow-hidden rounded-2xl bg-white shadow-[0_1px_3px_rgb(0_0_0/0.06)] ring-1 ring-slate-200/70 dark:ring-white/10">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 border-b border-slate-200/80 px-4 py-2.5 text-xs text-slate-600 dark:border-white/10 dark:bg-[#2b292d] dark:text-slate-500">
        <dt className="font-semibold text-slate-800 dark:text-white">To</dt><dd className="truncate">{email?.to || "No email on file"}</dd>
        {!!email?.cc.length && <><dt className="font-semibold text-slate-800 dark:text-white">Cc</dt><dd className="truncate">{email.cc.join(", ")}</dd></>}
        <dt className="font-semibold text-slate-800 dark:text-white">Subject</dt><dd className="truncate">{email?.subject ?? "…"}</dd>
        {!!offer?.attachments.length && <><dt className="font-semibold text-slate-800 dark:text-white">Files</dt>
          <dd className="flex flex-wrap gap-1">{offer.attachments.map(a => <Badge key={a.id} className="min-w-0 max-w-full whitespace-normal break-all">{a.filename}</Badge>)}</dd></>}
      </dl>
      {email ? <iframe ref={frame} title="Offer email preview" sandbox="allow-same-origin" srcDoc={`<style>body{margin:16px}</style>${email.html}`} style={{ height }}
          onLoad={() => { const doc = frame.current?.contentDocument; if (doc) setHeight(doc.documentElement.scrollHeight + 4); }} className="block w-full bg-white" />
        : <div className="grid h-80 place-items-center"><Spinner className="text-brand-500" /></div>}
    </div>
  </div>;
}

/**
 * Prepare and send a job offer, then record the candidate's answer. The terms are only recorded (no salary check):
 * HR already agreed them with the candidate. Opens on the application's current offer, or a new draft.
 */
export function OfferDialog({ applicationId, onClose, onChange }: {
  applicationId: number; onClose: () => void; onChange?: (view: OfferOverview) => void;
}) {
  const [view, setView] = useState<OfferOverview | null>(null);
  const [form, setForm] = useState<OfferInput | null>(null);
  const [salary, setSalary] = useState("");
  const [saved, setSaved] = useState("");
  const [busy, setBusy] = useState<Busy>("load");
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [details, setDetails] = useState(false);
  const [answer, setAnswer] = useState<"accepted" | "declined" | null>(null);
  const [reason, setReason] = useState("");
  const [confirm, confirmDialog] = useConfirm();
  const [askFilled, filledDialog] = useRoleFilled(setError);
  const upload = useRef<HTMLInputElement>(null);

  function adopt(next: OfferOverview) {
    const values = initial(next);
    setView(next); setForm(values); setSalary(salaryText(values.salary)); setSaved(JSON.stringify(values));
    onChange?.(next);
  }
  useEffect(() => {
    let live = true;
    offerApi.overview(applicationId).then(next => {
      if (!live) return;
      const values = initial(next);
      setView(next); setForm(values); setSalary(salaryText(values.salary)); setSaved(JSON.stringify(values));
    }, e => { if (live) setError((e as Error).message); }).finally(() => { if (live) setBusy(""); });
    return () => { live = false; };
  }, [applicationId]);

  async function run(which: Busy, action: () => Promise<void>) {
    setBusy(which); setError(""); setStatus("");
    try { await action(); } catch (e) { setError((e as Error).message); } finally { setBusy(""); }
  }

  const offer = view?.offer ?? null;
  const editable = !!view?.can_edit;
  const parsed = parseSalary(salary);
  const current: OfferInput | null = form && { ...form, salary: parsed === undefined ? form.salary : parsed, cc: form.cc.map(c => c.trim()).filter(Boolean) };
  const dirty = !!current && JSON.stringify(current) !== saved;
  const badCc = current?.cc.map(emailProblem).filter(Boolean) ?? [];
  const toSave = current ? [
    !current.position.trim() && "add the position",
    parsed === undefined && "enter the salary as a number, e.g. 6500",
    badCc.length > 0 && `check the CC address ${badCc[0]}`,
    !current.signature.name.trim() && "add your name to the signature",
    current.start_date && current.reply_by && current.reply_by > current.start_date && "set the reply-by date before the start date",
  ].filter(Boolean) as string[] : [];
  const toSend = current ? [
    ...toSave,
    current.salary == null && parsed !== undefined && "add the salary",
    !current.start_date && "choose the start date",
    !current.reply_by && "choose the reply-by date",
  ].filter(Boolean) as string[] : [];
  const google = view?.google;
  const canGmail = !!(google?.connected && google.gmail && view?.candidate.email);

  const set = <K extends keyof OfferInput>(key: K, value: OfferInput[K]) => setForm(f => f && ({ ...f, [key]: value }));

  /** Save the draft when it has changes; returns the offer id. */
  async function persist() {
    if (!current) throw new Error("The offer is still loading.");
    if (!dirty && offer) return offer.id;
    const next = await offerApi.save(applicationId, current);
    adopt(next);
    return next.offer!.id;
  }
  const save = () => run("save", async () => { await persist(); setStatus("Draft saved."); });

  async function send() {
    if (!view) return;
    const files = offer?.attachments.length ?? 0;
    if (!(await confirm({ title: "Send the offer?", confirmLabel: "Send offer", icon: <GmailMark bare className="h-auto w-10" />, plainIcon: true,
      message: `Sends it to ${view.candidate.email}${current?.cc.length ? ` (cc ${current.cc.join(", ")})` : ""} from your Gmail (${google?.email}), exactly as in the preview${files ? `, with ${files} file${files > 1 ? "s" : ""} attached` : ", with no files attached"}. After sending, the offer can no longer be edited.` }))) return;
    await run("send", async () => {
      const id = await persist();
      const result = await offerApi.send(id);
      adopt(result);
      setStatus(`Sent to ${result.sent_to} from ${result.sent_from}. A copy is in your Gmail Sent folder.`);
    });
  }
  const copy = () => run("copy", async () => {
    await copyFormatted(await offerApi.email(await persist()));
    setStatus(`Email copied. Paste it into a new Gmail message${offer?.attachments.length ? ", attach the files" : ""} and send it, then mark it as sent.`);
  });
  const compose = () => run("compose", () => openAfter(async () => {
    const content = await offerApi.email(await persist());
    setStatus(`Gmail opened with the email in plain text.${content.attachments.length ? " Attach the files there," : ""} Send it, then mark it as sent here.`);
    return content.compose_url;
  }));
  async function markSent() {
    if (!(await confirm({ title: "Mark the offer as sent?", confirmLabel: "Mark as sent",
      message: "Only do this once the candidate has the email. After this, the offer can no longer be edited." }))) return;
    await run("sent", async () => { adopt(await offerApi.sent(await persist())); setStatus("Marked as sent."); });
  }

  const attach = (files: FileList | null) => run("upload", async () => {
    const id = await persist();
    let next: OfferOverview | null = null;
    for (const file of Array.from(files ?? [])) next = await offerApi.addAttachment(id, file);
    if (next) adopt(next);
    if (upload.current) upload.current.value = "";
  });
  const detach = (attachmentId: number) => run("remove", async () => { if (offer) adopt(await offerApi.removeAttachment(offer.id, attachmentId)); });

  async function respond() {
    if (!offer || !answer || !view) return;
    if (answer === "declined" && !(await confirm({ title: "Record the offer as declined?", tone: "danger", confirmLabel: "Offer declined",
      message: "The application moves to Rejected with the reason “Offer declined”. You can change the decision later on the review page." }))) return;
    await run("respond", async () => {
      adopt(await offerApi.respond(offer.id, answer, reason.trim()));
      setAnswer(null); setReason("");
      if (answer === "accepted") {
        const done = await askFilled(view.vacancy_id, view.role);
        setStatus(done === "close" ? "Hired. Intake closed." : done === "archive" ? "Hired. Vacancy archived." : "Hired.");
      } else setStatus("Recorded as declined.");
    });
  }

  const more: MenuAction[] = [
    { label: "Copy formatted email", icon: <Copy />, onSelect: () => void copy() },
    { label: "Open in Gmail", icon: <ExternalLink />, onSelect: () => void compose() },
    { label: "Mark as sent", icon: <Check />, onSelect: () => void markSent(), separatorBefore: true },
  ];
  const sending = toSend.length > 0;

  return <Dialog open onClose={onClose} dismissible={!busy || busy === "load"} size="xl" icon={<Handshake />}
    title={!offer ? "Prepare offer" : editable ? "Offer draft" : OFFER_STATUS[offer.status]}
    description={view ? <>{view.candidate.name || "Candidate"} · {view.role}</> : "Loading…"}>
    {!view || !form || !current
      ? <div className="grid min-h-80 place-items-center p-8">{error ? <Alert>{error}</Alert> : <Spinner className="text-brand-500" />}</div>
      : <div className="flex min-h-0 flex-1 flex-col">
      <div className="grid min-h-0 flex-1 overflow-y-auto lg:grid-cols-[minmax(0,5fr)_minmax(0,6fr)] lg:overflow-hidden">
        <div className="space-y-6 px-6 py-6 sm:px-7 lg:overflow-y-auto lg:border-r lg:border-slate-200/70 lg:overscroll-contain dark:lg:border-white/10">
          {editable ? <>
            <Section title="Offer terms">
              <label className="block"><Label>Position</Label><input maxLength={200} value={form.position} onChange={e => set("position", e.target.value)} className={field} /></label>
              <div className="grid gap-3 sm:grid-cols-[1fr_auto]">
                <label className="block"><Label hint="As agreed with the candidate">Salary</Label>
                  <span className="relative block"><span aria-hidden className="pointer-events-none absolute inset-y-0 left-4 grid place-items-center text-sm font-semibold text-slate-500">RM</span>
                    <input inputMode="decimal" placeholder="6,500" value={salary} aria-invalid={parsed === undefined} onChange={e => setSalary(e.target.value)} className={cn(field, "pl-12 tabular-nums")} /></span></label>
                <div><Label>Per</Label>
                  <div role="radiogroup" aria-label="Salary period" className="inline-flex gap-1 rounded-full bg-slate-100 p-1 dark:bg-white/[0.06]">
                    {(["month", "year"] as const).map(p => <button key={p} type="button" role="radio" aria-checked={form.salary_period === p} onClick={() => set("salary_period", p)} className={pill(form.salary_period === p)}>{p === "month" ? "Month" : "Year"}</button>)}
                  </div></div>
              </div>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block"><Label>Start date</Label><input type="date" value={form.start_date ?? ""} onChange={e => set("start_date", e.target.value || null)} className={field} /></label>
                <label className="block"><Label hint="Shown in the email">Reply by</Label><input type="date" value={form.reply_by ?? ""} onChange={e => set("reply_by", e.target.value || null)} className={field} /></label>
              </div>
            </Section>

            <Section title="Recipients">
              <p className="text-[13px] text-slate-600 dark:text-slate-500"><span className="font-semibold text-slate-800 dark:text-white">To</span> {view.candidate.email || "No email on file. Copy the email and send it yourself."}</p>
              <div><Label hint="Optional, e.g. the hiring manager">CC</Label>
                <ListEditor label="CC address" items={form.cc} onChange={items => set("cc", items)} addLabel="Add CC email" /></div>
            </Section>

            <Section title="Files to attach">
              {offer?.attachments.length ? <ul className="space-y-1.5">{offer.attachments.map(a => <li key={a.id} className="flex items-center gap-3 rounded-2xl bg-white px-3.5 py-2.5 ring-1 ring-inset ring-slate-200/90 dark:bg-white/[0.04] dark:ring-white/10">
                <FileText aria-hidden className="size-4 shrink-0 text-brand-600 dark:text-[#cfc6ff]" />
                <a href={offerApi.attachmentUrl(offer.id, a.id)} className="min-w-0 flex-1 truncate text-sm font-medium text-slate-800 hover:underline dark:text-slate-700">{a.filename}</a>
                <span className="shrink-0 text-xs tabular-nums text-slate-400">{a.size}</span>
                <button type="button" aria-label={`Remove ${a.filename}`} disabled={!!busy} onClick={() => void detach(a.id)} className="grid size-6 shrink-0 place-items-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-white/10"><X className="size-3.5" /></button>
              </li>)}</ul> : <p className="text-[13px] text-slate-500 dark:text-slate-400">Attach the offer letter and the forms listed in the email. Password-protect them as the email says.</p>}
              <input ref={upload} type="file" multiple accept={FILE_TYPES} className="sr-only" aria-label="Choose files" onChange={e => void attach(e.target.files)} />
              <div className="flex flex-wrap items-center gap-3">
                <button type="button" disabled={!!busy || toSave.length > 0} onClick={() => upload.current?.click()} className={buttonClass({ variant: "secondary", size: "sm" })}>
                  {busy === "upload" ? <Spinner /> : <Paperclip data-button-icon aria-hidden />}Attach files</button>
                <span className="text-xs text-slate-400">PDF, Word, Excel or images · up to 5 MB each, 10 MB in total</span>
              </div>
            </Section>

            {details ? <Section id="offer-email-details" title="Email content and signature">
                <div><Label hint="Listed as attached">Documents</Label><ListEditor label="Document" items={form.documents} onChange={items => set("documents", items)} numbered addLabel="Add document" /></div>
                <div><Label>Guideline</Label><ListEditor label="Guideline point" items={form.guideline} onChange={items => set("guideline", items)} addLabel="Add guideline point" /></div>
                <label className="block"><Label hint="Leave blank if the files have no password">Password format</Label>
                  <input maxLength={200} value={form.password_hint} onChange={e => set("password_hint", e.target.value)} className={cn(inputClass, "h-10 text-sm")} /></label>
                <div><Label hint="Saved for your next emails">Your signature</Label>
                  <div className="grid gap-2 sm:grid-cols-3">
                    <input aria-label="Signature name" placeholder="Name" maxLength={80} value={form.signature.name} onChange={e => set("signature", { ...form.signature, name: e.target.value })} className={cn(inputClass, "h-10 text-sm")} />
                    <input aria-label="Job title" placeholder="Job title" maxLength={120} value={form.signature.title} onChange={e => set("signature", { ...form.signature, title: e.target.value })} className={cn(inputClass, "h-10 text-sm")} />
                    <input aria-label="Mobile" placeholder="Mobile" maxLength={40} value={form.signature.phone} onChange={e => set("signature", { ...form.signature, phone: e.target.value })} className={cn(inputClass, "h-10 text-sm")} />
                  </div></div>
              </Section>
              : <button type="button" onClick={() => setDetails(true)} className="flex w-full items-center justify-between rounded-2xl px-4 py-3 text-left text-sm ring-1 ring-inset ring-slate-200/80 transition hover:ring-brand-300 dark:ring-white/10">
                  <span><span className="font-medium text-slate-900 dark:text-white">Email content and signature</span>
                    <span className="block text-xs text-slate-500">{form.documents.length} documents · {form.guideline.length} guideline points · signed {form.signature.name || "—"}{form.signature.title ? `, ${form.signature.title}` : ""}</span></span>
                  <span className="text-xs font-semibold text-brand-700 dark:text-[#cfc6ff]">Edit</span>
                </button>}
            {view.blocked && <Alert tone="warning">{view.blocked}</Alert>}
          </> : <>
            {offer ? <Sent offer={offer} candidate={view.candidate.name} /> : <Alert tone="warning">{view.blocked ?? "This offer cannot be prepared now."}</Alert>}
            {offer && view.can_respond && <Section title="The candidate's answer">
              <div role="radiogroup" aria-label="Answer" className="grid grid-cols-2 gap-2">
                {(["accepted", "declined"] as const).map(a => <button key={a} type="button" role="radio" aria-checked={answer === a} onClick={() => setAnswer(a)}
                  className={cn("flex items-center justify-center gap-2 rounded-full px-4 py-2.5 text-sm font-semibold ring-1 ring-inset transition",
                    answer === a ? a === "accepted" ? "bg-[#1f9d63] text-white ring-[#1f9d63]" : "bg-[#d9534f] text-white ring-[#d9534f]"
                      : "bg-white text-slate-700 ring-slate-200 hover:ring-brand-300 dark:bg-white/5 dark:text-slate-600 dark:ring-white/15")}>
                  {a === "accepted" ? <Handshake aria-hidden className="size-4" /> : <CircleX aria-hidden className="size-4" />}{a === "accepted" ? "Accepted" : "Declined"}</button>)}
              </div>
              {answer === "declined" && <label className="block"><Label hint="Optional">Reason</Label>
                <textarea rows={2} maxLength={2000} placeholder="e.g. Took another offer" value={reason} onChange={e => setReason(e.target.value)} className={cn(textareaClass, "field-sizing-content min-h-16 py-3 text-sm")} /></label>}
              {answer && <p className="text-xs leading-5 text-slate-500">{answer === "accepted" ? "The card moves to Hired on the Pipeline." : "The card moves to Rejected, tagged Offer declined."}</p>}
            </Section>}
            {offer?.status === "accepted" && view.offer && <button type="button" disabled={!!busy} onClick={() => void run("intake", async () => {
                const done = await askFilled(view.vacancy_id, view.role);
                if (done) setStatus(done === "close" ? "Intake closed." : "Vacancy archived.");
              })} className={buttonClass({ variant: "secondary", size: "sm" })}><Archive data-button-icon aria-hidden />Close intake or archive the vacancy</button>}
          </>}
        </div>

        <div className="bg-slate-50/80 px-6 py-6 sm:px-7 lg:overflow-y-auto lg:overscroll-contain dark:bg-white/[0.02]">
          <OfferPreview applicationId={applicationId} form={current} offer={offer} editable={editable} />
        </div>
      </div>

      <div className="flex shrink-0 flex-col gap-3 border-t border-slate-200/70 bg-white/70 px-6 py-4 sm:flex-row sm:items-center sm:px-7 dark:border-white/10 dark:bg-transparent">
        {error ? <p role="alert" className="min-w-0 flex-1 text-[13px] font-medium text-red-700 dark:text-red-300">{error}</p>
          : status ? <p role="status" className="min-w-0 flex-1 text-[13px] font-medium text-emerald-700 dark:text-emerald-300">{status}</p>
          : <p role="status" className="min-w-0 flex-1 text-[13px] text-amber-800 dark:text-amber-300">
              {editable ? toSave.length ? `To save, ${toSave.join(", ")}.` : sending ? `To send, ${toSend.join(", ")}.` : dirty ? "Unsaved changes." : "" : ""}</p>}
        <div className="flex flex-col-reverse gap-2 sm:flex-row sm:items-center">
          <button type="button" disabled={!!busy && busy !== "load"} onClick={onClose} className={buttonClass({ variant: "ghost" })}>{editable ? "Cancel" : "Close"}</button>
          {editable && <>
            <button type="button" disabled={!!busy || toSave.length > 0 || (!dirty && !!offer)} onClick={() => void save()} className={buttonClass({ variant: "secondary" })}>{busy === "save" && <Spinner />}Save draft</button>
            {canGmail
              ? <span className="flex gap-2">
                  <button type="button" disabled={!!busy || sending} onClick={() => void send()} className={buttonClass()}>{busy === "send" ? <Spinner /> : <GmailMark bare />}Send from my Gmail</button>
                  <ActionMenu label="Other ways to send" actions={more} disabled={!!busy || sending} />
                </span>
              : <span className="flex gap-2">
                  <button type="button" disabled={!!busy || sending} onClick={() => void copy()} className={buttonClass({ variant: "secondary" })}>{busy === "copy" ? <Spinner /> : <Copy data-button-icon aria-hidden />}Copy email</button>
                  <button type="button" disabled={!!busy || sending} onClick={() => void markSent()} className={buttonClass()}>{busy === "sent" ? <Spinner /> : <Send data-button-icon aria-hidden />}Mark as sent</button>
                </span>}
          </>}
          {!editable && offer && view.can_respond && <button type="button" disabled={!!busy || !answer} onClick={() => void respond()}
            className={buttonClass({ variant: answer === "declined" ? "danger" : "primary" })}>{busy === "respond" && <Spinner />}{answer === "declined" ? "Record as declined" : "Record as accepted"}</button>}
        </div>
      </div>
    </div>}
    {confirmDialog}
    {filledDialog}
  </Dialog>;
}

const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2027-01-01" as "Fri, 1 Jan 2027". */
function longDay(iso: string | null) {
  if (!iso) return "—";
  const [y, m, d] = iso.split("-").map(Number);
  return `${DAYS[new Date(y, m - 1, d).getDay()]}, ${d} ${MONTHS[m - 1]} ${y}`;
}
function todayIso() {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}
/** How long the candidate has left to reply, while the offer waits for an answer. */
function dueChip(replyBy: string | null, today: string): [string, BadgeTone] | null {
  if (!replyBy) return null;
  const days = Math.round((Date.parse(replyBy) - Date.parse(today)) / 86_400_000);
  if (days < 0) return [`Overdue by ${-days} day${days < -1 ? "s" : ""}`, "danger"];
  return days === 0 ? ["Due today", "warning"] : days === 1 ? ["Due tomorrow", "warning"] : [`In ${days} days`, "neutral"];
}

const STAMP = {
  sent: ["Sent", "border-[#6d4ae0] text-[#6d4ae0] dark:border-[#a594ff] dark:text-[#cfc6ff]"],
  accepted: ["Accepted", "border-[#1f9d63] text-[#1f9d63] dark:border-[#5fcf97] dark:text-[#8be3b6]"],
  declined: ["Declined", "border-[#d9534f] text-[#d9534f] dark:border-[#e98884] dark:text-[#f3a29c]"],
} as const;

/** A sent offer, fixed, shown as the letter the candidate received: the terms, the files, and a stamp for where it stands. */
function Sent({ offer, candidate }: { offer: Offer; candidate: string }) {
  const [today] = useState(todayIso);
  const chip = offer.status === "sent" ? dueChip(offer.reply_by, today) : null;
  const [stamp, stampTone] = STAMP[offer.status === "draft" ? "sent" : offer.status];
  const stampDate = (offer.status === "sent" ? offer.sent_at : offer.responded_at)?.split(",")[0];
  const row = (label: string, value: ReactNode) => <div className="flex items-baseline gap-2 text-sm">
    <span className="shrink-0 text-slate-500 dark:text-slate-400">{label}</span>
    <span aria-hidden className="mb-1 min-w-4 flex-1 border-b border-dotted border-slate-300 dark:border-white/20" />
    <span className="text-right font-semibold text-slate-900 dark:text-white">{value}</span></div>;
  return <div className="relative rounded-2xl bg-[#fcfbff] px-6 pt-5 pb-6 shadow-[0_1px_0_#ece7fb,0_8px_24px_-12px_rgb(76_47_184/0.25)] ring-1 ring-[#ece7fb] dark:bg-white/[0.03] dark:shadow-none dark:ring-white/10">
    <p className="pr-28 text-[15px] font-semibold text-slate-900 dark:text-white">Offer of employment</p>
    <p className="pr-28 text-xs text-slate-500 dark:text-slate-400">To {candidate || "the candidate"}</p>
    <span className={cn("absolute top-4 right-5 rotate-[-8deg] rounded-xl border-2 px-2.5 py-1 text-center", stampTone)}>
      <span className="block text-[13px] font-bold">{stamp}</span>{stampDate && <span className="block text-[10px] font-semibold">{stampDate}</span>}</span>
    <div className="mt-5 space-y-2.5">
      {row("Position", offer.position)}
      {row("Salary", salaryLabel(offer) ?? "—")}
      {row("Start date", longDay(offer.start_date))}
      {row("Reply by", <span className="inline-flex flex-wrap items-center justify-end gap-2">{longDay(offer.reply_by)}
        {chip && <Badge tone={chip[1]} className="text-[11px]">{chip[0]}</Badge>}</span>)}
      {offer.decline_reason && row("Reason", offer.decline_reason)}
    </div>
    {offer.attachments.length > 0 && <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-dashed border-[#e2dafc] pt-4 dark:border-white/10">
      <span className="text-xs text-slate-500 dark:text-slate-400">Attached</span>
      {offer.attachments.map(a => <a key={a.id} href={offerApi.attachmentUrl(offer.id, a.id)} title={`Download ${a.filename}`}
        className="inline-flex max-w-full items-center gap-1.5 rounded-full bg-[#f3f0fd] px-3 py-1.5 text-xs font-medium text-[#3a2391] hover:bg-[#ebe5fd] dark:bg-white/[0.07] dark:text-[#ddd3ff] dark:hover:bg-white/10">
        <FileText aria-hidden className="size-3.5 shrink-0" /><span className="truncate">{a.filename}</span><span className="shrink-0 opacity-60">· {a.size}</span></a>)}
    </div>}
    <p className="mt-3 text-[11.5px] text-slate-500 dark:text-slate-400">Sent {offer.sent_at}{offer.sent_by ? ` by ${offer.sent_by}` : ""}
      {offer.responded_at && ` · answer recorded ${offer.responded_at}${offer.responded_by ? ` by ${offer.responded_by}` : ""}`}</p>
  </div>;
}
