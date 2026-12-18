"use client";

import { ExternalVacancySwitch } from "@/components/external-vacancy-switch";

import {
  Archive, ArrowLeft, BriefcaseBusiness, CheckCircle2, ChevronLeft, ChevronRight, Download, FileStack, KeyRound, LayoutDashboard,
  Link2, Mail, Pencil, Plus, RefreshCw, Search, ShieldCheck, ShieldOff, UserCog, UserMinus, UserPlus, UserRoundCheck,
  UserRoundX, UsersRound, X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Fragment, useCallback, useEffect, useId, useRef, useState, type ReactNode, type SubmitEvent } from "react";
import { ApplicationArtifacts } from "@/components/assessment-results";
import { JobTitleField } from "@/components/job-title-field";
import { SignOut } from "@/components/sign-out";
import { Brand } from "@/components/ui/brand";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Alert, Badge, Skeleton, Spinner } from "@/components/ui/feedback";
import { FormMessage, PasswordField, TextField } from "@/components/ui/form";
import { ActionMenu, type MenuAction } from "@/components/ui/menu";
import { RollingGroup, RollingNumber, ease, popHidden, popShown, popSpring, popTransition } from "@/components/ui/motion";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { ThemeToggle } from "@/components/ui/theme-toggle";
import { TonePill, decisionTones, humanise, recommendationTones } from "@/components/ui/tones";
import { Avatar, UserMenu } from "@/components/user-menu";
import { adminRequest } from "@/lib/admin-api";
import { API_URL } from "@/lib/api";
import type { Identity } from "@/lib/api";
import { roleLabel } from "@/lib/roles";
import { formatDate, formatDateTime, formatTime } from "@/lib/datetime";
import { RecordId } from "@/components/ui/record-id";

export type Section = "users" | "vacancies" | "assignments" | "applications";
type ScreeningScore = { final_total: string | null; earned_points: string; assessed_weight: string; status: string };
type ScoreScope = { configuration_id: number; vacancy_id: number; title: string; version: number; is_external?: boolean; vacancy_archived?: boolean };
type Row = { vacancy_archived?: boolean; vacancy_status?: "draft" | "approved" | "archived"; screening_score?: ScreeningScore | null; recommendation?: string; decision?: string; id: number; email?: string; title?: string; roles?: string[]; is_admin?: boolean; is_active?: boolean; user_id?: number; candidate_user_id?: number | null; is_external?: boolean; vacancy_id?: number; vacancy_title?: string; created_at?: string; deleted_at?: string | null };
type Page = { items: Row[]; total: number; score_scopes?: ScoreScope[] };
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
    {tags.length > 0 && <span className="ml-auto flex shrink-0 gap-1.5">{tags.map(tag => <Fragment key={tag}><span className="sr-only">, </span><Badge tone="neutral" className="text-[0.7rem]">{tag}</Badge></Fragment>)}</span>}
  </option>;
}
const applicationActionClass = "inline-flex h-8 items-center justify-center gap-1.5 whitespace-nowrap rounded-full border px-3 text-xs font-semibold transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 disabled:opacity-50 [&_svg]:size-3.5";

function ApplicationScore({ row }: { row: Row }) {
  const score = row.screening_score;
  if (!score) return <span className="text-xs font-medium text-slate-600">Awaiting assessment</span>;
  return <div className="whitespace-nowrap tabular-nums"><p className="font-semibold text-slate-900">{score.final_total != null ? `${Number(score.final_total).toFixed(2)} / 100` : `${Number(score.earned_points).toFixed(2)} points`}</p><p className="mt-1 text-xs text-slate-600">{score.final_total != null ? "Complete" : `Partial · ${score.assessed_weight}% assessed`}</p></div>;
}

/** AI category and latest human decision as colour-coded pills. */
function ApplicationTones({ row, className }: { row: Row; className?: string }) {
  const ai = row.recommendation ?? "", decided = row.decision ?? "not_reviewed";
  return <div className={cn("flex flex-wrap items-center gap-1.5", className)}>
    <TonePill tone={recommendationTones[ai]} fallback={ai ? humanise(ai) : "No AI recommendation"} title="AI recommendation" />
    <TonePill tone={decisionTones[decided]} fallback={humanise(decided)} title="Latest human decision" dot />
  </div>;
}
type Mode = "user" | "password" | "roles" | "vacancy" | "edit-vacancy" | "assignment";
type FormState = { mode: Mode; row?: Row };
const sections: Section[] = ["users", "vacancies", "assignments", "applications"];
const labels: Record<Section, string> = { users: "Team & accounts", vacancies: "Vacancies", assignments: "Staff assignments", applications: "Applications" };
const descriptions: Record<Section, string> = {
  users: "Create accounts and control roles, administrator access and account status.",
  vacancies: "Create access records here. Use the vacancy studio for full job descriptions, scorecards and approval by assigned staff.",
  assignments: "Choose which vacancies each staff member can access.",
  applications: "Review candidate-submitted applications and retain or archive their records.",
};
const icons: Record<Section, ReactNode> = { users: <UsersRound />, vacancies: <BriefcaseBusiness />, assignments: <Link2 />, applications: <FileStack /> };
const tones: Record<Section, string> = { users: "from-violet-400 to-purple-700", vacancies: "from-amber-400 to-orange-600", assignments: "from-sky-400 to-indigo-600", applications: "from-emerald-400 to-teal-600" };
const selectClass = cn(inputClass, "h-11");
const fieldLabel = "mb-1.5 block text-sm font-medium text-slate-700";

function splitDate(value?: string | null) {
  return { date: formatDate(value), time: formatTime(value) };
}

function RecordPicker({ name, label, resource, kind }: { name: string; label: string; resource: "users" | "vacancies"; kind?: string }) {
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<Row[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const statusId = useId();
  useEffect(() => {
    let current = true;
    const timer = setTimeout(() => {
      setLoading(true);
      const params = new URLSearchParams({ q: query, limit: "20", ...(kind ? { kind } : {}) });
      adminRequest<Page>(`/admin/${resource}?${params}`).then(data => {
        if (current) { setOptions(data.items.filter(row => row.is_active !== false)); setError(""); }
      }).catch(error => { if (current) setError(error instanceof Error ? error.message : "Unable to load options."); })
        .finally(() => { if (current) setLoading(false); });
    }, 200);
    return () => { current = false; clearTimeout(timer); };
  }, [query, resource, kind]);
  return <fieldset className="rounded-2xl border border-slate-200/70 bg-slate-50 p-4">
    <legend className="sr-only">{label}</legend>
    <label className={fieldLabel} htmlFor={`${name}-search`}>{label}</label>
    <div className="relative">
      <Search aria-hidden className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
      <input id={`${name}-search`} type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder={resource === "users" ? "Search by email…" : "Search vacancy title…"} aria-describedby={statusId} className={cn(inputClass, "h-11 pl-10")} />
    </div>
    <select aria-label={`Select ${label.toLowerCase()}`} name={name} required defaultValue="" className={cn(selectClass, "mt-2")}><option value="">Choose {label.toLowerCase()}</option>{options.map(row => <option key={row.id} value={row.id}>{row.email ?? `${row.title} · ID ${row.id}`}</option>)}</select>
    <p id={statusId} aria-live="polite" className="mt-2 flex items-center gap-1.5 text-xs text-slate-500">{loading ? <><Spinner className="size-3" />Searching…</> : error ? <span className="text-red-700">{error}</span> : `${options.length} ${options.length === 1 ? "match" : "matches"}${options.length === 20 ? " (showing first 20)" : ""}`}</p>
  </fieldset>;
}

function ManagementForm({ open, state, onClose, onSave, studio }: { open: boolean; state: FormState; onClose: () => void; onSave: () => void; studio: boolean }) {
  const router = useRouter();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [role, setRole] = useState("hr");
  const [vacancyTitle, setVacancyTitle] = useState(state.row?.title ?? "");
  const [confirm, confirmDialog] = useConfirm();
  const titles: Record<Mode, string> = { user: "Create account", password: "Set password", roles: "Manage roles", vacancy: "Create vacancy", "edit-vacancy": "Edit vacancy", assignment: "Assign staff to vacancy" };
  const dialogIcons: Record<Mode, ReactNode> = { user: <UserPlus />, password: <KeyRound />, roles: <UserCog />, vacancy: <BriefcaseBusiness />, "edit-vacancy": <Pencil />, assignment: <Link2 /> };
  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const values = new FormData(event.currentTarget);
    const value = (name: string) => String(values.get(name) ?? "");
    setError("");
    if (["user", "password"].includes(state.mode) && value("password") !== value("confirm")) { setError("The passwords do not match."); return; }
    if (values.get("is_admin") && !(await confirm({ title: "Grant administrator access?", message: "Grant administrator access to this new account?", confirmLabel: "Grant access", icon: <ShieldCheck /> }))) return;
    setPending(true);
    let leaving = false;
    try {
      switch (state.mode) {
        case "user": await adminRequest("/admin/users", "POST", { email: value("email"), password: value("password"), role: value("role"), is_admin: values.get("is_admin") === "on" }); break;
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
        case "assignment": await adminRequest("/admin/assignments", "POST", { user_id: Number(value("user_id")), vacancy_id: Number(value("vacancy_id")) }); break;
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
          <AnimatePresence initial={false}>{role !== "candidate" && <motion.label key="admin" initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.2, ease }} className="block overflow-hidden">
            <span className="flex items-start gap-3 rounded-2xl border border-brand-100 bg-brand-50/70 p-3.5 text-sm">
              <input name="is_admin" type="checkbox" className="mt-0.5 size-4 shrink-0 accent-brand-600" />
              <span><span className="font-medium text-slate-800">Grant administrator access</span><span className="mt-0.5 block text-xs leading-5 text-slate-500">Administrators can manage every account, vacancy and assignment.</span></span>
            </span>
          </motion.label>}</AnimatePresence>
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
          hint={studio ? "Next, you will set up the job description, scorecard and approval in the vacancy studio." : "Staff assigned to this vacancy set up the job description, scorecard and approval in the vacancy studio."} />}
        {state.mode === "edit-vacancy" && <TextField name="title" label="Vacancy title" icon={<BriefcaseBusiness />} required maxLength={200} defaultValue={state.row?.title ?? ""} hint="Changes the vacancy title only." />}
        {state.mode === "assignment" && <RecordPicker name="user_id" label="Staff member" resource="users" kind="staff" />}
        {state.mode === "assignment" && <RecordPicker name="vacancy_id" label="Vacancy" resource="vacancies" />}
        <FormMessage message={error} />
        <div className="flex flex-col-reverse gap-3 border-t border-slate-200/70 pt-5 sm:flex-row sm:justify-end">
          <button disabled={pending} type="button" onClick={onClose} className={buttonClass({ variant: "secondary" })}>Cancel</button>
          <button disabled={pending} aria-busy={pending} className={buttonClass()}>{pending ? <><Spinner />{state.mode === "vacancy" && studio ? "Opening studio…" : "Saving…"}</> : <><CheckCircle2 aria-hidden />{state.mode === "vacancy" ? studio ? "Create and set up" : "Create vacancy" : "Save changes"}</>}</button>
        </div>
      </form>
    </Dialog>
    {confirmDialog}
  </>;
}

function StatusBadge({ row }: { row: Row }) {
  // Vacancies: staff archive (read-only) and never-approved drafts are not "Active".
  // Applications of an archived vacancy count as archived too (hidden unless "Include archived").
  return row.deleted_at || row.vacancy_status === "archived" || row.vacancy_archived ? <Badge tone="neutral" dot>Archived</Badge>
    : row.vacancy_status === "draft" ? <Badge tone="warning" dot>Draft</Badge> : row.is_active === false ? <Badge tone="warning" dot>Disabled</Badge> : <Badge tone="success" dot>Active</Badge>;
}

function recordHref(row: Row, section: Section) {
  if (row.deleted_at) return undefined;
  if (section === "vacancies") return `/admin/vacancies/${row.id}`;
  if (section === "applications" && row.vacancy_id != null) {
    return `/staff/resumes?vacancy_id=${row.vacancy_id}&application_id=${row.id}`;
  }
  return undefined;
}

function RecordSummary({ row, section }: { row: Row; section: Section }) {
  return <div className="flex min-w-0 flex-1 items-start gap-3">
    {section === "users" && row.email ? <Avatar email={row.email} size="sm" className="mt-0.5 ring-0" /> : <span aria-hidden className="mt-0.5 grid size-8 shrink-0 place-items-center rounded-xl bg-slate-100 text-slate-500 [&_svg]:size-4">{section === "vacancies" ? <BriefcaseBusiness /> : section === "assignments" ? <UserRoundCheck /> : <FileStack />}</span>}
    <div className="min-w-0">
      {section === "vacancies" && !row.deleted_at ? <>
        <Link href={`/admin/vacancies/${row.id}`} className="rounded font-medium text-slate-900 underline-offset-4 [overflow-wrap:anywhere] hover:text-brand-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500">{row.title}</Link>
        <p className="mt-0.5 flex items-center gap-1 text-xs text-slate-500">Preview, mandatory &amp; interview questions<ChevronRight aria-hidden className="size-3.5 transition-transform group-hover/row:translate-x-0.5" /></p>

      </> : section === "applications" && recordHref(row, section) ? <Link href={recordHref(row, section)!} aria-label={`View screening results for ${row.email ?? `application ${row.id}`}`} className="rounded font-medium text-slate-900 underline-offset-4 [overflow-wrap:anywhere] hover:text-brand-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500">{row.email ?? `Application ${row.id}`}</Link> : <p className="font-medium text-slate-900 [overflow-wrap:anywhere]">{row.email ?? row.title}</p>}
      {row.vacancy_title && <p className="mt-0.5 flex items-center gap-1.5 text-xs text-slate-700"><BriefcaseBusiness aria-hidden className="size-3.5 shrink-0" /><span className="break-words">{row.vacancy_title}</span>{row.vacancy_id != null && <RecordId value={row.vacancy_id} className="text-[0.68rem]" />}</p>}
      {(row.is_external || row.vacancy_archived) && <div className="mt-1.5 flex flex-wrap gap-1">
        {row.is_external && <Badge tone="neutral" className="text-[0.7rem]">External screening</Badge>}
        {row.vacancy_archived && <Badge tone="neutral" className="text-[0.7rem]">Archived vacancy</Badge>}
      </div>}
      {row.roles && <div className="mt-1.5 flex flex-wrap gap-1">{row.roles.map(role => <Badge key={role} tone="neutral" className="text-[0.7rem]">{roleLabel(role)}</Badge>)}{row.is_admin && <Badge tone="brand" className="text-[0.7rem]"><ShieldCheck aria-hidden className="size-3" />administrator</Badge>}</div>}
    </div>
  </div>;
}

export function AdminConsole({ user, initialSection }: { user: Identity; initialSection?: Section }) {
  const loadVersion = useRef(0);
  const router = useRouter();
  const [section, setSection] = useState<Section>(initialSection ?? "users");
  // Row navigation complements the keyboard-accessible name link; nested controls stay independent.
  const openRecord = (row: Row) => {
    const href = recordHref(row, section);
    return href ? (event: { target: EventTarget; defaultPrevented: boolean }) => {
      if (event.defaultPrevented || (event.target as HTMLElement).closest("a,button,input,select,textarea,dialog,[role=menu],[role=menuitem],[role=dialog]")) return;
      if (window.getSelection()?.toString()) return;
      router.push(href);
    } : undefined;
  };
  const [rows, setRows] = useState<Row[]>([]);
  const [summary, setSummary] = useState<Partial<Record<Section, number>>>({});
  const [total, setTotal] = useState(0);
  const [page, setPage] = useState(0);
  const [query, setQuery] = useState("");
  const [recommendation,setRecommendation]=useState("all"),[decision,setDecision]=useState("all");
  const [scoreScopes, setScoreScopes] = useState<ScoreScope[]>([]);
  const [scoreScope, setScoreScope] = useState("");
  const [sortOrder, setSortOrder] = useState("default");
  const appliedOrder = sortOrder === "applied-asc" ? "asc" : sortOrder === "applied-desc" ? "desc" : undefined;
  const scoreOrder = appliedOrder ? "default" : sortOrder;
  const [archived, setArchived] = useState(false);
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
      const params = new URLSearchParams({ limit: "25", offset: String(page * 25), include_archived: String(archived), ...(["users", "vacancies"].includes(section) ? { q: query } : {}), ...(section==="applications"?{recommendation,decision,score_order:scoreOrder,...(appliedOrder?{applied_order:appliedOrder}:{}),...(scoreScope?{configuration_id:scoreScope}:{})}:{}) });
      const [data, counts] = await Promise.all([adminRequest<Page>(`/admin/${section}?${params}`), adminRequest<Partial<Record<Section, number>>>("/admin/summary")]);
      if (version !== loadVersion.current) return;
      setRows(data.items); setTotal(data.total); setSummary(counts);
      if (section === "applications") setScoreScopes(data.score_scopes ?? []);
      if (page > 0 && page * 25 >= data.total) setPage(Math.max(0, Math.ceil(data.total / 25) - 1));
    } catch (error) { if (version === loadVersion.current) setError(error instanceof Error ? error.message : "Unable to load records."); }
    finally { if (version === loadVersion.current) setLoading(false); }
  }, [section, page, query, archived,recommendation,decision,scoreScope,scoreOrder,appliedOrder]);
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
  const createMode: Partial<Record<Section, Mode>> = { users: "user", vacancies: "vacancy", assignments: "assignment" };
  const createLabel: Partial<Record<Section, string>> = { users: "Create account", vacancies: "Create vacancy", assignments: "Assign staff" };

  const archiveMessage = (row: Row) => section === "users" ? `Archive ${row.email}? Its sessions and related access will be revoked; stored rows are retained.` : section === "vacancies" ? `Archive ${row.title}? Linked assignments and applications will also be archived.` : section === "assignments" ? "Remove this staff member's vacancy access? The assignment record will be retained." : "Archive this application? Its stored record will be retained.";
  const archive = (row: Row) => void change(archiveMessage(row), `/admin/${section}/${row.id}`, "DELETE", undefined, { title: section === "assignments" ? "Remove access?" : "Archive record?", confirmLabel: section === "assignments" ? "Remove access" : "Archive", tone: "danger", icon: section === "assignments" ? <UserMinus /> : <Archive /> });

  function rowActions(row: Row): MenuAction[] {
    if (section === "users") return [
      { label: "Roles", icon: <UserCog />, onSelect: () => setForm({ mode: "roles", row }) },
      { label: "Password", icon: <KeyRound />, onSelect: () => setForm({ mode: "password", row }) },
      { label: row.is_active ? "Disable" : "Enable", icon: row.is_active ? <UserRoundX /> : <UserRoundCheck />, onSelect: () => void change(`${row.is_active ? "Disable" : "Enable"} ${row.email}? Disabling revokes existing sessions.`, `/admin/users/${row.id}/status`, "PATCH", { enabled: !row.is_active }, { title: row.is_active ? "Disable account?" : "Enable account?", confirmLabel: row.is_active ? "Disable" : "Enable", tone: row.is_active ? "danger" : undefined, icon: row.is_active ? <UserRoundX /> : <UserRoundCheck /> }) },
      ...(!row.roles?.includes("candidate") ? [{ label: row.is_admin ? "Remove admin" : "Make admin", icon: row.is_admin ? <ShieldOff /> : <ShieldCheck />, onSelect: () => void change(`${row.is_admin ? "Remove" : "Grant"} administrator access for ${row.email}?`, `/admin/users/${row.id}/administrator`, "PUT", { enabled: !row.is_admin }, { title: row.is_admin ? "Remove administrator access?" : "Grant administrator access?", confirmLabel: row.is_admin ? "Remove admin" : "Make admin", tone: row.is_admin ? "danger" : undefined, icon: row.is_admin ? <ShieldOff /> : <ShieldCheck /> }) }] : []),
      { label: "Archive", icon: <Archive />, tone: "danger", separatorBefore: true, onSelect: () => archive(row) },
    ];
    if (section === "vacancies") return [
      { label: "Edit", icon: <Pencil />, onSelect: () => setForm({ mode: "edit-vacancy", row }) },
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
    if (section === "assignments") return <button type="button" className={buttonClass({ variant: "secondary", size: "sm", className: "text-red-700 hover:border-red-200 hover:bg-red-50 hover:text-red-700" })} disabled={disabled} onClick={() => archive(row)}><UserMinus aria-hidden />Remove access</button>;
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

  return <div className="min-h-dvh text-slate-900 lg:grid lg:grid-cols-[284px_minmax(0,1fr)]">
    {/* Desktop sidebar */}
    <aside className="sticky top-0 hidden h-dvh p-3 pr-0 lg:block"><div className="glass flex h-full flex-col rounded-[1.75rem] px-4 py-6">
      <Link href="/staff" className="mx-2 w-fit rounded-xl"><Brand caption="Administration" /></Link>
      <p className="mx-3 mt-9 text-[0.68rem] font-semibold uppercase tracking-[0.16em] text-slate-400">Manage</p>
      <nav aria-label="Administration sections" className="mt-3 grid gap-1">{sections.map(item => navButton(item, "side"))}</nav>
      <div className="mt-auto grid gap-3">
        <Link href="/staff" className="flex items-center gap-2 rounded-xl px-3 py-2.5 text-sm font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"><ArrowLeft aria-hidden className="size-4" />Staff workspace</Link>
        <div className="rounded-2xl border border-slate-200/70 bg-slate-50 p-3">
          <div className="flex items-center gap-3"><Avatar email={user.email} /><div className="min-w-0"><p className="text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-brand-600">Administrator</p><p className="truncate text-sm font-medium text-slate-800" title={user.email}>{user.email}</p></div></div>
          <SignOut variant="secondary" block className="mt-3" />
        </div>
      </div>
    </div></aside>

    <div className="min-w-0">
      <header className="sticky top-0 z-30 px-3 pt-3 sm:px-5 lg:px-6"><div className="glass glass-bar rounded-[1.4rem]">
        <div className="flex h-16 items-center justify-between gap-4 pl-4 pr-2.5 sm:pl-5">
          <Link href="/staff" className="rounded-xl lg:hidden"><Brand caption="Administration" /></Link>
          <nav aria-label="Breadcrumb" className="hidden items-center gap-2 text-sm lg:flex"><span className="text-slate-400">Administration</span><ChevronRight aria-hidden className="size-4 text-slate-300" /><span aria-current="page" className="font-medium text-slate-800">{labels[section]}</span></nav>
          <div className="flex items-center gap-2"><span className="hidden sm:contents"><ThemeToggle /></span><UserMenu user={user} links={[{ href: "/staff", label: "Staff workspace", icon: <LayoutDashboard /> }]} /></div>
        </div>
        <nav aria-label="Administration sections" className="scrollbar-none flex gap-1 overflow-x-auto border-t border-slate-200/70 px-3 py-2 lg:hidden">{sections.map(item => navButton(item, "tab"))}</nav>
      </div></header>

      <main id="main" className="mx-auto max-w-7xl px-4 pb-16 pt-8 sm:px-6 lg:px-10 lg:pt-9">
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

        <ul aria-label="Record counts" className="mt-8 grid grid-cols-2 gap-3 md:grid-cols-4">
          {sections.map((item, index) => <motion.li key={item} initial={popHidden} animate={{ ...popShown, y: section === item ? -6 : 0, scale: section === item ? 1.03 : 1 }} whileHover={{ y: -8 }} transition={popTransition(0.08 * index)}>
            <button disabled={busy} onClick={() => selectSection(item)} aria-pressed={section === item} className={cn(cardClass, "spotlight group relative h-full w-full overflow-hidden p-4 text-left transition-shadow hover:shadow-lift active:scale-[0.99] disabled:opacity-60 sm:p-5", section === item && "border-brand-200 ring-2 ring-brand-100 dark:border-brand-200")}>
              <div className="flex items-start justify-between gap-2"><span title={labels[item]} className="min-w-0 truncate whitespace-nowrap pt-0.5 text-xs font-medium uppercase tracking-wide text-slate-500">{labels[item]}</span><span aria-hidden className={cn("grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br text-white shadow-md transition group-hover:scale-110 group-hover:rotate-3 [&_svg]:size-4", tones[item])}>{icons[item]}</span></div>
              <p className="mt-3 text-3xl font-semibold tabular-nums tracking-tight">{summary[item] === undefined ? <Skeleton className="h-9 w-14" /> : <RollingNumber key={`${section}-card-${item}`} value={summary[item]} delay={300} />}</p>
              <p className="mt-1 text-xs text-slate-500">Current records</p>
            </button>
          </motion.li>)}
        </ul>

        <AnimatePresence>{error && <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} className="overflow-hidden">
          <Alert tone="danger" className="mt-6" action={<button onClick={() => void load()} className={buttonClass({ variant: "secondary", size: "sm" })}><RefreshCw aria-hidden />Retry</button>}>{error}</Alert>
        </motion.div>}</AnimatePresence>

        <section aria-label={`${labels[section]} records`} className={cn(cardClass, "relative mt-6 overflow-hidden")}>
          <AnimatePresence>{loading && rows.length > 0 && <motion.div aria-hidden initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} className="absolute inset-x-0 top-0 z-10 h-0.5 overflow-hidden bg-brand-100"><motion.div className="h-full w-1/3 rounded-full bg-gradient-to-r from-transparent via-brand-500 to-transparent" animate={{ x: ["-100%", "300%"] }} transition={{ duration: 1.1, repeat: Infinity, ease: "easeInOut" }} /></motion.div>}</AnimatePresence>

          <div className="flex flex-col gap-3 border-b border-slate-200/70 px-4 py-4 sm:flex-row sm:items-center sm:justify-between sm:px-5">
            {searchable ? <div className="relative w-full sm:max-w-xs">
              <Search aria-hidden className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
              <input type="search" disabled={busy} aria-label="Search records" value={query} onChange={event => { setQuery(event.target.value); setPage(0); }} placeholder={section === "users" ? "Search email…" : "Search vacancy title…"} className={cn(inputClass, "h-10 rounded-full pl-10 pr-9 text-sm [&::-webkit-search-cancel-button]:hidden")} />
              {query && <button type="button" onClick={() => { setQuery(""); setPage(0); }} aria-label="Clear search" className="absolute right-2 top-1/2 grid size-6 -translate-y-1/2 place-items-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700"><X aria-hidden className="size-3.5" /></button>}
            </div> : <p className="text-sm font-medium text-slate-700">{labels[section]}</p>}
            <div className="flex items-center justify-between gap-4 sm:justify-end">
              <label className="inline-flex items-center gap-2.5 text-sm text-slate-600">
                <input disabled={busy} type="checkbox" role="switch" aria-checked={archived} checked={archived} onChange={event => { setArchived(event.target.checked); setPage(0); }} className="peer sr-only" />
                <span aria-hidden className="relative h-5 w-9 rounded-full bg-slate-200 transition peer-checked:bg-accent peer-focus-visible:outline-2 peer-focus-visible:outline-offset-2 peer-focus-visible:outline-brand-600 peer-disabled:opacity-50 after:absolute after:left-0.5 after:top-0.5 after:size-4 after:rounded-full after:bg-white after:shadow after:transition-transform peer-checked:after:translate-x-4" />
                Include archived
              </label>
              <button type="button" onClick={() => void load()} disabled={busy || loading} aria-label="Refresh records" className={buttonClass({ variant: "ghost", size: "sm", className: "size-8 px-0" })}><RefreshCw aria-hidden className={cn(loading && "motion-safe:animate-spin")} /></button>
            </div>
          </div>

          {section==="applications"&&<div className="flex flex-wrap gap-4 border-b border-slate-200 p-4">
           <label className="text-xs font-medium">Vacancy / scorecard<select aria-label="Filter vacancy scorecard" className={cn(inputClass,"mt-1 h-10 min-w-48")} value={scoreScope} onChange={e=>{setScoreScope(e.target.value);if(!appliedOrder)setSortOrder(e.target.value ? "desc" : "default");setPage(0);}}><option value="">All vacancies</option>{scoreScopes.map(scope=><ScopeOption key={scope.configuration_id} scope={scope} all={scoreScopes}/>)}</select></label>
           <label className="text-xs font-medium">Sort by<select aria-label="Sort applications" className={cn(inputClass,"mt-1 h-10 min-w-40")} value={sortOrder} onChange={e=>{setSortOrder(e.target.value);setPage(0);}}><option value="default">Application order</option><option value="applied-desc">Applied date: newest first</option><option value="applied-asc">Applied date: oldest first</option><option value="desc" disabled={!scoreScope}>Score: highest first</option><option value="asc" disabled={!scoreScope}>Score: lowest first</option></select></label>
           <label className="text-xs font-medium">AI recommendation<select aria-label="Filter AI recommendation" className={cn(inputClass,"mt-1 h-10 min-w-48")} value={recommendation} onChange={e=>{setRecommendation(e.target.value);setPage(0);}}>{['all',...Object.keys(recommendationTones)].map(value=><option key={value} value={value}>{recommendationTones[value]?.label??"All recommendations"}</option>)}</select></label>
           <label className="text-xs font-medium">Decision<select aria-label="Filter decision" className={cn(inputClass,"mt-1 h-10 min-w-40")} value={decision} onChange={e=>{setDecision(e.target.value);setPage(0);}}>{['all',...Object.keys(decisionTones)].map(value=><option key={value} value={value}>{decisionTones[value]?.label??"All decisions"}</option>)}</select></label>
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
            <div className="hidden overflow-x-auto md:block">
              <table className="w-full min-w-[720px] text-left text-sm">
                <caption className="sr-only">{labels[section]}</caption>
                <thead className="bg-slate-50 text-[0.7rem] uppercase tracking-wider text-slate-500"><tr><th scope="col" className="px-5 py-3 font-semibold">ID</th><th scope="col" className="px-5 py-3 font-semibold">{section === "users" ? "Account" : section === "vacancies" ? "Vacancy" : "Person & vacancy"}</th><th scope="col" className="px-5 py-3 font-semibold">Status</th>{section==="applications"&&<><th scope="col" aria-sort={scoreOrder==="default"?"none":scoreOrder==="desc"?"descending":"ascending"} className="px-5 py-3 font-semibold"><button type="button" disabled={!scoreScope} title={scoreScope?"Toggle screening score order":"Select a vacancy scorecard to sort"} onClick={()=>{setSortOrder(scoreOrder==="desc"?"asc":"desc");setPage(0);}} className="whitespace-nowrap uppercase tracking-wider disabled:cursor-default">Screening score {scoreOrder==="desc"?"↓":scoreOrder==="asc"?"↑":""}</button></th><th scope="col" className="px-5 py-3 font-semibold">Resume · DISC · IQ</th></>}<th scope="col" aria-sort={section==="applications"?(appliedOrder==="asc"?"ascending":appliedOrder==="desc"?"descending":"none"):undefined} className="px-5 py-3 font-semibold">{section==="applications"?"Applied at":"Created"}</th><th scope="col" className="px-5 py-3 text-right font-semibold"><span className="sr-only">Actions</span><span aria-hidden>Actions</span></th></tr></thead>
                <tbody className="divide-y divide-slate-200/60">
                  {rows.map((row, index) => {
                    const created = splitDate(row.created_at);
                    return <motion.tr key={row.id} initial={{ opacity: 0, y: 22, scale: 0.95 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ ...popSpring, delay: 0.12 + Math.min(index, 12) * 0.06, opacity: { duration: 0.6, ease, delay: 0.12 + Math.min(index, 12) * 0.06 } }} onClick={openRecord(row)} className={cn("group/row align-middle transition-colors hover:bg-brand-50/50", row.deleted_at && "bg-slate-50", recordHref(row, section)&&"cursor-pointer")}>
                      <td className="px-5 py-4 text-sm font-semibold tabular-nums text-slate-600">{row.id}</td>
                      <td className="px-5 py-4"><RecordSummary row={row} section={section} /></td>
                      <td className="px-5 py-4"><StatusBadge row={row} />{row.deleted_at && <p className="mt-1.5 whitespace-nowrap text-[0.7rem] text-slate-600">{formatDateTime(row.deleted_at)}</p>}</td>
                      {section==="applications"&&<td className="px-5 py-4"><ApplicationScore row={row}/></td>}
                      {section==="applications"&&<td className="px-5 py-4 align-top"><ApplicationTones row={row} className="mb-2.5"/><ApplicationArtifacts applicationId={row.id}/></td>}<td className="whitespace-nowrap px-5 py-4"><p className="text-sm font-medium text-slate-800">{created.date}</p><p className="mt-0.5 text-xs text-slate-600">{created.time}</p></td>
                      <td className="px-5 py-4"><div className="flex justify-end">{renderActions(row)}</div></td>
                    </motion.tr>;
                  })}
                </tbody>
              </table>
            </div>
            {/* Mobile cards */}
            <ul className="divide-y divide-slate-200/60 md:hidden">
              {rows.map((row, index) => <motion.li key={row.id} initial={{ opacity: 0, y: 22, scale: 0.95 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ ...popSpring, delay: 0.12 + Math.min(index, 12) * 0.06, opacity: { duration: 0.6, ease, delay: 0.12 + Math.min(index, 12) * 0.06 } }} onClick={openRecord(row)} className={cn("group/row px-4 py-4", recordHref(row, section)&&"cursor-pointer")}>
                <div className="flex items-start justify-between gap-3"><RecordSummary row={row} section={section} />{renderActions(row)}</div>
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
        </section>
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
    {confirmDialog}
  </div>;
}
