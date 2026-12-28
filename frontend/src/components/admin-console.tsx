"use client";

import { PhoneLink } from "@/components/ui/phone-link";
import { EmailLink } from "@/components/ui/email-link";
import { ExternalVacancySwitch } from "@/components/external-vacancy-switch";

import {
  Archive, Contact, MessagesSquare, ArrowLeftRight, PanelLeftClose, PanelLeftOpen, BriefcaseBusiness, CheckCircle2, ChevronLeft, ChevronRight, Download, FileStack, KeyRound, LayoutDashboard,
  CalendarDays, History, Mail, PauseCircle, Pencil, PlayCircle, Plus, ShieldCheck, UserRound, RefreshCw, Search, UserCog, UserPlus, UserRoundCheck,
  UserRoundX, UsersRound, X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, useCallback, useEffect, useRef, useState, useSyncExternalStore, type ReactNode, type SubmitEvent } from "react";
import { ApplicationArtifacts } from "@/components/assessment-results";
import { JobTitleField } from "@/components/job-title-field";
import { SignOut } from "@/components/sign-out";
import { Brand, LogoMark } from "@/components/ui/brand";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Alert, Badge, Skeleton, Spinner } from "@/components/ui/feedback";
import { FormMessage, PasswordField, TextField } from "@/components/ui/form";
import { ActionMenu, type MenuAction } from "@/components/ui/menu";
import { RollingGroup, RollingNumber, ease, popHidden, popShown, popSpring, popTransition } from "@/components/ui/motion";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { TonePill, decisionTones, humanise, recommendationText, recommendationTones, scorePillClass, scoreText } from "@/components/ui/tones";
import { Avatar, UserMenu } from "@/components/user-menu";
import { CandidatePhoto } from "@/components/ui/candidate-photo";
import { CandidatesDirectory } from "@/components/candidates-directory";
import { CompetencyDefaults } from "@/components/interview-competencies";
import { adminRequest } from "@/lib/admin-api";
import { API_URL } from "@/lib/api";
import type { Identity } from "@/lib/api";
import { roleLabel } from "@/lib/roles";
import { formatDate, formatDateTime, formatTime } from "@/lib/datetime";
import { RecordId } from "@/components/ui/record-id";
import { GmailMark } from "@/components/ui/google-mark";
import { WhatsAppMark } from "@/components/ui/social-mark";

export type Section = "users" | "vacancies" | "applications" | "candidates" | "interview";
type ScreeningScore = { final_total: string | null; earned_points: string; assessed_weight: string; status: string };
type ScoreScope = { configuration_id: number; vacancy_id: number; title: string; version: number; is_external?: boolean; vacancy_archived?: boolean };
type Row = { intake_closed_at?: string | null; vacancy_archived?: boolean; vacancy_status?: "draft" | "approved" | "archived"; screening_score?: ScreeningScore | null; recommendation?: string; decision?: string; id: number; email?: string; title?: string; roles?: string[]; is_admin?: boolean; is_active?: boolean; user_id?: number; candidate_user_id?: number | null; is_external?: boolean; vacancy_id?: number; vacancy_title?: string; created_at?: string; updated_at?: string; deleted_at?: string | null; name?: string | null; phone?: string | null };
/** Email shown under a person's name, when a name is shown above it and it is a real address. */
const contactEmail = (row: Row) => row.name && row.email?.includes("@") && row.email !== row.name ? row.email : null;
/** Contact line under a person's name: a clickable email, plus the contact number for accounts only. */
function ContactLine({ row, withPhone = false, className }: { row: Row; withPhone?: boolean; className?: string }) {
  const email = contactEmail(row), phone = withPhone ? row.phone : null;
  if (!email && !phone) return null;
  return <p className={className}>{email && <EmailLink email={email} />}{email && phone && " · "}{phone && <PhoneLink phone={phone} />}</p>;
}
type Page = { items: Row[]; total: number; score_scopes?: ScoreScope[]; decision_counts?: Record<string, number> };
/** Scorecard filter row. The styled picker (Chromium customizable select) shows badges; the closed field
 *  and native menus show option text, where visually hidden commas keep "Title, External, Archived".
 *  Same-title rows are told apart by scorecard version (one vacancy) or vacancy ID (separate vacancies). */
function ScopeOption({ scope, all }: { scope: ScoreScope; all: ScoreScope[] }) {
  const twins = all.filter(other => other.title === scope.title && other.configuration_id !== scope.configuration_id);
  const notes = [twins.some(other => other.vacancy_id === scope.vacancy_id) && `scorecard v${scope.version}`,
    twins.some(other => other.vacancy_id !== scope.vacancy_id) && `ID ${scope.vacancy_id}`].filter(Boolean);
  const name = notes.length ? `${scope.title} (${notes.join(", ")})` : scope.title;
  const tags = [scope.is_external && "External", scope.vacancy_archived && "Archived"].filter((tag): tag is string => Boolean(tag));
  return <option value={scope.configuration_id}>
    <span className="min-w-0 truncate">{name}</span>
    {tags.length > 0 && <span className="ml-auto flex shrink-0 gap-1.5">{tags.map(tag => <Fragment key={tag}><span className="sr-only">, </span><Badge tone="neutral" className="text-[0.76rem]">{tag}</Badge></Fragment>)}</span>}
  </option>;
}
const applicationActionClass = "inline-flex h-8 items-center justify-center gap-1.5 whitespace-nowrap rounded-full border px-3 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-50 [&_svg]:size-3.5";

/** 92, 68.5, 66.25: up to two decimals, no trailing zeros. */

function ApplicationScore({ row }: { row: Row }) {
  const score = row.screening_score;
  if (!score) return <span className="whitespace-nowrap text-xs font-medium text-slate-500">Awaiting assessment</span>;
  const value = Number(score.final_total ?? score.earned_points);
  const complete = score.final_total != null;
  const detail = complete ? `${scoreText(value)} out of 100` : `${scoreText(value)} points so far, partial: ${score.assessed_weight}% assessed`;
  return <span title={complete ? "Complete" : `Partial · ${score.assessed_weight}% assessed`} aria-label={detail}
    className={scorePillClass(value, complete)}>
    {scoreText(value)}{!complete && <span aria-hidden className="size-1.5 rounded-full bg-amber-400" />}</span>;
}

/** Applications table: who applied and to which vacancy, with archive and external tags. */
function ApplicantSummary({ row }: { row: Row }) {
  const href = recordHref(row, "applications");
  const name = row.name || row.email || `Application ${row.id}`;
  return <div className="flex min-w-0 items-center gap-3.5">
    {row.email && <CandidatePhoto applicationId={row.id} email={row.name || row.email} scope="admin" size="lg" />}
    <div className="min-w-0 flex-1">
      {href ? <Link href={href} aria-label={`View screening results for ${name}`} className="block truncate rounded font-semibold text-slate-900 underline-offset-4 hover:text-brand-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500">{name}</Link>
        : <p className="truncate font-semibold text-slate-900">{name}</p>}
      <ContactLine row={row} className="mt-0.5 truncate text-[13px] text-slate-600 dark:text-white/70" />
      <p className="mt-0.5 flex flex-wrap items-center gap-x-1.5 gap-y-1 text-[13px] text-slate-500">
        <span className="tabular-nums">Application {row.id}</span>
        {row.vacancy_title && <><span aria-hidden className="text-slate-300 dark:text-white/20">/</span><span className="break-words">{row.vacancy_title}</span></>}
        {row.is_external && <Badge tone="neutral" className="text-[0.74rem]">External</Badge>}
        {(row.deleted_at || row.vacancy_archived) && <Badge tone="neutral" className="text-[0.74rem]" dot>{row.deleted_at ? `Archived ${formatDate(row.deleted_at)}` : "Archived vacancy"}</Badge>}
      </p>
    </div>
  </div>;
}

/** Export and archive as icon buttons, shown on row hover or keyboard focus (always on touch screens). */
function ApplicationRowActions({ row, disabled, onArchive }: { row: Row; disabled: boolean; onArchive: () => void }) {
  const reveal = "opacity-0 transition group-hover/row:opacity-100 group-focus-within/row:opacity-100 focus-visible:opacity-100 [@media(hover:none)]:opacity-100";
  const icon = "grid size-9 place-items-center rounded-full text-slate-400 focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-40 [&_svg]:size-4";
  return <div className="flex items-center justify-end gap-0.5">
    {!row.deleted_at && <>
      <a href={`${API_URL}/admin/applications/${row.id}/export?format=xlsx`} download title="Export as Excel" aria-label={`Export application ${row.id} as Excel workbook`}
        className={cn(icon, reveal, "hover:bg-emerald-50 hover:text-emerald-700 focus-visible:outline-emerald-500 dark:hover:bg-emerald-500/15 dark:hover:text-emerald-300")}><Download aria-hidden /></a>
      <button type="button" disabled={disabled} onClick={onArchive} title="Archive" aria-label={`Archive application ${row.id}`}
        className={cn(icon, reveal, "enabled:hover:bg-red-50 enabled:hover:text-red-600 focus-visible:outline-red-500 dark:enabled:hover:bg-red-500/15 dark:enabled:hover:text-red-300")}><Archive aria-hidden /></button>
    </>}
    {recordHref(row, "applications") ? <ChevronRight aria-hidden className="ml-1 size-4 text-slate-300 transition group-hover/row:translate-x-0.5 group-hover/row:text-slate-500 dark:text-white/25" /> : <span aria-hidden className="ml-1 size-4" />}
  </div>;
}

const decisionTabs = [["all", "All"], ["not_reviewed", "Not reviewed"], ["shortlist", "Shortlisted"], ["hold", "On hold"], ["reject", "Rejected"]] as const;
// "All" also catches an account whose roles were all revoked.
const accountTabs = [["all", "All"], ["staff", "Staff"], ["candidate", "Candidates"]] as const;
type AccountKind = typeof accountTabs[number][0];

function AccountTabs({ value, counts, disabled, onChange }: { value: AccountKind; counts: Partial<Record<AccountKind, number>>; disabled: boolean; onChange: (next: AccountKind) => void }) {
  return <div role="group" aria-label="Show accounts" className="inline-flex shrink-0 items-center gap-0.5 self-start rounded-full bg-slate-100 p-1 ring-1 ring-slate-200/70 sm:self-auto dark:bg-[#1b1626] dark:ring-[#2e2640]">
    {accountTabs.map(([kind, label]) => {
      const active = value === kind;
      return <button key={kind} type="button" aria-pressed={active} disabled={disabled} onClick={() => onChange(kind)} className={cn("relative inline-flex h-8 items-center gap-1.5 rounded-full px-3.5 text-sm transition-colors disabled:opacity-60 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600", active ? "font-semibold text-brand-700 dark:text-[#f1ebff]" : "font-medium text-slate-500 hover:text-slate-800 dark:text-[#a99fc0] dark:hover:text-white")}>
        {active && <motion.span layoutId="account-tab" aria-hidden transition={{ type: "spring", stiffness: 520, damping: 38 }} className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-brand-200/80 dark:bg-[#3a2d5c] dark:ring-[#5b4890]" />}
        <span className="relative">{label}</span>
        <span className={cn("relative min-w-5 rounded-full px-1.5 text-center text-xs tabular-nums", active ? "bg-brand-100 text-brand-700 dark:bg-[#5b4890] dark:text-white" : "bg-slate-200/80 text-slate-500 dark:bg-[#2a2338] dark:text-[#a99fc0]")}>{counts[kind] ?? "–"}</span>
      </button>;
    })}
  </div>;
}

/** AI category and latest human decision as colour-coded pills. */
function ApplicationTones({ row, className }: { row: Row; className?: string }) {
  const ai = row.recommendation ?? "", decided = row.decision ?? "not_reviewed";
  return <div className={cn("flex flex-wrap items-center gap-1.5", className)}>
    <TonePill tone={recommendationTones[ai]} fallback={ai ? humanise(ai) : "No AI recommendation"} title="AI recommendation" />
    <TonePill tone={decisionTones[decided]} fallback={humanise(decided)} title="Latest human decision" dot />
  </div>;
}
type Mode = "user" | "password" | "roles" | "vacancy" | "edit-vacancy";
type FormState = { mode: Mode; row?: Row };
const sections: Section[] = ["users", "vacancies", "applications", "candidates", "interview"];
const labels: Record<Section, string> = { users: "Team & accounts", vacancies: "Vacancies", applications: "Applications", candidates: "Candidates", interview: "Behavioural competencies" };
const descriptions: Record<Section, string> = {
  users: "Create accounts and control roles and account status. HR can open everything; a hiring manager only the vacancies they create.",
  vacancies: "Every vacancy in the organisation. Use the vacancy studio for full job descriptions, scorecards and approval.",
  applications: "Review candidate-submitted applications and retain or archive their records.",
  candidates: "Everyone from external vacancies, with the jobs, education and skills read from their resumes. Uploads with the same email are one person.",
  interview: "The behavioural competencies every new vacancy starts from. Vacancies that already saved their competencies keep their own list.",
};
const NAV_KEY = "wehire-admin-nav";
const navListeners = new Set<() => void>();
/** Rail expanded or collapsed, remembered per browser; the server renders it collapsed. */
function useNavExpanded(): [boolean, (next: boolean) => void] {
  const expanded = useSyncExternalStore(change => { navListeners.add(change); return () => { navListeners.delete(change); }; },
    () => localStorage.getItem(NAV_KEY) === "expanded", () => false);
  return [expanded, next => { localStorage.setItem(NAV_KEY, next ? "expanded" : "collapsed"); navListeners.forEach(change => change()); }];
}
const railLabels: Record<Section, string> = { users: "Team", vacancies: "Vacancies", applications: "Apps", candidates: "People", interview: "Interview" };
/** Tooltip beside an admin rail item; shown on hover or keyboard focus of the parent `group`. */
function RailTip({ children }: { children: ReactNode }) {
  return <span aria-hidden className="pointer-events-none absolute left-full top-3 z-50 ml-3 whitespace-nowrap rounded-lg bg-[#1c171d] px-2.5 py-1.5 text-xs font-medium text-white opacity-0 shadow-lg transition group-hover:opacity-100 group-focus-visible:opacity-100 dark:bg-white dark:text-[#1c171d]">{children}</span>;
}
const icons: Record<Section, ReactNode> = { users: <UsersRound />, vacancies: <BriefcaseBusiness />, applications: <FileStack />, candidates: <Contact />, interview: <MessagesSquare /> };
const tones: Record<Section, string> = { users: "from-violet-400 to-purple-700", vacancies: "from-amber-400 to-orange-600", applications: "from-emerald-400 to-teal-600", candidates: "from-sky-400 to-indigo-600", interview: "from-fuchsia-400 to-purple-700" };
const selectClass = cn(inputClass, "h-11");
const fieldLabel = "mb-1.5 block text-sm font-medium text-slate-700";

function splitDate(value?: string | null) {
  return { date: formatDate(value), time: formatTime(value) };
}


function ManagementForm({ open, state, onClose, onSave, studio }: { open: boolean; state: FormState; onClose: () => void; onSave: () => void; studio: boolean }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [role, setRole] = useState("hr");
  const [vacancyTitle, setVacancyTitle] = useState(state.row?.title ?? "");
  const titles: Record<Mode, string> = { user: "Create account", password: "Set password", roles: "Manage roles", vacancy: "Create vacancy", "edit-vacancy": "Edit vacancy" };
  const dialogIcons: Record<Mode, ReactNode> = { user: <UserPlus />, password: <KeyRound />, roles: <UserCog />, vacancy: <BriefcaseBusiness />, "edit-vacancy": <Pencil /> };
  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const value = (name: string) => String(values.get(name) ?? "");
    setError("");
    if (["user", "password"].includes(state.mode) && value("password") !== value("confirm")) { setError("The passwords do not match."); return; }
    setPending(true);
    let leaving = false;
    try {
      switch (state.mode) {
        case "user": await adminRequest("/admin/users", "POST", { email: value("email"), password: value("password"), role: value("role") }); break;
        case "password": await adminRequest(`/admin/users/${state.row!.id}/password`, "PUT", { password: value("password") }); break;
        case "roles":
          if (value("operation") === "grant") await adminRequest(`/admin/users/${state.row!.id}/roles`, "POST", { role: value("role") });
          else await adminRequest(`/admin/users/${state.row!.id}/roles/${value("role")}`, "DELETE");
          break;
        case "vacancy": {
          const created = await adminRequest<{ id: number }>("/admin/vacancies", "POST", { title: value("title"), is_external: values.get("is_external") === "on" });
          // A new vacancy is only a title; continue straight into the studio to set up its brief, scorecard and approval.
          if (studio) { leaving = true; router.push(`/staff/vacancies?id=${created.id}`); return; }
          break;
        }
        case "edit-vacancy": await adminRequest(`/admin/vacancies/${state.row!.id}`, "PATCH", { title: value("title") }); break;
      }
      onSave();
      onClose();
    } catch (error) { setError(error instanceof Error ? error.message : "Unable to save changes."); }
    finally { if (!leaving) setPending(false); }
  }

  return <>
    <Dialog open={open} onClose={onClose} dismissible={!pending} title={titles[state.mode]} description={state.row?.email} icon={dialogIcons[state.mode]}>
      <form method="post" onSubmit={submit} className="space-y-4" aria-busy={pending}>
        {state.mode === "user" && <>
          <TextField name="email" type="email" label="Email" icon={<Mail />} required maxLength={254} autoComplete="off" />
          <label className="block"><span className={fieldLabel}>Role</span><select name="role" value={role} onChange={event => setRole(event.target.value)} className={selectClass}><option value="hr">HR</option><option value="hiring_manager">Hiring manager</option><option value="candidate">Candidate</option></select></label>
          {role !== "candidate" && <p className="-mt-1 text-xs leading-5 text-slate-500">{role === "hr" ? "HR can open every vacancy and application, and manage this Administration area." : "A hiring manager can open only the vacancies they create, and their applications."}</p>}
        </>}
        {["user", "password"].includes(state.mode) && <>
          <PasswordField name="password" label="Password" icon={<KeyRound />} required minLength={6} maxLength={128} autoComplete="new-password" showRequirement />
          <p className="-mt-2 text-xs text-slate-500">Existing sessions are revoked when a password is changed.</p>
          <PasswordField name="confirm" label="Confirm password" icon={<KeyRound />} required minLength={6} maxLength={128} autoComplete="new-password" />
        </>}
        {state.mode === "roles" && <>
          <div className="rounded-2xl border border-slate-200/70 bg-slate-50 p-4 text-sm text-slate-600">
            <p className="font-medium text-slate-800">Current roles</p>
            <div className="mt-2 flex flex-wrap gap-1.5">{state.row?.roles?.length ? state.row.roles.map(r => <Badge key={r} tone="brand">{roleLabel(r)}</Badge>) : <span>None</span>}</div>
            <p className="mt-3 text-xs leading-5 text-slate-500">Candidate and staff roles use separate accounts.</p>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block"><span className={fieldLabel}>Action</span><select name="operation" className={selectClass}><option value="grant">Grant role</option><option value="revoke">Revoke role</option></select></label>
            <label className="block"><span className={fieldLabel}>Role</span><select name="role" className={selectClass}><option value="hr">HR</option><option value="hiring_manager">Hiring manager</option><option value="candidate">Candidate</option></select></label>
          </div>
        </>}
        {state.mode === "vacancy" && <ExternalVacancySwitch disabled={pending} />}
        {state.mode === "vacancy" && <JobTitleField label="Vacancy title" value={vacancyTitle} onChange={setVacancyTitle} source="/admin/vacancies" disabled={pending}
          hint={studio ? "Next, you will set up the job description, scorecard and approval in the vacancy studio." : "HR and the vacancy's creator set up the job description, scorecard and approval in the vacancy studio."} />}
        {state.mode === "edit-vacancy" && <TextField name="title" label="Vacancy title" icon={<BriefcaseBusiness />} required maxLength={200} defaultValue={state.row?.title ?? ""} hint="Changes the vacancy title only." />}
        <FormMessage message={error} />
        <div className="flex flex-col-reverse gap-3 border-t border-slate-200/70 pt-5 sm:flex-row sm:justify-end">
          <button disabled={pending} type="button" onClick={onClose} className={buttonClass({ variant: "secondary" })}>Cancel</button>
          <button disabled={pending} aria-busy={pending} className={buttonClass()}>{pending ? <><Spinner />{state.mode === "vacancy" && studio ? "Opening studio…" : "Saving…"}</> : <><CheckCircle2 aria-hidden />{state.mode === "vacancy" ? studio ? "Create and set up" : "Create vacancy" : "Save changes"}</>}</button>
        </div>
      </form>
    </Dialog>
  </>;
}

/** Personal details of one account, opened from a Team & accounts row. */
function PersonDetails({ row, onClose }: { row: Row | null; onClose: () => void }) {
  const [shown, setShown] = useState(row);
  if (row && row !== shown) setShown(row);
  const person = row ?? shown;
  const missing = <span className="text-slate-400 dark:text-white/40">Not provided</span>;
  const fields: [ReactNode, string, ReactNode][] = person ? [
    [<UserRound key="i" />, "Name", person.name || missing],
    [<GmailMark key="i" bare />, "Email", person.email ? <EmailLink email={person.email} className="break-all" /> : missing],
    [<WhatsAppMark key="i" />, "Contact number", person.phone ? <PhoneLink phone={person.phone} /> : missing],
    [<ShieldCheck key="i" />, "Roles", person.roles?.length ? <span className="flex flex-wrap gap-1">{person.roles.map(role => <Badge key={role} tone="neutral">{roleLabel(role)}</Badge>)}</span> : missing],
    [<CalendarDays key="i" />, "Joined", person.created_at ? formatDateTime(person.created_at) : missing],
  ] : [];
  if (person?.updated_at && person.updated_at !== person.created_at) fields.push([<History key="i" />, "Last updated", formatDateTime(person.updated_at)]);
  if (person?.deleted_at) fields.push([<Archive key="i" />, "Archived", formatDateTime(person.deleted_at)]);
  return <Dialog open={!!row} onClose={onClose} title="Personal details" description={person ? `Account ${person.id}` : undefined} icon={<UserRound />}>
    {person && <div className="space-y-5">
      <div className="flex items-center gap-4">
        <Avatar email={person.name || person.email || "?"} size="lg" className="ring-0" />
        <div className="min-w-0">
          <p className="break-words text-lg font-semibold text-slate-900">{person.name || person.email}</p>
          <div className="mt-1.5"><StatusBadge row={person} /></div>
        </div>
      </div>
      <dl className="divide-y divide-slate-200/70 overflow-hidden rounded-2xl ring-1 ring-slate-200/80 dark:divide-white/10 dark:ring-white/10">
        {fields.map(([icon, label, value]) => <div key={label} className="grid grid-cols-[1.25rem_7.5rem_1fr] items-start gap-x-3 px-4 py-3 text-sm max-sm:grid-cols-[1.25rem_1fr]">
          <span aria-hidden className="mt-0.5 text-slate-400 dark:text-white/40 [&_svg]:size-4">{icon}</span>
          <dt className="text-slate-500 dark:text-white/55">{label}</dt>
          <dd className="min-w-0 font-medium text-slate-900 max-sm:col-start-2">{value}</dd>
        </div>)}
      </dl>
    </div>}
  </Dialog>;
}

function StatusBadge({ row }: { row: Row }) {
  // Vacancies: staff archive (read-only) and never-approved drafts are not "Active".
  // Applications of an archived vacancy count as archived too (hidden unless "Include archived").
  return row.deleted_at || row.vacancy_status === "archived" || row.vacancy_archived ? <Badge tone="neutral" dot>Archived</Badge>
    : row.vacancy_status === "draft" ? <Badge tone="warning" dot>Draft</Badge> : row.is_active === false ? <Badge tone="warning" dot>Disabled</Badge> : <span className="inline-flex flex-wrap items-center gap-1.5"><Badge tone="success" dot>Active</Badge>
        {row.vacancy_status === "approved" && row.intake_closed_at && <Badge tone="warning" dot>Intake closed</Badge>}</span>;
}

function recordHref(row: Row, section: Section) {
  if (row.deleted_at) return undefined;
  if (section === "vacancies") return `/admin/vacancies/${row.id}`;
  if (section === "applications" && row.vacancy_id != null) {
    return `/staff/resumes?vacancy_id=${row.vacancy_id}&application_id=${row.id}`;
  }
  return undefined;
}

function RecordSummary({ row, section, onOpen }: { row: Row; section: Section; onOpen?: () => void }) {
  return <div className="flex min-w-0 flex-1 items-start gap-3">
    {section === "users" && row.email ? <Avatar email={row.name || row.email} size="sm" className="mt-0.5 ring-0" /> : section === "applications" && row.email ? <CandidatePhoto applicationId={row.id} email={row.name || row.email} scope="admin" size="lg" className="self-center" /> : <span aria-hidden className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-500 [&_svg]:size-4">{section === "vacancies" ? <BriefcaseBusiness /> : <FileStack />}</span>}
    <div className="min-w-0">
      {section === "vacancies" && !row.deleted_at ? <>
        <Link href={`/admin/vacancies/${row.id}`} className="rounded font-medium text-slate-900 underline-offset-4 [overflow-wrap:anywhere] hover:text-brand-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500">{row.title}</Link>
        <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-500">Preview, mandatory &amp; interview questions<ChevronRight aria-hidden className="size-3.5 transition-transform group-hover/row:translate-x-0.5" /></p>

      </> : section === "applications" && recordHref(row, section) ? <Link href={recordHref(row, section)!} aria-label={`View screening results for ${row.name || row.email || `application ${row.id}`}`} className="rounded font-medium text-slate-900 underline-offset-4 [overflow-wrap:anywhere] hover:text-brand-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500">{row.name || row.email || `Application ${row.id}`}</Link> : section === "users" && onOpen ? <button type="button" onClick={onOpen} aria-label={`View personal details for ${row.name || row.email}`} className="rounded text-left font-medium text-slate-900 underline-offset-4 [overflow-wrap:anywhere] hover:text-brand-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500">{row.name || row.email}</button>
        : <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{row.name || row.email || row.title}</p>}
      {section !== "vacancies" && <ContactLine row={row} withPhone={section === "users"} className="mt-0.5 text-xs text-slate-600 [overflow-wrap:anywhere] dark:text-white/70" />}
      {row.vacancy_title && <p className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-700"><BriefcaseBusiness aria-hidden className="size-3.5 shrink-0" /><span className="break-words">{row.vacancy_title}</span>{row.vacancy_id != null && <RecordId value={row.vacancy_id} className="text-[0.74rem]" />}</p>}
      {(row.is_external || row.vacancy_archived) && <div className="mt-1.5 flex flex-wrap gap-1">
        {row.is_external && <Badge tone="neutral" className="text-[0.76rem]">External screening</Badge>}
        {row.vacancy_archived && <Badge tone="neutral" className="text-[0.76rem]">Archived vacancy</Badge>}
      </div>}
      {row.roles && <div className="mt-1.5 flex flex-wrap gap-1">{row.roles.map(role => <Badge key={role} tone="neutral" className="text-[0.76rem]">{roleLabel(role)}</Badge>)}</div>}
    </div>
  </div>;
}

export function AdminConsole({ user, initialSection }: { user: Identity; initialSection?: Section }) {
  const loadVersion = useRef(0);
  const router = useRouter();
  const [section, setSection] = useState<Section>(initialSection ?? "users");
  // Row navigation complements the keyboard-accessible name link; nested controls stay independent.
  const [person, setPerson] = useState<Row | null>(null);
  const opensRecord = (row: Row) => section === "users" || !!recordHref(row, section);
  const openRecord = (row: Row) => {
    const href = recordHref(row, section);
    return opensRecord(row) ? (event: { target: EventTarget; defaultPrevented: boolean }) => {
      if (event.defaultPrevented || (event.target as HTMLElement).closest("a,button,input,select,textarea,dialog,[role=menu],[role=menuitem],[role=dialog]")) return;
      if (window.getSelection()?.toString()) return;
      if (href) router.push(href); else setPerson(row);
    } : undefined;
  };
  const [navExpanded, setNavExpanded] = useNavExpanded();
  const [rows, setRows] = useState<Row[]>([]);
  const [summary, setSummary] = useState<Partial<Record<Section, number>>>({});
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [query, setQuery] = useState("");
  const [recommendation,setRecommendation]=useState("all"),[decision,setDecision]=useState("all"),[decisionCounts,setDecisionCounts]=useState<Record<string,number>>({});
  const [scoreScopes, setScoreScopes] = useState<ScoreScope[]>([]);
  const [scoreScope, setScoreScope] = useState("");
  const [sortOrder, setSortOrder] = useState("default");
  const appliedOrder = sortOrder === "applied-asc" ? "asc" : sortOrder === "applied-desc" ? "desc" : undefined;
  const scoreOrder = appliedOrder ? "default" : sortOrder;
  const [archived, setArchived] = useState(false);
  const [kind, setKind] = useState<AccountKind>("staff");
  const [kindCounts, setKindCounts] = useState<Partial<Record<AccountKind, number>>>({});
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [dialog, setDialog] = useState<{ id: number; open: boolean; state?: FormState }>({ id: 0, open: false });
  const [confirm, confirmDialog] = useConfirm();
  // cacheComponents keeps a visited console mounted, so follow ?section= whenever the URL changes
  // (e.g. "Back to vacancies" from a vacancy overview). Tab clicks update the URL to match.
  const search = useSearchParams();
  const urlSection = sections.find(value => value === search.get("section")) ?? "users";
  const [seenSection, setSeenSection] = useState(urlSection);
  if (urlSection !== seenSection) {
    setSeenSection(urlSection);
    if (urlSection !== section) { setRows([]); setLoading(true); setSection(urlSection); setPage(0); setQuery(""); setNotice(""); }
  }
  const setForm = (state: FormState) => setDialog(current => ({ id: current.id + 1, open: true, state }));

  const load = useCallback(async () => {
    const version = ++loadVersion.current;
    setLoading(true);
    setError("");
    try {
      const params = new URLSearchParams({ limit: "25", offset: String(page * 25), include_archived: String(archived), ...(["users", "vacancies"].includes(section) ? { q: query } : {}), ...(section === "users" ? { kind } : {}), ...(section==="applications"?{recommendation,decision,score_order:scoreOrder,...(appliedOrder?{applied_order:appliedOrder}:{}),...(scoreScope?{configuration_id:scoreScope}:{})}:{}) });
      // Candidate profiles load their own list (CandidatesDirectory); only the counts are needed here.
      // Tab counts for the other account kinds, under the same search and archive filter.
      const others = section === "users" ? accountTabs.map(([value]) => value).filter(value => value !== kind) : [];
      const tally = (value: AccountKind) => adminRequest<Page>(`/admin/users?${new URLSearchParams({ limit: "1", offset: "0", include_archived: String(archived), q: query, kind: value })}`).then(result => [value, result.total] as const);
      const [data, counts, tallies] = await Promise.all([section === "candidates" || section === "interview" ? Promise.resolve<Page>({ items: [], total: 0 }) : adminRequest<Page>(`/admin/${section}?${params}`), adminRequest<Partial<Record<Section, number>>>("/admin/summary"), Promise.all(others.map(tally))]);
      if (version !== loadVersion.current) return;
      setRows(data.items); setTotal(data.total); setSummary(counts);
      if (section === "users") setKindCounts(Object.fromEntries([...tallies, [kind, data.total]]));
      if (section === "applications") { setScoreScopes(data.score_scopes ?? []); setDecisionCounts(data.decision_counts ?? {}); }
      if (page > 0 && page * 25 >= data.total) setPage(Math.max(0, Math.ceil(data.total / 25) - 1));
    } catch (error) { if (version === loadVersion.current) setError(error instanceof Error ? error.message : "Unable to load records."); }
    finally { if (version === loadVersion.current) setLoading(false); }
  }, [section, page, query, archived, kind,recommendation,decision,scoreScope,scoreOrder,appliedOrder]);
  useEffect(() => { const timer = setTimeout(() => { void load(); }, 180); return () => clearTimeout(timer); }, [load]);

  // Success toast dismisses itself.
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4000);
    return () => clearTimeout(timer);
  }, [notice]);

  function selectSection(next: Section) {
    if (next === section) { void load(); return; }
    loadVersion.current++;
    setRows([]); setLoading(true); setSection(next); setPage(0); setQuery(""); setNotice("");
    // Keep the section in the URL so returning from a vacancy overview lands back here.
    window.history.replaceState(null, "", next === "users" ? "/admin" : `/admin?section=${next}`);
  }

  async function change(message: string, path: string, method: string, body?: unknown, options: { title: string; confirmLabel: string; tone?: "danger"; icon: ReactNode } = { title: "Confirm change", confirmLabel: "Confirm", icon: <CheckCircle2 /> }) {
    if (!(await confirm({ ...options, message }))) return;
    setBusy(true); setError(""); setNotice("");
    try { await adminRequest(path, method, body); setNotice("Changes saved."); await load(); }
    catch (error) { setError(error instanceof Error ? error.message : "Unable to save changes."); }
    finally { setBusy(false); }
  }
  const createMode: Partial<Record<Section, Mode>> = { users: "user", vacancies: "vacancy" };
  const createLabel: Partial<Record<Section, string>> = { users: "Create account", vacancies: "Create vacancy" };

  const archiveMessage = (row: Row) => section === "users" ? `Archive ${row.email}? Its sessions and related access will be revoked; stored rows are retained.` : section === "vacancies" ? `Archive ${row.title}? Its applications will also be archived.` : "Archive this application? Its stored record will be retained.";
  const archive = (row: Row) => void change(archiveMessage(row), `/admin/${section}/${row.id}`, "DELETE", undefined, { title: "Archive record?", confirmLabel: "Archive", tone: "danger", icon: <Archive /> });

  function intakeAction(row: Row): MenuAction {
    const closed = !row.intake_closed_at;
    const label = closed ? "Close intake" : "Reopen intake";
    const icon = closed ? <PauseCircle /> : <PlayCircle />;
    const message = closed
      ? row.is_external
        ? "New resume uploads will stop. Staff can still screen and review resumes already uploaded."
        : "New applications will stop. Candidates who already applied can finish their outstanding steps, and staff can still screen and review them."
      : row.is_external
        ? "Staff can upload resumes again when the approved scorecard is ready."
        : "Candidates can apply again once the vacancy is ready to accept applications.";
    return { label, icon, onSelect: () => void change(message, `/admin/vacancies/${row.id}/intake`, "PUT", { closed }, {
      title: `${label} for ${row.title}?`, confirmLabel: label, icon,
    }) };
  }

  function rowActions(row: Row): MenuAction[] {
    if (section === "users") return [
      { label: "Roles", icon: <UserCog />, onSelect: () => setForm({ mode: "roles", row }) },
      { label: "Password", icon: <KeyRound />, onSelect: () => setForm({ mode: "password", row }) },
      { label: row.is_active ? "Disable" : "Enable", icon: row.is_active ? <UserRoundX /> : <UserRoundCheck />, onSelect: () => void change(`${row.is_active ? "Disable" : "Enable"} ${row.email}? Disabling revokes existing sessions.`, `/admin/users/${row.id}/status`, "PATCH", { enabled: !row.is_active }, { title: row.is_active ? "Disable account?" : "Enable account?", confirmLabel: row.is_active ? "Disable" : "Enable", tone: row.is_active ? "danger" : undefined, icon: row.is_active ? <UserRoundX /> : <UserRoundCheck /> }) },
      { label: "Archive", icon: <Archive />, tone: "danger", separatorBefore: true, onSelect: () => archive(row) },
    ];
    if (section === "vacancies") return [
      { label: "Edit", icon: <Pencil />, onSelect: () => setForm({ mode: "edit-vacancy", row }) },
      ...(row.vacancy_status === "approved" ? [intakeAction(row)] : []),
      { label: "Archive", icon: <Archive />, tone: "danger", separatorBefore: true, onSelect: () => archive(row) },
    ];
    return [];
  }

  function renderActions(row: Row) {
    if (row.deleted_at) return <span className="text-xs text-slate-400">—</span>;
    const disabled = busy || loading;
    if (section === "applications") return <div className="flex flex-wrap justify-end gap-2">
      <a href={`${API_URL}/admin/applications/${row.id}/export?format=xlsx`} download aria-label={`Export application ${row.id} as Excel workbook`}
        className={cn(applicationActionClass, "border-emerald-200 bg-emerald-50 text-emerald-800 hover:bg-emerald-100 focus-visible:outline-emerald-500 dark:border-emerald-400/35 dark:bg-emerald-500/15 dark:text-emerald-300 dark:hover:bg-emerald-500/25")}><Download aria-hidden />Export</a>
      <button type="button" disabled={disabled} onClick={() => archive(row)}
        className={cn(applicationActionClass, "border-red-200 bg-red-50 text-red-800 enabled:hover:bg-red-100 focus-visible:outline-red-500 dark:border-red-400/35 dark:bg-red-500/15 dark:text-red-300 dark:enabled:hover:bg-red-500/25")}><Archive aria-hidden />Archive</button>
    </div>;
    return <ActionMenu label={`Actions for ${row.email ?? row.title}`} actions={rowActions(row)} disabled={disabled} />;
  }

  const searchable = ["users", "vacancies"].includes(section);
  const pageCount = Math.max(1, Math.ceil(total / 25));
  const filtered = Boolean(query) || archived;

  const navButton = (item: Section, variant: "side" | "tab") => <button
    disabled={busy}
    key={item}
    onClick={() => selectSection(item)}
    aria-current={section === item ? "page" : undefined}
    className={cn("relative flex items-center gap-3 text-left text-sm font-medium transition disabled:opacity-60 [&_svg]:size-[18px]",
      variant === "side" ? "w-full rounded-xl px-3 py-2.5" : "shrink-0 rounded-lg px-3 py-2",
      section === item ? "text-slate-900" : "text-slate-500 hover:bg-slate-100 hover:text-slate-900")}
  >
    {section === item && <motion.span layoutId={`admin-nav-${variant}`} transition={{ type: "spring", stiffness: 500, damping: 38 }} className={cn("absolute inset-0 bg-white shadow-sm ring-1 ring-black/5 dark:bg-white/10 dark:ring-white/10", variant === "side" ? "rounded-xl" : "rounded-lg")} />}
    <span className={cn("relative", section === item ? "text-brand-600" : "text-slate-400")}>{icons[item]}</span>
    <span className="relative flex-1">{labels[item]}</span>
    <span className={cn("relative rounded-md px-1.5 py-0.5 text-xs tabular-nums", section === item ? "bg-brand-50 text-brand-700" : "bg-slate-100 text-slate-500")}>{summary[item] === undefined ? "—" : <RollingNumber key={`${section}-badge-${item}`} value={summary[item]} delay={500} />}</span>
  </button>;

  const railButton = (item: Section) => {
    const active = section === item, count = summary[item];
    const badge = count === undefined ? null : count > 999 ? "999+" : count;
    const label = `${labels[item]}${count === undefined ? "" : `, ${count} records`}`;
    if (navExpanded) return <button key={item} type="button" disabled={busy} onClick={() => selectSection(item)} aria-current={active ? "page" : undefined} aria-label={label}
      className={cn("flex w-full items-center gap-3 rounded-full py-1.5 pl-1.5 pr-4 text-left transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:opacity-60",
        active ? "bg-[#1c171d] text-white shadow-[0_10px_22px_-10px_rgb(28_23_29/0.7)] dark:bg-white dark:text-[#1c171d]" : "text-slate-700 hover:bg-slate-100 dark:hover:bg-white/[0.06]")}>
      <span aria-hidden className={cn("grid size-9 shrink-0 place-items-center rounded-full [&_svg]:size-[18px]", active ? "bg-white/15 dark:bg-[#1c171d]/10" : "bg-slate-100 text-slate-500 dark:bg-white/10")}>{icons[item]}</span>
      <span aria-hidden className="min-w-0 flex-1 truncate text-sm font-medium">{labels[item]}</span>
      {badge !== null && <span aria-hidden className={cn("text-[13px] tabular-nums", active ? "opacity-80" : "text-slate-500")}>{badge}</span>}
    </button>;
    return <button key={item} type="button" disabled={busy} onClick={() => selectSection(item)} aria-current={active ? "page" : undefined} aria-label={label}
      className="group relative flex w-full flex-col items-center gap-1.5 rounded-2xl focus-visible:outline-none disabled:opacity-60">
      <span className={cn("relative grid size-12 place-items-center rounded-2xl transition [&_svg]:size-5 group-focus-visible:ring-2 group-focus-visible:ring-brand-500 group-focus-visible:ring-offset-2",
        active ? "bg-[#1c171d] text-white shadow-[0_10px_22px_-10px_rgb(28_23_29/0.7)] dark:bg-white dark:text-[#1c171d]" : "text-slate-500 group-hover:bg-slate-100 group-hover:text-slate-900 dark:group-hover:bg-white/[0.07] dark:group-hover:text-white")}>
        {icons[item]}
        {badge !== null && <span aria-hidden className={cn("absolute -right-1.5 -top-1.5 min-w-5 rounded-full px-1 text-center text-[10px] font-semibold leading-5 tabular-nums ring-2 ring-white dark:ring-[#1d1a20]",
          active ? "bg-[#7c5cff] text-white" : "bg-slate-200 text-slate-600 dark:bg-white/15 dark:text-white/80")}>{badge}</span>}
      </span>
      <span aria-hidden className={cn("text-[11px] leading-none", active ? "font-semibold text-slate-900" : "text-slate-500")}>{railLabels[item]}</span>
      <RailTip>{labels[item]}</RailTip>
    </button>;
  };

  return <div className={cn("min-h-dvh text-slate-900 lg:grid lg:transition-[grid-template-columns] lg:duration-300 lg:ease-out", navExpanded ? "lg:grid-cols-[17rem_minmax(0,1fr)]" : "lg:grid-cols-[6.5rem_minmax(0,1fr)]")}>
    {/* Desktop: a slim icon rail (names as tooltips) that expands to a labelled sidebar; the choice is remembered. */}
    <aside className="sticky top-0 z-40 hidden h-dvh p-3 pr-0 lg:block"><div className={cn("glass flex h-full flex-col rounded-[1.75rem] py-4", navExpanded ? "px-3" : "items-center px-2")}>
      <Link href="/staff" aria-label="WeHire staff workspace" className={cn("w-fit rounded-[0.9rem] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500", navExpanded && "px-1.5")}>
        {navExpanded ? <Brand caption="Administration" /> : <LogoMark className="size-11 rounded-[0.9rem]" />}
      </Link>
      <span aria-hidden className={cn("my-5 h-px bg-slate-200 dark:bg-white/10", navExpanded ? "mx-2" : "w-8")} />
      {navExpanded && <p className="mb-2 px-3 text-[13px] font-medium text-slate-500">Manage</p>}
      <nav aria-label="Administration sections" className={cn("flex w-full flex-col", navExpanded ? "gap-1" : "items-center gap-3")}>{sections.map(railButton)}</nav>
      {navExpanded ? <div className="mt-auto space-y-1">
        <button type="button" onClick={() => setNavExpanded(false)} aria-expanded="true" className="flex w-full items-center gap-3 rounded-full py-1.5 pl-1.5 pr-4 text-left text-sm font-medium text-slate-700 transition hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:hover:bg-white/[0.06]">
          <span aria-hidden className="grid size-9 place-items-center rounded-full text-slate-500 [&_svg]:size-[18px]"><PanelLeftClose /></span>Collapse menu
        </button>
        <Link href="/staff" className="flex items-center gap-3 rounded-full py-1.5 pl-1.5 pr-4 text-sm font-medium text-slate-700 transition hover:bg-slate-100 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:hover:bg-white/[0.06]">
          <span aria-hidden className="grid size-9 place-items-center rounded-full text-slate-500 [&_svg]:size-[18px]"><ArrowLeftRight /></span>Staff workspace
        </Link>
        <SignOut variant="menu" className="[&>button]:gap-[1.375rem] [&>button]:rounded-full [&>button]:py-2.5 [&>button]:pl-4" />
      </div> : <div className="mt-auto flex flex-col items-center gap-1.5">
        <button type="button" onClick={() => setNavExpanded(true)} aria-expanded="false" aria-label="Expand menu" className="group relative grid size-11 place-items-center rounded-2xl text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:hover:bg-white/[0.07] dark:hover:text-white [&_svg]:size-[18px]">
          <PanelLeftOpen aria-hidden /><RailTip>Expand menu</RailTip>
        </button>
        <Link href="/staff" aria-label="Staff workspace" className="group relative grid size-11 place-items-center rounded-2xl text-slate-500 transition hover:bg-slate-100 hover:text-slate-900 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:hover:bg-white/[0.07] dark:hover:text-white [&_svg]:size-[18px]">
          <ArrowLeftRight aria-hidden /><RailTip>Staff workspace</RailTip>
        </Link>
        <SignOut variant="icon" />
      </div>}
    </div></aside>

    <div className="min-w-0">
      <header className="sticky top-0 z-30 mx-auto w-full max-w-[101rem] px-3 pt-3 sm:px-5 lg:px-10"><div className="glass glass-bar rounded-[1.4rem]">
        <div className="flex h-16 items-center justify-between gap-4 pl-4 pr-2.5 sm:pl-5">
          <Link href="/staff" className="rounded-xl lg:hidden"><Brand caption="Administration" /></Link>
          <nav aria-label="Breadcrumb" className="hidden items-center gap-2 text-sm lg:flex"><span className="text-slate-400">Administration</span><ChevronRight aria-hidden className="size-4 text-slate-300" /><span aria-current="page" className="font-medium text-slate-800">{labels[section]}</span></nav>
          <div className="flex items-center gap-2"><span className="hidden sm:contents"><ThemeToggle /></span><UserMenu user={user} links={[{ href: "/staff", label: "Staff workspace", icon: <LayoutDashboard /> }]} /></div>
        </div>
        <nav aria-label="Administration sections" className="scrollbar-none flex gap-1 overflow-x-auto border-t border-slate-200/70 px-3 py-2 lg:hidden">{sections.map(item => navButton(item, "tab"))}</nav>
      </div></header>

      <main id="main" className="mx-auto w-full max-w-[101rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10 lg:pt-9">
        <div className="flex flex-wrap items-end justify-between gap-5">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={section} initial={popHidden} animate={popShown} exit={{ opacity: 0, y: -12, scale: 0.98, transition: { duration: 0.22, ease } }} transition={popTransition()} className="min-w-0 max-w-2xl">
              <p className="text-xs font-semibold uppercase tracking-[0.2em] text-brand-600">Administrator</p>
              <h1 className="mt-2 text-3xl font-semibold tracking-tight">{labels[section]}</h1>
              <p className="mt-2 text-sm leading-6 text-slate-500">{descriptions[section]}</p>
            </motion.div>
          </AnimatePresence>
          <div className="flex flex-wrap gap-2">{section === "vacancies" && <Link href="/staff/vacancies" className={buttonClass({ variant: "secondary", size: "lg" })}><BriefcaseBusiness aria-hidden />Vacancy studio</Link>}{createMode[section] && <button disabled={busy} onClick={() => setForm({ mode: createMode[section]! })} className={buttonClass({ size: "lg", className: "w-full sm:w-auto" })}><Plus aria-hidden />{createLabel[section]}</button>}</div>
        </div>

        <ul aria-label="Record counts" className="mt-8 grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-5">
          {sections.map((item, index) => <motion.li key={item} initial={popHidden} animate={{ ...popShown, y: section === item ? -6 : 0, scale: section === item ? 1.03 : 1 }} whileHover={{ y: -8 }} transition={popTransition(0.08 * index)}>
            <button disabled={busy} onClick={() => selectSection(item)} aria-pressed={section === item} className={cn(cardClass, "spotlight group relative h-full w-full overflow-hidden p-4 text-left transition-shadow hover:shadow-lift active:scale-[0.99] disabled:opacity-60 sm:p-5", section === item && "border-brand-200 ring-2 ring-brand-100 dark:border-brand-200")}>
              <div className="flex items-start justify-between gap-2"><span title={labels[item]} className="min-w-0 truncate whitespace-nowrap pt-0.5 text-xs font-medium uppercase tracking-wide text-slate-500">{labels[item]}</span><span aria-hidden className={cn("grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br text-white shadow-md transition group-hover:scale-110 group-hover:rotate-3 [&_svg]:size-4", tones[item])}>{icons[item]}</span></div>
              <p className="mt-3 text-3xl font-semibold tabular-nums tracking-tight">{summary[item] === undefined ? <Skeleton className="h-9 w-14" /> : <RollingNumber key={`${section}-card-${item}`} value={summary[item]} delay={300} />}</p>
              <p className="mt-1 text-xs text-slate-500">{item === "interview" ? "Default competencies" : "Current records"}</p>
            </button>
          </motion.li>)}
        </ul>

        <AnimatePresence>{error && <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden">
          <Alert tone="danger" className="mt-6" action={<button onClick={() => void load()} className={buttonClass({ variant: "secondary", size: "sm" })}><RefreshCw aria-hidden />Retry</button>}>{error}</Alert>
        </motion.div>}</AnimatePresence>

        {section === "candidates" ? <CandidatesDirectory scope="admin" /> : section === "interview" ? <CompetencyDefaults /> : <section aria-label={`${labels[section]} records`} className={cn(cardClass, "relative mt-6 overflow-hidden")}>
          <AnimatePresence>{loading && rows.length > 0 && <motion.div aria-hidden initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-x-0 top-0 z-10 h-0.5 overflow-hidden bg-brand-100"><motion.div className="h-full w-1/3 rounded-full bg-gradient-to-r from-transparent via-brand-500 to-transparent" animate={{ x: ["-100%", "300%"] }} transition={{ duration: 1.1, repeat: Infinity, ease: "easeInOut" }} /></motion.div>}</AnimatePresence>

          <div className={cn("flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5", section === "applications" ? "sm:px-6 sm:pt-5 sm:pb-1" : "border-b border-slate-200/70")}>
            {searchable ? <div className="flex w-full flex-col gap-3 sm:flex-row sm:items-center">{section === "users" && <AccountTabs value={kind} counts={kindCounts} disabled={busy} onChange={next => { setKind(next); setPage(0); }} />}<div className="relative w-full sm:max-w-xs">
              <Search aria-hidden className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
              <input type="search" disabled={busy} aria-label="Search records" value={query} onChange={event => { setQuery(event.target.value); setPage(0); }} placeholder={section === "users" ? "Search name, email or phone…" : "Search vacancy title…"} className={cn(inputClass, "h-10 rounded-full pl-10 pr-9 text-sm [&::-webkit-search-cancel-button]:hidden")} />
              {query && <button type="button" onClick={() => { setQuery(""); setPage(0); }} aria-label="Clear search" className="absolute right-2 top-1/2 grid size-6 -translate-y-1/2 place-items-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X aria-hidden className="size-3.5" /></button>}
            </div></div> : section === "applications" ? <div className="flex items-baseline gap-3"><h2 className="text-lg font-semibold tracking-tight text-slate-900">Applications</h2><span className="text-sm tabular-nums text-slate-500">{total} {decision === "all" ? "total" : "shown"}</span></div> : <p className="text-sm font-medium text-slate-700">{labels[section]}</p>}
            <div className="flex items-center justify-between gap-4 sm:justify-end">
              <label className="inline-flex items-center gap-2.5 text-sm text-slate-600">
                <input disabled={busy} type="checkbox" role="switch" aria-checked={archived} checked={archived} onChange={event => { setArchived(event.target.checked); setPage(0); }} className="peer sr-only" />
                <span aria-hidden className="relative h-5 w-9 rounded-full bg-slate-200 transition peer-checked:bg-accent peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-brand-600 peer-disabled:opacity-50 after:absolute after:left-0.5 after:top-0.5 after:size-4 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:after:translate-x-4" />
                Include archived
              </label>
              <button type="button" onClick={() => void load()} disabled={busy || loading} aria-label="Refresh records" className={buttonClass({ variant: "ghost", size: "sm", className: "size-8 px-0" })}><RefreshCw aria-hidden className={cn(loading && "motion-safe:animate-spin")} /></button>
            </div>
          </div>

          {section==="applications"&&<div className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3 border-b border-slate-200/80 px-4 pt-3 sm:px-6">
           {/* Human decision as tabs; counts honour every other filter. */}
           <div role="group" aria-label="Filter by decision" className="scrollbar-none -mb-px flex gap-6 overflow-x-auto">{decisionTabs.map(([value,label])=>{const active=decision===value;return <button key={value} type="button" aria-pressed={active} disabled={busy} onClick={()=>{setDecision(value);setPage(0);}} className={cn("flex shrink-0 items-center gap-2 border-b-2 pb-3 pt-1 text-[0.95rem] transition-colors disabled:opacity-60",active?"border-[#1c171d] font-semibold text-slate-900 dark:border-white":"border-transparent text-slate-500 hover:text-slate-800")}>{label}<span className={cn("rounded-md px-1.5 text-xs tabular-nums",active?"bg-[#1c171d] text-white dark:bg-white dark:text-[#1c171d]":"bg-slate-100 text-slate-500")}>{decisionCounts[value]??"–"}</span></button>;})}</div>
           <div className="flex w-full flex-wrap items-center gap-2 pb-3 sm:w-auto">
           <label className="w-full sm:w-auto"><span className="sr-only">Vacancy / scorecard</span><select aria-label="Filter vacancy scorecard" className={cn(inputClass,"h-10 w-full rounded-full text-sm sm:w-auto min-w-48 max-w-72")} value={scoreScope} onChange={e=>{setScoreScope(e.target.value);if(!appliedOrder)setSortOrder(e.target.value ? "desc" : "default");setPage(0);}}><option value="">All vacancies</option>{scoreScopes.map(scope=><ScopeOption key={scope.configuration_id} scope={scope} all={scoreScopes}/>)}</select></label>
           <label className="w-full sm:w-auto"><span className="sr-only">Sort by</span><select aria-label="Sort applications" className={cn(inputClass,"h-10 w-full rounded-full text-sm sm:w-auto min-w-44")} value={sortOrder} onChange={e=>{setSortOrder(e.target.value);setPage(0);}}><option value="default">Application order</option><option value="applied-desc">Applied date: newest first</option><option value="applied-asc">Applied date: oldest first</option><option value="desc" disabled={!scoreScope}>Score: highest first</option><option value="asc" disabled={!scoreScope}>Score: lowest first</option></select></label>
           <label className="w-full sm:w-auto"><span className="sr-only">AI recommendation</span><select aria-label="Filter AI recommendation" className={cn(inputClass,"h-10 w-full rounded-full text-sm sm:w-auto min-w-48")} value={recommendation} onChange={e=>{setRecommendation(e.target.value);setPage(0);}}>{['all',...Object.keys(recommendationTones)].map(value=><option key={value} value={value}>{recommendationTones[value]?.label??"All recommendations"}</option>)}</select></label>
           </div>
          </div>}
          {loading && !rows.length ? <div role="status" aria-live="polite" className="divide-y divide-slate-200/60">
            <span className="sr-only">Loading records…</span>
            {[0, 1, 2, 3, 4].map(i => <div key={i} aria-hidden className="flex items-center gap-4 px-5 py-4"><Skeleton className="size-8 rounded-full" /><div className="flex-1 space-y-2"><Skeleton className="h-3.5 w-2/5" /><Skeleton className="h-3 w-1/4" /></div><Skeleton className="hidden h-6 w-16 rounded-full sm:block" /><Skeleton className="hidden h-3.5 w-24 md:block" /></div>)}
          </div> : !rows.length ? <motion.div key={`empty-${section}`} initial={{ opacity: 0, y: 24, scale: 0.94 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={popTransition(0.1)} className="px-6 py-16 text-center">
            <span aria-hidden className="mx-auto grid size-14 place-items-center rounded-2xl bg-slate-100 text-slate-400 [&_svg]:size-6">{icons[section]}</span>
            <p className="mt-5 font-medium text-slate-700">{error ? "Records could not be loaded" : "No records found"}</p>
            <p className="mt-2 text-sm text-slate-500">{error ? "Retry the request above. This does not mean there are no records." : section === "applications" ? "Candidate applications will appear here when they apply. You can also adjust your filters." : "Create a record or adjust your filters."}</p>
            <div className="mt-6 flex flex-wrap justify-center gap-3">
              {filtered && <button disabled={busy} onClick={() => { setQuery(""); setArchived(false); setPage(0); }} className={buttonClass({ variant: "secondary" })}><X aria-hidden />Clear filters</button>}
              <div className="flex flex-wrap gap-2">{section === "vacancies" && <Link href="/staff/vacancies" className={buttonClass({ variant: "secondary", size: "lg" })}><BriefcaseBusiness aria-hidden />Vacancy studio</Link>}{createMode[section] && <button disabled={busy} onClick={() => setForm({ mode: createMode[section]! })} className={buttonClass({ variant: "soft" })}><Plus aria-hidden />{createLabel[section]}</button>}</div>
            </div>
          </motion.div> : <motion.div key={`${section}-${page}`} initial={{ opacity: 0, y: 20, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={popTransition()} className={cn("transition-opacity", loading && "opacity-60")}>
            {/* Desktop table */}
            {section === "applications" ? <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[1040px] text-left text-sm">
                <caption className="sr-only">{labels[section]}</caption>
                <thead className="text-[0.86rem] text-slate-500"><tr>
                  <th scope="col" className="w-[28%] min-w-[21rem] pb-2 pl-6 pr-4 pt-4 font-medium">Candidate</th>
                  <th scope="col" aria-sort={appliedOrder==="asc"?"ascending":appliedOrder==="desc"?"descending":"none"} className="px-4 pb-2 pt-4 font-medium">Applied</th>
                  <th scope="col" className="px-4 pb-2 pt-4 font-medium">AI recommendation</th>
                  <th scope="col" aria-sort={scoreOrder==="default"?"none":scoreOrder==="desc"?"descending":"ascending"} className="px-4 pb-2 pt-4 font-medium"><button type="button" disabled={!scoreScope} title={scoreScope?"Toggle score order":"Select a vacancy scorecard to sort"} onClick={()=>{setSortOrder(scoreOrder==="desc"?"asc":"desc");setPage(0);}} className="whitespace-nowrap font-medium disabled:cursor-default">Score {scoreOrder==="desc"?"↓":scoreOrder==="asc"?"↑":""}</button></th>
                  <th scope="col" className="px-4 pb-2 pt-4 font-medium">Assessments</th>
                  <th scope="col" className="px-4 pb-2 pt-4 font-medium">Decision</th>
                  <th scope="col" className="w-32 pl-2 pr-5"><span className="sr-only">Actions</span></th>
                </tr></thead>
                <tbody className="divide-y divide-slate-200/70">
                  {rows.map((row, index) => {
                    const created = splitDate(row.created_at), ai = row.recommendation ?? "", tone = recommendationTones[ai];
                    return <motion.tr key={row.id} initial={{ opacity: 0, y: 22, scale: 0.95 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ ...popSpring, delay: 0.12 + Math.min(index, 12) * 0.06, opacity: { duration: 0.6, ease, delay: 0.12 + Math.min(index, 12) * 0.06 } }} onClick={openRecord(row)} className={cn("group/row align-middle transition-colors hover:bg-brand-50/50 dark:hover:bg-white/[0.03]", row.deleted_at && "bg-slate-50", opensRecord(row)&&"cursor-pointer")}>
                      <td className="py-3.5 pl-6 pr-4"><ApplicantSummary row={row} /></td>
                      <td className="whitespace-nowrap px-4 py-3.5"><p className="text-slate-800">{created.date}</p><p className="mt-0.5 text-[13px] text-slate-500">{created.time}</p></td>
                      <td className="whitespace-nowrap px-4 py-3.5"><span title="AI recommendation" className={cn("inline-flex items-center gap-2", recommendationText[ai] ? cn("font-medium", recommendationText[ai]) : "text-slate-500")}><span aria-hidden className="size-2 rounded-full bg-current" />{tone?.label ?? (ai ? humanise(ai) : "No AI recommendation")}</span></td>
                      <td className="px-4 py-3.5"><ApplicationScore row={row} /></td>
                      <td className="px-4 py-3.5"><ApplicationArtifacts applicationId={row.id} /></td>
                      <td className="px-4 py-3.5"><TonePill tone={decisionTones[row.decision ?? "not_reviewed"]} fallback={humanise(row.decision ?? "not_reviewed")} title="Latest human decision" dot /></td>
                      <td className="py-3.5 pl-2 pr-5"><ApplicationRowActions row={row} disabled={busy || loading} onArchive={() => archive(row)} /></td>
                    </motion.tr>;
                  })}
                </tbody>
              </table>
            </div> : <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[720px] text-left text-sm">
                <caption className="sr-only">{labels[section]}</caption>
                <thead className="bg-slate-50 text-[0.76rem] uppercase tracking-wider text-slate-500"><tr><th scope="col" className="px-5 py-3 font-semibold">ID</th><th scope="col" className="px-5 py-3 font-semibold">{section === "users" ? "Account" : section === "vacancies" ? "Vacancy" : "Person & vacancy"}</th><th scope="col" className="px-5 py-3 font-semibold">Status</th><th scope="col" className="px-5 py-3 font-semibold">Created</th><th scope="col" className="px-5 py-3 text-right font-semibold"><span className="sr-only">Actions</span><span aria-hidden>Actions</span></th></tr></thead>
                <tbody className="divide-y divide-slate-200/60">
                  {rows.map((row, index) => {
                    const created = splitDate(row.created_at);
                    return <motion.tr key={row.id} initial={{ opacity: 0, y: 22, scale: 0.95 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ ...popSpring, delay: 0.12 + Math.min(index, 12) * 0.06, opacity: { duration: 0.6, ease, delay: 0.12 + Math.min(index, 12) * 0.06 } }} onClick={openRecord(row)} className={cn("group/row align-middle transition-colors hover:bg-brand-50/50", row.deleted_at && "bg-slate-50", opensRecord(row)&&"cursor-pointer")}>
                      <td className="px-5 py-4 text-sm font-semibold tabular-nums text-slate-600">{row.id}</td>
                      <td className="px-5 py-4"><RecordSummary row={row} section={section} onOpen={() => setPerson(row)} /></td>
                      <td className="px-5 py-4"><StatusBadge row={row} />{row.deleted_at && <p className="mt-1.5 whitespace-nowrap text-[0.76rem] text-slate-600">{formatDateTime(row.deleted_at)}</p>}</td>
                      <td className="whitespace-nowrap px-5 py-4"><p className="text-sm font-medium text-slate-800">{created.date}</p><p className="mt-0.5 text-xs text-slate-600">{created.time}</p></td>
                      <td className="px-5 py-4"><div className="flex justify-end">{renderActions(row)}</div></td>
                    </motion.tr>;
                  })}
                </tbody>
              </table>
            </div>}
            {/* Mobile cards */}
            <ul className="divide-y divide-slate-200/60 md:hidden">
              {rows.map((row, index) => <motion.li key={row.id} initial={{ opacity: 0, y: 22, scale: 0.95 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ ...popSpring, delay: 0.12 + Math.min(index, 12) * 0.06, opacity: { duration: 0.6, ease, delay: 0.12 + Math.min(index, 12) * 0.06 } }} onClick={openRecord(row)} className={cn("group/row px-4 py-4", opensRecord(row)&&"cursor-pointer")}>
                <div className="flex items-start justify-between gap-3"><RecordSummary row={row} section={section} onOpen={() => setPerson(row)} />{renderActions(row)}</div>
                {section==="applications"&&<div className="mt-3 space-y-2"><ApplicationScore row={row}/><ApplicationTones row={row}/><ApplicationArtifacts applicationId={row.id}/></div>}
                <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 pl-11 text-xs text-slate-600"><StatusBadge row={row} /><RecordId value={row.id} /><span>Created {formatDateTime(row.created_at)}</span>{row.deleted_at && <span>Archived {formatDateTime(row.deleted_at)}</span>}</div>
              </motion.li>)}
            </ul>
          </motion.div>}

          <nav aria-label="Pagination" className="flex flex-col gap-3 border-t border-slate-200/70 px-4 py-3.5 text-xs text-slate-500 sm:flex-row sm:items-center sm:justify-between sm:px-5">
            <p className="tabular-nums"><span className="sr-only" aria-live="polite">{total ? `${page * 25 + 1}–${Math.min((page + 1) * 25, total)} of ${total} · Page ${page + 1} of ${pageCount}` : "0 records"}</span><span aria-hidden key={section}><RollingGroup>{total ? <><RollingNumber value={page * 25 + 1} delay={0} />–<RollingNumber value={Math.min((page + 1) * 25, total)} delay={0} /> of <RollingNumber value={total} delay={0} /></> : "0 records"}<span className="text-slate-400"> · Page <RollingNumber value={page + 1} delay={0} /> of <RollingNumber value={pageCount} delay={0} /></span></RollingGroup></span></p>
            <div className="flex gap-2">
              <button className={buttonClass({ variant: "secondary", size: "sm", className: "flex-1 sm:flex-none" })} disabled={busy || loading || page === 0} onClick={() => setPage(page - 1)}><ChevronLeft aria-hidden />Previous</button>
              <button className={buttonClass({ variant: "secondary", size: "sm", className: "flex-1 sm:flex-none" })} disabled={busy || loading || (page + 1) * 25 >= total} onClick={() => setPage(page + 1)}>Next<ChevronRight aria-hidden /></button>
            </div>
          </nav>
        </section>}
        <p className="mt-4 text-xs text-slate-400">Times shown in Malaysia time (UTC+08:00). Archived records remain stored.</p>
      </main>
    </div>

    {/* Success toast: the live region is always mounted so announcements are reliable. */}
    <div role="status" aria-live="polite" className="pointer-events-none fixed inset-x-4 bottom-4 z-50 flex justify-center sm:inset-x-auto sm:right-6 sm:bottom-6">
      <AnimatePresence>{notice && <motion.div key={notice} initial={{ opacity: 0, y: 16, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 8, scale: 0.98 }} transition={{ type: "spring", stiffness: 420, damping: 30 }} className="pointer-events-auto flex items-center gap-3 rounded-full bg-[#1c171d]/90 py-2.5 pl-4 pr-2 text-sm font-medium text-white shadow-2xl ring-1 ring-white/10 backdrop-blur-xl">
        <CheckCircle2 aria-hidden className="size-[18px] text-emerald-400" />{notice}
        <button type="button" onClick={() => setNotice("")} aria-label="Dismiss notification" className="grid size-7 place-items-center rounded-lg text-white/60 hover:bg-white/10 hover:text-white"><X aria-hidden className="size-4" /></button>
      </motion.div>}</AnimatePresence>
    </div>

    {dialog.state && <ManagementForm key={dialog.id} open={dialog.open} state={dialog.state} onClose={() => setDialog(current => ({ ...current, open: false }))} onSave={() => { setNotice("Changes saved."); void load(); }} studio={user.roles.some(role => role === "hr" || role === "hiring_manager")} />}
    <PersonDetails row={person} onClose={() => setPerson(null)} />
    {confirmDialog}
  </div>;
}
