"use client";

import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Bell, Camera, Check, Download, KeyRound, Laptop, Link2, LogOut, Monitor, Palette, ShieldCheck, Smartphone, Tablet, UserRound } from "lucide-react";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Badge, Skeleton, Spinner } from "@/components/ui/feedback";
import { FormMessage, PasswordField, TextField } from "@/components/ui/form";
import { GmailMark, GoogleCalendarMark, GoogleMark } from "@/components/ui/google-mark";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { useThemePreference } from "@/components/ui/theme-toggle";
import { Avatar } from "@/components/user-menu";
import { accountApi, NOTIFICATION_KINDS, type NotificationKind, type SessionItem } from "@/lib/account";
import { adminRequest as request } from "@/lib/admin-api";
import { photoUrl, type Identity } from "@/lib/api";
import { formatDateTime } from "@/lib/datetime";
import { interviewApi, type GoogleStatus } from "@/lib/interviews";
import { roleLabel } from "@/lib/roles";
import { setPreference, type ThemePreference } from "@/lib/theme";
import { setSearchParams } from "@/lib/url-state";

type Tab = "profile" | "security" | "connected" | "notifications" | "appearance" | "privacy";
const TABS: { key: Tab; label: string; icon: typeof UserRound; staff?: boolean; candidate?: boolean }[] = [
  { key: "profile", label: "Profile", icon: UserRound },
  { key: "security", label: "Security", icon: ShieldCheck },
  { key: "connected", label: "Connected accounts", icon: Link2, staff: true },
  { key: "notifications", label: "Notifications", icon: Bell, staff: true },
  { key: "appearance", label: "Appearance", icon: Palette },
  { key: "privacy", label: "Privacy", icon: KeyRound, candidate: true },
];

const muted = "text-slate-500 dark:text-[#a59fb3]";
const panel = cn(cardClass, "p-5 sm:p-6");

function errorText(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function PanelHead({ title, text, action }: { title: string; text?: ReactNode; action?: ReactNode }) {
  return <div className="flex flex-wrap items-start justify-between gap-3">
    <div className="min-w-0">
      <h3 className="text-[15px] font-semibold text-slate-900 dark:text-white">{title}</h3>
      {text && <p className={cn("mt-1 max-w-prose text-sm leading-6", muted)}>{text}</p>}
    </div>
    {action}
  </div>;
}

/** The signed-in person's Settings: one section at a time, chosen from the list (kept in the address as ?tab=). */
export function AccountSettings({ user: initial }: { user: Identity }) {
  const router = useRouter();
  const params = useSearchParams();
  const [user, setUser] = useState(initial);
  const staff = user.roles.some(role => role === "hr" || role === "hiring_manager");
  const tabs = TABS.filter(tab => (!tab.staff || staff) && (!tab.candidate || !staff));
  const asked = params.get("tab") as Tab | null;
  const [tab, setTab] = useState<Tab>(tabs.some(t => t.key === asked) ? asked as Tab : params.get("google") ? "connected" : "profile");

  function choose(next: Tab) {
    setTab(next); setSearchParams({ tab: next === "profile" ? null : next, google: null });
  }
  // Server-rendered parts (the account card in the sidebar) read the identity again after a change.
  const changed = useCallback((next: Identity) => { setUser(next); router.refresh(); }, [router]);

  return <div className="mt-7 grid gap-6 lg:grid-cols-[14.5rem_minmax(0,1fr)] lg:gap-8">
    <nav aria-label="Settings sections" className="-mx-4 overflow-x-auto px-4 lg:mx-0 lg:overflow-visible lg:px-0">
      <ul className="flex gap-1.5 lg:sticky lg:top-8 lg:flex-col">
        {tabs.map(({ key, label, icon: Icon }) => <li key={key}>
          <button type="button" onClick={() => choose(key)} aria-current={tab === key ? "page" : undefined}
            className={cn("flex w-full items-center gap-2.5 whitespace-nowrap rounded-full px-4 py-2.5 text-left text-sm font-medium transition",
              tab === key ? "bg-[#ece6ff] text-[#3f2596] dark:bg-[#a594ff]/15 dark:text-[#e4ddff]"
                : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-[#bdb6cc] dark:hover:bg-white/[0.06] dark:hover:text-white")}>
            <Icon aria-hidden className="size-4 shrink-0" />{label}
          </button>
        </li>)}
      </ul>
    </nav>
    <div className="min-w-0 max-w-3xl space-y-5">
      {tab === "profile" && <ProfileSection user={user} staff={staff} onChange={changed} />}
      {tab === "security" && <SecuritySection />}
      {tab === "connected" && <ConnectedSection flag={params.get("google")} />}
      {tab === "notifications" && <NotificationsSection />}
      {tab === "appearance" && <AppearanceSection />}
      {tab === "privacy" && <PrivacySection />}
    </div>
  </div>;
}

/* ---- Profile ---------------------------------------------------------------------------------------------- */

function ProfileSection({ user, staff, onChange }: { user: Identity; staff: boolean; onChange: (user: Identity) => void }) {
  const blank = { first_name: user.first_name ?? "", last_name: user.last_name ?? "", phone: user.phone ?? "",
    job_title: user.job_title ?? "", department: user.department ?? "" };
  const [form, setForm] = useState(blank);
  const [saved, setSaved] = useState(blank);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "danger" | "success"; text: string } | null>(null);
  const dirty = JSON.stringify(form) !== JSON.stringify(saved);
  const set = (key: keyof typeof form) => (event: { target: { value: string } }) => { setForm(f => ({ ...f, [key]: event.target.value })); setMessage(null); };

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setMessage(null);
    try {
      const next = await accountApi.saveProfile(staff ? form : { first_name: form.first_name, last_name: form.last_name, phone: form.phone });
      const now = { first_name: next.first_name ?? "", last_name: next.last_name ?? "", phone: next.phone ?? "",
        job_title: next.job_title ?? "", department: next.department ?? "" };
      setForm(now); setSaved(now); onChange(next);
      setMessage({ tone: "success", text: "Profile saved." });
    } catch (error) { setMessage({ tone: "danger", text: errorText(error, "Your profile could not be saved.") }); }
    finally { setBusy(false); }
  }

  return <>
    <header><h2 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-white">Profile</h2>
      <p className={cn("mt-1 text-sm", muted)}>How you appear to colleagues{staff ? "" : " and the hiring team"} in WeHire.</p></header>
    <PhotoPanel user={user} onChange={onChange} />
    <form onSubmit={save} className={panel} noValidate>
      <PanelHead title="Details" />
      <div className="mt-5 grid gap-4 sm:grid-cols-2">
        <TextField label="First name" value={form.first_name} onChange={set("first_name")} autoComplete="given-name" required maxLength={80} />
        <TextField label="Last name" value={form.last_name} onChange={set("last_name")} autoComplete="family-name" required maxLength={80} />
        <TextField label={staff ? "Contact number (optional)" : "Contact number"} value={form.phone} onChange={set("phone")} type="tel"
          autoComplete="tel" placeholder="+60 12-000 0000" maxLength={40} required={!staff} />
        <TextField label="Email" value={user.email} readOnly disabled hint={staff ? "Your administrator manages sign-in emails." : "Your sign-in email can't be changed here."} />
        {staff && <>
          <TextField label="Job title" value={form.job_title} onChange={set("job_title")} placeholder="e.g. Talent acquisition lead" maxLength={120} autoComplete="organization-title" />
          <TextField label="Department" value={form.department} onChange={set("department")} placeholder="e.g. People & Culture" maxLength={120} />
        </>}
      </div>
      {staff && <div className="mt-5 flex flex-wrap items-center gap-2 border-t border-slate-200/70 pt-4 dark:border-white/10">
        <span className={cn("text-sm", muted)}>Access</span>
        {user.roles.map(role => <Badge key={role} tone="brand">{roleLabel(role)}</Badge>)}
        {user.is_admin && <Badge tone="brand">Admin</Badge>}
        <span className={cn("text-xs", muted)}>Set by your administrator</span>
      </div>}
      <div className="mt-5 space-y-3">
        <FormMessage message={message?.text ?? ""} tone={message?.tone} />
        <div className="flex justify-end gap-2">
          {dirty && <button type="button" onClick={() => { setForm(saved); setMessage(null); }} className={buttonClass({ variant: "ghost" })}>Discard</button>}
          <button type="submit" disabled={!dirty || busy} className={buttonClass()}>{busy && <Spinner />}Save changes</button>
        </div>
      </div>
    </form>
  </>;
}

function PhotoPanel({ user, onChange }: { user: Identity; onChange: (user: Identity) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<"upload" | "remove" | null>(null);
  const [error, setError] = useState("");

  async function upload(file: File | undefined) {
    if (!file) return;
    setBusy("upload"); setError("");
    try { onChange({ ...user, photo: await accountApi.uploadPhoto(file) }); }
    catch (e) { setError(errorText(e, "The photo could not be uploaded.")); }
    finally { setBusy(null); if (input.current) input.current.value = ""; }
  }
  async function remove() {
    setBusy("remove"); setError("");
    try { await accountApi.removePhoto(); onChange({ ...user, photo: null }); }
    catch (e) { setError(errorText(e, "The photo could not be removed.")); }
    finally { setBusy(null); }
  }

  return <section className={panel}>
    <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
      <div className="relative w-fit">
        <Avatar email={user.email} photo={photoUrl(user)} size="2xl" className="ring-4" />
        {busy === "upload" && <span className="absolute inset-0 grid place-items-center rounded-full bg-black/35 text-white"><Spinner /></span>}
      </div>
      <div className="min-w-0">
        <h3 className="text-[15px] font-semibold text-slate-900 dark:text-white">Photo</h3>
        <p className={cn("mt-1 text-sm leading-6", muted)}>A clear photo of your face helps colleagues recognise you. JPG, PNG or WebP up to 5 MB; it&apos;s cropped to a square.</p>
        <div className="mt-3 flex flex-wrap gap-2">
          <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" tabIndex={-1} aria-hidden
            onChange={event => void upload(event.target.files?.[0])} />
          <button type="button" onClick={() => input.current?.click()} disabled={busy !== null} className={buttonClass({ variant: "lavender", size: "sm" })}>
            <Camera data-button-icon aria-hidden />{user.photo ? "Change photo" : "Upload photo"}</button>
          {user.photo && <button type="button" onClick={() => void remove()} disabled={busy !== null} className={buttonClass({ variant: "ghost", size: "sm" })}>
            {busy === "remove" && <Spinner />}Remove</button>}
        </div>
      </div>
    </div>
    {error && <div className="mt-4"><FormMessage message={error} /></div>}
  </section>;
}

/* ---- Security --------------------------------------------------------------------------------------------- */

function SecuritySection() {
  return <>
    <header><h2 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-white">Security</h2>
      <p className={cn("mt-1 text-sm", muted)}>Your password and the devices signed in to your account.</p></header>
    <PasswordPanel />
    <DevicesPanel />
  </>;
}

function PasswordPanel() {
  const [values, setValues] = useState({ current: "", next: "", again: "" });
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "danger" | "success"; text: string } | null>(null);
  const [key, setKey] = useState(0);   // remounts the fields to clear them after a change
  const mismatch = values.again.length > 0 && values.again !== values.next;
  const ready = values.current && values.next.length >= 6 && values.next.length <= 128 && values.next === values.again;

  async function save(event: FormEvent) {
    event.preventDefault();
    if (!ready) return;
    setBusy(true); setMessage(null);
    try {
      const { signed_out } = await accountApi.changePassword(values.current, values.next);
      setValues({ current: "", next: "", again: "" }); setKey(k => k + 1);
      setMessage({ tone: "success", text: signed_out ? `Password changed. ${signed_out === 1 ? "1 other device was" : `${signed_out} other devices were`} signed out.` : "Password changed." });
    } catch (error) { setMessage({ tone: "danger", text: errorText(error, "Your password could not be changed.") }); }
    finally { setBusy(false); }
  }

  return <form key={key} onSubmit={save} className={panel} noValidate>
    <PanelHead title="Password" text="Changing your password signs you out on your other devices. This one stays signed in." />
    <div className="mt-5 grid gap-4 sm:grid-cols-2">
      <PasswordField label="Current password" autoComplete="current-password" className="sm:col-span-2 sm:max-w-[calc(50%-0.5rem)]"
        onValueChange={current => { setValues(v => ({ ...v, current })); setMessage(null); }} />
      <PasswordField label="New password" autoComplete="new-password" minLength={6} maxLength={128} showRequirement
        onValueChange={next => { setValues(v => ({ ...v, next })); setMessage(null); }} />
      <PasswordField label="Confirm new password" autoComplete="new-password" maxLength={128} aria-invalid={mismatch}
        hint={mismatch ? <span className="text-red-600 dark:text-red-400">The passwords don&apos;t match</span> : undefined}
        onValueChange={again => { setValues(v => ({ ...v, again })); setMessage(null); }} />
    </div>
    <div className="mt-5 space-y-3">
      <FormMessage message={message?.text ?? ""} tone={message?.tone} />
      <div className="flex justify-end"><button type="submit" disabled={!ready || busy} className={buttonClass()}>{busy && <Spinner />}Change password</button></div>
    </div>
  </form>;
}

function deviceIcon(device: string) {
  if (/iPhone|Android/.test(device)) return Smartphone;
  if (/iPad/.test(device)) return Tablet;
  if (/macOS|Windows|Linux|ChromeOS/.test(device)) return Laptop;
  return Monitor;
}

function DevicesPanel() {
  const [items, setItems] = useState<SessionItem[] | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<number | "all" | null>(null);
  const [confirm, confirmDialog] = useConfirm();

  const load = useCallback(() => accountApi.sessions().then(data => { setItems(data.items); setError(""); },
    e => setError(errorText(e, "Your devices could not be loaded."))), []);
  useEffect(() => { void load(); }, [load]);

  async function end(item: SessionItem) {
    setBusy(item.id);
    try { await accountApi.endSession(item.id); await load(); }
    catch (e) { setError(errorText(e, "That device could not be signed out.")); }
    finally { setBusy(null); }
  }
  async function endOthers() {
    const ok = await confirm({ title: "Sign out of all other devices?", message: "Every other browser signed in to your account is signed out. This one stays signed in.", confirmLabel: "Sign out others", icon: <LogOut /> });
    if (!ok) return;
    setBusy("all");
    try { await accountApi.endOtherSessions(); await load(); }
    catch (e) { setError(errorText(e, "The other devices could not be signed out.")); }
    finally { setBusy(null); }
  }

  const others = items?.filter(item => !item.current).length ?? 0;
  return <section className={panel}>
    <PanelHead title="Signed-in devices" text="Browsers where your account is signed in now. Sign out any you don't recognise, then change your password."
      action={others > 0 ? <button type="button" onClick={() => void endOthers()} disabled={busy !== null} className={buttonClass({ variant: "secondary", size: "sm" })}>
        {busy === "all" && <Spinner />}Sign out of all other devices</button> : undefined} />
    {error && <div className="mt-4"><FormMessage message={error} /></div>}
    <ul className="mt-4 divide-y divide-slate-200/70 dark:divide-white/10">
      {items === null ? [0, 1].map(i => <li key={i} className="flex items-center gap-3 py-3.5"><Skeleton className="size-10 rounded-full" /><Skeleton className="h-4 w-48" /></li>)
        : items.map(item => {
          const Icon = deviceIcon(item.device);
          return <li key={item.id} className="flex items-center gap-3.5 py-3.5">
            <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-full bg-[#f0ebff] text-[#5532c9] dark:bg-[#a594ff]/15 dark:text-[#d6ceff]"><Icon className="size-[18px]" /></span>
            <div className="min-w-0 flex-1">
              <p className="flex flex-wrap items-center gap-2 text-sm font-semibold text-slate-900 dark:text-white">{item.device}{item.current && <Badge tone="success" dot>This device</Badge>}</p>
              <p className={cn("mt-0.5 text-xs", muted)}>Signed in {formatDateTime(item.signed_in_at)}</p>
            </div>
            {!item.current && <button type="button" onClick={() => void end(item)} disabled={busy !== null} className={buttonClass({ variant: "ghost", size: "sm" })}>
              {busy === item.id && <Spinner />}Sign out</button>}
          </li>;
        })}
    </ul>
    {confirmDialog}
  </section>;
}

/* ---- Connected accounts ----------------------------------------------------------------------------------- */

const GOOGLE_FLAGS: Record<string, { tone: "success" | "danger" | "info"; text: string }> = {
  connected: { tone: "success", text: "Google is connected. You can send interview emails and add interviews to your calendar." },
  partial: { tone: "info", text: "Google is connected, but not every permission was allowed. Connect again and tick both Gmail and Calendar." },
  denied: { tone: "info", text: "Google wasn't connected because the permission screen was closed or declined." },
  failed: { tone: "danger", text: "Google couldn't be connected. Try again in a moment." },
  invalid: { tone: "danger", text: "That Google sign-in link had expired. Try connecting again." },
};

function ConnectedSection({ flag }: { flag: string | null }) {
  const [status, setStatus] = useState<GoogleStatus | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [confirm, confirmDialog] = useConfirm();
  const notice = flag ? GOOGLE_FLAGS[flag] : undefined;

  useEffect(() => {
    request<GoogleStatus>("/staff/google").then(setStatus, e => setError(errorText(e, "Your Google connection could not be checked.")));
  }, []);

  async function connect() {
    setBusy(true);
    try { await interviewApi.connectGoogle("/staff/settings?tab=connected"); }
    catch (e) { setError(errorText(e, "Google could not be opened.")); setBusy(false); }
  }
  async function disconnect() {
    const ok = await confirm({ title: "Disconnect Google?", message: "WeHire stops sending interview emails from your Gmail and adding interviews to your Google Calendar. Events already created stay in your calendar.", confirmLabel: "Disconnect", tone: "danger" });
    if (!ok) return;
    setBusy(true);
    try { setStatus(await interviewApi.disconnectGoogle()); }
    catch (e) { setError(errorText(e, "Google could not be disconnected.")); }
    finally { setBusy(false); }
  }

  return <>
    <header><h2 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-white">Connected accounts</h2>
      <p className={cn("mt-1 text-sm", muted)}>Services WeHire uses on your behalf.</p></header>
    <section className={panel}>
      <div className="flex flex-col gap-4 sm:flex-row sm:items-start">
        <span className="grid size-12 shrink-0 place-items-center rounded-2xl bg-white ring-1 ring-slate-200/80 dark:bg-white/[0.06] dark:ring-white/10"><GoogleMark className="size-6" /></span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-[15px] font-semibold text-slate-900 dark:text-white">Google</h3>
            {status?.connected && <Badge tone="success" dot>Connected</Badge>}
          </div>
          <p className={cn("mt-1 text-sm leading-6", muted)}>Send interview invitations from your Gmail and add interviews to your Google Calendar, with a Meet link for online interviews.</p>
          {status === null && !error ? <Skeleton className="mt-3 h-4 w-56" />
            : status?.connected ? <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
                <span className="font-medium text-slate-800 dark:text-white/90">{status.email}</span>
                <Badge tone={status.gmail ? "brand" : "warning"} className="py-1 pl-2"><GmailMark bare className="size-3.5" />{status.gmail ? "Gmail allowed" : "Gmail not allowed"}</Badge>
                <Badge tone={status.calendar ? "brand" : "warning"} className="py-1 pl-2"><GoogleCalendarMark className="size-3.5 rounded-[3px]" />{status.calendar ? "Calendar allowed" : "Calendar not allowed"}</Badge>
              </div>
            : status && !status.configured ? <p className={cn("mt-3 text-sm", muted)}>Google isn&apos;t set up for WeHire yet. Ask your administrator to add the Google sign-in settings.</p>
            : null}
        </div>
        {status?.configured && <div className="shrink-0">
          {status.connected
            ? <button type="button" onClick={() => void disconnect()} disabled={busy} className={buttonClass({ variant: "secondary", size: "sm" })}>{busy && <Spinner />}Disconnect</button>
            : <button type="button" onClick={() => void connect()} disabled={busy} className={buttonClass({ size: "sm" })}>{busy && <Spinner />}Connect Google</button>}
        </div>}
      </div>
      {(notice || error) && <div className="mt-4 space-y-2">
        {notice && <FormMessage message={notice.text} tone={notice.tone} />}
        {error && <FormMessage message={error} />}
      </div>}
    </section>
    {confirmDialog}
  </>;
}

/* ---- Notifications ---------------------------------------------------------------------------------------- */

function Switch({ checked, onChange, label, disabled }: { checked: boolean; onChange?: (value: boolean) => void; label: string; disabled?: boolean }) {
  return <button type="button" role="switch" aria-checked={checked} aria-label={label} disabled={disabled} onClick={() => onChange?.(!checked)}
    className={cn("relative inline-flex h-6 w-11 shrink-0 items-center rounded-full transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:cursor-not-allowed",
      checked ? "bg-[#6d4ae0] dark:bg-[#8f78f0]" : "bg-slate-200 dark:bg-white/15", disabled && "opacity-50")}>
    <span aria-hidden className={cn("inline-block size-5 rounded-full bg-white shadow-sm transition-transform", checked ? "translate-x-[1.375rem]" : "translate-x-0.5")} />
  </button>;
}

function NotificationsSection() {
  const [mutedKinds, setMuted] = useState<NotificationKind[] | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    accountApi.notificationChoices().then(data => setMuted(data.muted), e => setError(errorText(e, "Your notification choices could not be loaded.")));
  }, []);

  async function toggle(kind: NotificationKind, on: boolean) {
    if (!mutedKinds) return;
    const previous = mutedKinds;
    const next = on ? previous.filter(k => k !== kind) : [...previous, kind];
    setMuted(next); setSaving(true); setError("");
    try { setMuted((await accountApi.saveNotificationChoices(next)).muted); }
    catch (e) { setMuted(previous); setError(errorText(e, "Your choice could not be saved.")); }
    finally { setSaving(false); }
  }

  return <>
    <header><h2 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-white">Notifications</h2>
      <p className={cn("mt-1 text-sm", muted)}>Choose what appears in your notification bell. Changes save straight away.</p></header>
    <section className={panel}>
      <div className="hidden grid-cols-[minmax(0,1fr)_4.5rem_4.5rem] items-end gap-3 border-b border-slate-200/70 pb-3 text-xs font-semibold text-slate-500 sm:grid dark:border-white/10 dark:text-[#a59fb3]">
        <span>Notify me when</span><span className="text-center">In app</span><span className="text-center">Email</span>
      </div>
      <ul className="divide-y divide-slate-200/70 dark:divide-white/10">
        {NOTIFICATION_KINDS.map(({ kind, label, detail }) => <li key={kind} className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-2 py-4 sm:grid-cols-[minmax(0,1fr)_4.5rem_4.5rem]">
          <div className="min-w-0">
            <p className="text-sm font-semibold text-slate-900 dark:text-white">{label}</p>
            <p className={cn("mt-0.5 text-xs leading-5", muted)}>{detail}</p>
          </div>
          <div className="flex items-center justify-center gap-2">
            <span className={cn("text-xs sm:hidden", muted)}>In app</span>
            {mutedKinds === null ? <Skeleton className="h-6 w-11 rounded-full" />
              : <Switch checked={!mutedKinds.includes(kind)} disabled={saving} label={`${label} in the notification bell`} onChange={on => void toggle(kind, on)} />}
          </div>
          <div className="col-span-2 flex items-center justify-end gap-2 sm:col-span-1 sm:justify-center">
            <span className={cn("text-xs sm:hidden", muted)}>Email</span>
            <Switch checked={false} disabled label={`${label} by email (coming soon)`} />
          </div>
        </li>)}
      </ul>
      <p className={cn("mt-3 border-t border-slate-200/70 pt-3 text-xs leading-5 dark:border-white/10", muted)}>
        <Badge tone="neutral" className="mr-2">Coming soon</Badge>Email notifications need a company mail server, which isn&apos;t set up yet.
      </p>
      {error && <div className="mt-4"><FormMessage message={error} /></div>}
    </section>
  </>;
}

/* ---- Appearance ------------------------------------------------------------------------------------------- */

function Preview({ mode }: { mode: "light" | "dark" }) {
  const dark = mode === "dark";
  return <span aria-hidden className={cn("flex h-full w-full gap-1.5 p-2", dark ? "bg-[#17151c]" : "bg-[#f6f4fb]")}>
    <span className={cn("w-1/4 rounded-md", dark ? "bg-[#221f29]" : "bg-white")} />
    <span className="flex flex-1 flex-col gap-1.5">
      <span className={cn("h-2 w-3/5 rounded-full", dark ? "bg-[#3a3546]" : "bg-[#dcd6ea]")} />
      <span className={cn("flex-1 rounded-md", dark ? "bg-[#221f29]" : "bg-white")}><span className="m-1.5 block h-1.5 w-2/5 rounded-full bg-[#8f78f0]" /></span>
    </span>
  </span>;
}

function AppearanceSection() {
  const preference = useThemePreference();
  const name = useId();
  const options: { value: ThemePreference; label: string; text: string }[] = [
    { value: "light", label: "Light", text: "Bright and clear" },
    { value: "dark", label: "Dark", text: "Easier on the eyes at night" },
    { value: "system", label: "Match system", text: "Follows your device's setting" },
  ];
  return <>
    <header><h2 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-white">Appearance</h2>
      <p className={cn("mt-1 text-sm", muted)}>Saved in this browser.</p></header>
    <fieldset className={panel}>
      <legend className="sr-only">Theme</legend>
      <div className="grid gap-3 sm:grid-cols-3">
        {options.map(option => {
          const selected = preference === option.value;
          return <label key={option.value} className={cn("group cursor-pointer rounded-2xl p-2 ring-1 transition has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-brand-500",
            selected ? "bg-[#f6f3ff] ring-2 ring-[#8f78f0] dark:bg-[#a594ff]/10" : "ring-slate-200/80 hover:ring-[#c9bcff] dark:ring-white/10 dark:hover:ring-[#a594ff]/40")}>
            <input type="radio" name={name} value={option.value} checked={selected} onChange={() => setPreference(option.value)} className="sr-only" />
            <span className="relative block aspect-[16/10] overflow-hidden rounded-xl ring-1 ring-black/5 dark:ring-white/10">
              {option.value === "system"
                ? <span className="absolute inset-0 flex"><span className="w-1/2 overflow-hidden"><span className="block h-full w-[200%]"><Preview mode="light" /></span></span>
                    <span className="w-1/2 overflow-hidden"><span className="block h-full w-[200%] -translate-x-1/2"><Preview mode="dark" /></span></span></span>
                : <Preview mode={option.value as "light" | "dark"} />}
            </span>
            <span className="mt-2.5 flex items-center justify-between gap-2 px-1">
              <span><span className="block text-sm font-semibold text-slate-900 dark:text-white">{option.label}</span>
                <span className={cn("block text-xs", muted)}>{option.text}</span></span>
              <span aria-hidden className={cn("grid size-5 shrink-0 place-items-center rounded-full transition", selected ? "bg-[#6d4ae0] text-white" : "ring-1 ring-slate-300 dark:ring-white/25")}>
                {selected && <Check className="size-3" strokeWidth={3} />}</span>
            </span>
          </label>;
        })}
      </div>
    </fieldset>
  </>;
}

/* ---- Privacy (candidates) --------------------------------------------------------------------------------- */

function PrivacySection() {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [agreed, setAgreed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function close(event: FormEvent) {
    event.preventDefault();
    setBusy(true); setError("");
    try { await accountApi.close(password); window.location.replace("/sign-in"); }
    catch (e) { setError(errorText(e, "Your account could not be closed.")); setBusy(false); }
  }
  function dismiss() { if (!busy) { setOpen(false); setPassword(""); setAgreed(false); setError(""); } }

  return <>
    <header><h2 className="text-xl font-semibold tracking-tight text-slate-900 dark:text-white">Privacy</h2>
      <p className={cn("mt-1 text-sm", muted)}>Your personal data in WeHire.</p></header>
    <section className={panel}>
      <PanelHead title="Download your data" text="A file with your account details, the roles you applied for, which items you submitted and the resumes you uploaded."
        action={<a href={accountApi.exportUrl} download className={buttonClass({ variant: "secondary", size: "sm" })}><Download data-button-icon aria-hidden />Download my data</a>} />
    </section>
    <section className={cn(panel, "ring-1 ring-inset ring-red-200/80 dark:ring-red-400/25")}>
      <PanelHead title="Close your account" />
      <ul className={cn("mt-3 list-disc space-y-1.5 pl-5 text-sm leading-6", muted)}>
        <li>You&apos;re signed out everywhere and can&apos;t sign in to this account again.</li>
        <li>Your name, contact number, email and photo are removed from the account.</li>
        <li>Applications you submitted stay with the company as its hiring records. To ask for those to be deleted too, contact the company&apos;s HR team.</li>
        <li>You can sign up again later with the same email as a new account.</li>
      </ul>
      <div className="mt-4 flex justify-end"><button type="button" onClick={() => setOpen(true)} className={buttonClass({ variant: "danger", size: "sm" })}>Close my account</button></div>
    </section>
    <Dialog open={open} onClose={dismiss} dismissible={!busy} title="Close your account?" description="This can't be undone. Enter your password to confirm.">
      <form onSubmit={close} className="space-y-4">
        <PasswordField label="Password" autoComplete="current-password" onValueChange={value => { setPassword(value); setError(""); }} />
        <label className="flex items-start gap-2.5 text-sm text-slate-700 dark:text-white/85">
          <input type="checkbox" checked={agreed} onChange={event => setAgreed(event.target.checked)} className="mt-0.5 size-4 accent-[#dc2626]" />
          I understand my account will be closed and my details removed.
        </label>
        <FormMessage message={error} />
        <div className="flex justify-end gap-2">
          <button type="button" onClick={dismiss} disabled={busy} className={buttonClass({ variant: "ghost" })}>Keep my account</button>
          <button type="submit" disabled={!password || !agreed || busy} className={buttonClass({ variant: "danger" })}>{busy && <Spinner />}Close account</button>
        </div>
      </form>
    </Dialog>
  </>;
}
