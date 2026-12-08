"use client";

import { Archive, ArrowLeft, ArrowRight, Bot, CalendarClock, BriefcaseBusiness, Building2, Calculator, Check, ChevronDown, ChevronRight, ClipboardCheck, ClipboardList, Copy, Eye, FileText, History, LayoutDashboard, LockKeyhole, MapPin, MessagesSquare, Pencil, Plus, Save, Search, ShieldCheck, SlidersHorizontal, Trash2, TrendingUp, UserRoundCheck, Wallet, GraduationCap, Hourglass, type LucideIcon } from "lucide-react";
import { motion } from "motion/react";
import Link from "next/link";
import { useCallback, useEffect, useId, useState, type ReactNode } from "react";
import { AppHeader } from "@/components/app-frame";
import { WorkflowWatcher } from "@/components/pipeline-status";
import { SalaryResearchPanel } from "@/components/salary-research-panel";
import { DraftingPanel } from "@/components/drafting-panel";
import { ProjectContext } from "@/components/project-context";
import { QuestionnairePanel } from "@/components/questionnaire-panel";
import { ScorecardGenerator } from "@/components/scorecard-generator";
import { UserMenu } from "@/components/user-menu";
import { Dialog, useConfirm } from "@/components/ui/dialog";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { Reveal, RollingNumber, popHidden, popShown, popSpring, popTransition } from "@/components/ui/motion";
import { buttonClass, cardClass, cn, inputClass, interactiveCardClass } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import type { Identity } from "@/lib/api";
import { SALARY_CURRENCIES, WORK_MODES, editableBrief, formatCgpa, formatExperience, formatSalary, workModeLabel, type Brief, type Configuration, type Vacancy } from "@/lib/vacancies";
import { formatDateTime } from "@/lib/datetime";

const base = "/staff/vacancies";
const labelClass = "block text-sm font-medium text-slate-700";
const textareaClass = cn(inputClass, "py-3 leading-6");
const statusTone = { draft: "warning", approved: "success", archived: "neutral" } as const;
const selectClass = cn(inputClass, "h-11");
const tints = ["from-violet-500/20", "from-amber-500/20", "from-sky-500/20", "from-emerald-500/20", "from-fuchsia-500/20"];
const stepTones = ["from-violet-400 to-purple-700", "from-amber-400 to-orange-600", "from-emerald-400 to-teal-600"];

export function VacancyWorkspace({ user, initialId }: { user: Identity; initialId: number | null }) {
  const [rows, setRows] = useState<Vacancy[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState("");
  const [filter, setFilter] = useState("approved");
  const [active, setActive] = useState<number | null>(initialId);
  const [createOpen, setCreateOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams({ q: query, limit: "12", offset: String(offset) });
      if (filter) params.set("status", filter);
      const result = await request<{ items: Vacancy[]; total: number }>(`${base}?${params}`);
      setRows(result.items); setTotal(result.total); setError("");
    } catch (e) { setError((e as Error).message); } finally { setLoading(false); }
  }, [query, offset, filter]);
  useEffect(() => { if (active === null) { const timer = setTimeout(() => void reload(), 200); return () => clearTimeout(timer); } }, [reload, active]);
  function open(id: number | null) { setActive(id); window.history.replaceState(null, "", id ? `${base}?id=${id}` : base); }
  async function create() {
    setBusy(true); setError("");
    try {
      const record = await request<Vacancy>(base, "POST", { title: title.trim() });
      setCreateOpen(false); setTitle(""); open(record.id);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <div className="min-h-dvh text-slate-900">
    <AppHeader caption="Recruitment studio" account={<UserMenu user={user} />} nav={[
      { href: "/staff", label: "Workspace", icon: <LayoutDashboard /> },
      { href: "/staff/vacancies", label: "Vacancies", icon: <BriefcaseBusiness />, current: true },
      { href: "/staff/resumes", label: "Resumes", icon: <FileText /> },
    ...(user.is_admin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []),
    ]} />
    <main id="main" className="mx-auto max-w-[74rem] px-4 py-8 sm:px-6 sm:py-10">
      {active !== null ? <VacancyEditor key={active} id={active} onBack={() => open(null)} /> : <>
        <Reveal className="flex flex-wrap items-end justify-between gap-5">
          <div><p className="text-xs font-semibold uppercase tracking-[0.2em] text-brand-600">Manual setup · Internal only</p><h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">Build a clearer hiring brief.</h1><p className="mt-3 max-w-xl text-sm leading-6 text-slate-500">Save the role brief now. Generate an AI scorecard, review it and route the draft to HR for approval.</p></div>
          <button onClick={() => setCreateOpen(true)} className={buttonClass()}><Plus aria-hidden />New vacancy</button>
        </Reveal>
        <Reveal delay={0.1} className="mt-7 grid gap-3 sm:grid-cols-3">
          {[["01", "Define the role", "JD, seniority and responsibilities"], ["02", "AI prepares the scorecard", "AI proposal · review before applying"], ["03", "HR reviews & approves", "Validated scorecard + immutable version"]].map(([n, title, detail], index) => <div key={n} className={cn(interactiveCardClass, "flex items-start gap-3 p-4")}><span className={cn("grid size-9 shrink-0 place-items-center rounded-xl bg-gradient-to-br font-mono text-xs font-semibold text-white shadow-md", stepTones[index])}>{n}</span><div><h2 className="text-sm font-semibold">{title}</h2><p className="mt-1 text-xs leading-5 text-slate-500">{detail}</p></div></div>)}
        </Reveal>
        <div className="mt-7 flex flex-wrap items-center gap-3">
          <div className="relative min-w-48 flex-1"><Search aria-hidden className="absolute left-3 top-3.5 size-4 text-slate-400" /><input aria-label="Search vacancies" placeholder="Search assigned vacancies…" value={query} onChange={e => { setQuery(e.target.value); setOffset(0); }} className={cn(inputClass, "h-11 rounded-full pl-10")} /></div>
          <div className="w-44 shrink-0"><select aria-label="Vacancy status" value={filter} onChange={e => { setFilter(e.target.value); setOffset(0); }} className={cn(selectClass, "rounded-full")}><option value="">All statuses</option>{["draft", "approved", "archived"].map(s => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}</select></div>
          <span className="text-xs tabular-nums text-slate-500"><span className="sr-only" aria-live="polite">{total} assigned</span><span aria-hidden><RollingNumber value={total} delay={0} /> assigned</span></span>
        </div>
        {error && <Alert className="mt-4" action={<button className="underline" onClick={() => void reload()}>Retry</button>}>{error}</Alert>}
        {loading ? <div role="status" className="flex items-center justify-center gap-3 py-20 text-sm text-slate-500"><Spinner />Loading vacancies…</div> : rows.length ? <div className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-3">{rows.map((v, index) => <motion.button key={v.id} initial={{ opacity: 0, y: 32, scale: 0.9 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ ...popSpring, delay: Math.min(index, 8) * 0.08, opacity: { duration: 0.6, delay: Math.min(index, 8) * 0.08 } }} onClick={() => open(v.id)} className={cn(interactiveCardClass, "group overflow-hidden p-5 text-left")}>
          <span aria-hidden className={cn("pointer-events-none absolute inset-0 -z-10 bg-gradient-to-br to-transparent to-60% opacity-80", tints[index % tints.length])} />
          <div className="flex items-center justify-between"><span className="grid size-11 place-items-center rounded-2xl bg-white/70 text-slate-700 shadow-sm ring-1 ring-black/5 dark:bg-white/10 dark:text-white dark:ring-white/10"><BriefcaseBusiness aria-hidden className="size-5" /></span><Badge tone={statusTone[v.status]} dot>{v.status}</Badge></div>
          <h2 className="mt-5 break-words text-lg font-semibold">{v.title}</h2><p className="mt-2 font-mono text-xs text-slate-500">VAC-{String(v.id).padStart(3, "0")}</p>
          <div className="mt-6 flex items-center justify-between border-t border-slate-200/70 pt-4"><span className="text-xs text-slate-500">{v.approved_version ? `Approved v${v.approved_version}` : "Awaiting approval"}{v.draft_id ? " · Draft available" : ""}</span><ArrowRight aria-hidden className="size-4 text-brand-600 transition group-hover:translate-x-1" /></div>
        </motion.button>)}</div> : <div className={cn(cardClass, "mt-5 px-6 py-16 text-center")}><BriefcaseBusiness aria-hidden className="mx-auto size-10 text-slate-400 motion-safe:animate-float" /><h2 className="mt-4 font-semibold">No matching vacancies</h2><p className="mt-2 text-sm text-slate-500">Create a vacancy to get started. You will be assigned automatically.</p></div>}
        {total > 12 && <div className="mt-5 flex justify-end gap-2"><button disabled={!offset || loading} onClick={() => setOffset(o => Math.max(0, o - 12))} className={buttonClass({ variant: "secondary" })}>Previous</button><button disabled={offset + 12 >= total || loading} onClick={() => setOffset(o => o + 12)} className={buttonClass({ variant: "secondary" })}>Next</button></div>}
      </>}
    </main>
    <Dialog open={createOpen} onClose={() => { if (!busy) setCreateOpen(false); }} dismissible={!busy} title="Create an internal vacancy" description="Start with a role title. You can complete the brief and scorecard in your draft." icon={<BriefcaseBusiness />}>
      <form onSubmit={e => { e.preventDefault(); void create(); }} className="space-y-5"><label className={labelClass}>Role title<input autoFocus required maxLength={200} value={title} onChange={e => setTitle(e.target.value)} placeholder="e.g. Senior Backend Engineer" className={cn(inputClass, "mt-2 h-12")} /></label><p className="text-xs leading-5 text-slate-500">Your account is assigned automatically. An administrator can assign HR or additional hiring managers.</p>{error && <Alert>{error}</Alert>}<button disabled={busy || !title.trim()} className={buttonClass({ className: "w-full" })}>{busy ? <Spinner /> : <Plus aria-hidden />}Create draft</button></form>
    </Dialog>
  </div>;
}

function VacancyEditor({ id, onBack }: { id: number; onBack: () => void }) {
  const [vacancy, setVacancy] = useState<Vacancy | null>(null);
  const [versionId, setVersionId] = useState<number | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [tab, setTab] = useState<"brief" | "scorecard" | "preview" | "questions" | "interview">("brief");
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [contextReady, setContextReady] = useState(false);
  const [confirm, confirmation] = useConfirm();
  const version = vacancy?.versions?.find(v => v.id === versionId);
  const locked = version?.status !== "draft" || vacancy?.status === "archived";
  function accept(record: Vacancy, preferred?: number | null) {
    setVacancy(record);
    const chosen = record.versions?.find(v => v.id === preferred) ?? record.versions?.find(v => v.id === record.draft_id) ?? record.versions?.[0];
    setVersionId(chosen?.id ?? null); setBrief(chosen ? editableBrief(chosen) : null); setDirty(false);
  }
  const load = useCallback(async () => {
    try { accept(await request<Vacancy>(`${base}/${id}`)); setError(""); }
    catch (e) { setError((e as Error).message); }
  }, [id]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load]);
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => { if (dirty) e.preventDefault(); };
    window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  async function leave() { if (!dirty || await confirm({ title: "Leave this draft?", message: "Your unsaved changes will be lost.", confirmLabel: "Leave draft" })) onBack(); }
  async function switchVersion(nextId: number) {
    if (dirty && !await confirm({ title: "Switch versions?", message: "Your unsaved changes will be lost.", confirmLabel: "Switch version" })) return;
    if (vacancy) accept(vacancy, nextId);
  }
  async function run(path: string, method: string, body?: unknown, message = "Role brief saved.") {
    setBusy(true); setError(""); setNotice("");
    try { const record = await request<Vacancy>(`${base}/${id}${path}`, method, body); accept(record); setNotice(message); }
    catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  function change(values: Partial<Brief>) { setBrief(current => current ? { ...current, ...values } : current); setDirty(true); setNotice(""); }
  if (!vacancy) return <div className="space-y-5"><button onClick={onBack} className={buttonClass({ variant: "ghost" })}><ArrowLeft aria-hidden />All vacancies</button>{error ? <Alert action={<button onClick={() => void load()} className="underline">Retry</button>}>{error}</Alert> : <div role="status" className="flex items-center gap-3 py-20"><Spinner />Loading configuration…</div>}</div>;
  const salaryError = brief && brief.salary_min != null && brief.salary_max != null && brief.salary_min > brief.salary_max ? "Minimum salary cannot exceed the maximum." : "";
  const cgpaError = brief?.min_cgpa != null && brief.min_cgpa > 4 ? "CGPA must be between 0.00 and 4.00." : "";
  const experienceError = brief?.min_experience_years != null && brief.min_experience_years > 50 ? "Enter 50 years or fewer." : "";
  const validInputs = Boolean(brief?.title.trim()) && !salaryError && !cgpaError && !experienceError;
  // Salary is advertised pay, not scorecard evidence: only role-context edits retire the scorecard.
  const contextDirty = Boolean(dirty && brief && version && (["title", "jd", "responsibilities", "seniority", "location", "employment_type", "work_mode", "min_cgpa", "min_experience_years"] as const).some(key => brief[key] !== editableBrief(version)[key]));
  const approveReady = !dirty && version && !version.approval_errors.length && !locked;

  return <>
    <button onClick={() => void leave()} className={buttonClass({ variant: "ghost", size: "sm", className: "-ml-3" })}><ArrowLeft aria-hidden />All vacancies</button>
    <Reveal className="mt-5 flex flex-wrap items-start justify-between gap-5">
      <div><div className="flex flex-wrap items-center gap-2"><p className="font-mono text-xs text-slate-400">VAC-{String(id).padStart(3, "0")}</p><Badge tone={statusTone[vacancy.status]} dot>{vacancy.status}</Badge>{dirty && <Badge tone="warning">Unsaved changes</Badge>}</div><h1 className="mt-3 break-words text-3xl font-semibold tracking-tight">{brief?.title || vacancy.title}</h1><p className="mt-2 text-sm text-slate-500">Internal role configuration · {vacancy.approved_version ? `Approved v${vacancy.approved_version} preserved` : "Not yet approved"}</p></div>
      <div className="flex flex-wrap gap-2">
        {vacancy.status !== "archived" && !vacancy.draft_id && <button disabled={busy} onClick={() => void run("/drafts", "POST", { source_version_id: version?.id }, "New draft created. Previous approvals are preserved.")} className={buttonClass({ variant: "secondary" })}><Copy aria-hidden />{version ? "Create new draft" : "Start configuration"}</button>}
        {locked && vacancy.draft_id && vacancy.status !== "archived" && <button onClick={() => void switchVersion(vacancy.draft_id!)} className={buttonClass({ variant: "secondary" })}>Open current draft</button>}
      </div>
    </Reveal>
    <WorkflowWatcher vacancyId={id} />
    {error && <Alert className="mt-5" action={<button onClick={() => void load()} className="shrink-0 underline">Reload</button>}>{error}</Alert>}
    {notice && <Alert tone="success" className="mt-5">{notice}</Alert>}
    <div className="mt-7 grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_290px] xl:gap-8">
      <div className="min-w-0">
        <div className="glass mb-6 flex flex-wrap items-center gap-1 rounded-[1.75rem] p-1.5 xl:flex-nowrap xl:rounded-full" role="tablist" aria-label="Vacancy editor">
          {([["brief", "Role brief", FileText], ["scorecard", "Scorecard", SlidersHorizontal], ["preview", "Preview", Eye], ["questions", "Mandatory questions", ClipboardList], ["interview", "Interview questions", MessagesSquare]] as const).map(([value, label, Icon]) => <button key={value} id={`tab-${value}`} role="tab" aria-controls={`panel-${value}`} aria-selected={tab === value} tabIndex={tab === value ? 0 : -1} onKeyDown={event => {
            const tabs = ["brief", "scorecard", "preview", "questions", "interview"] as const;
            const index = tabs.indexOf(value);
            const next = event.key === "ArrowRight" ? tabs[(index + 1) % tabs.length] : event.key === "ArrowLeft" ? tabs[(index + tabs.length - 1) % tabs.length] : event.key === "Home" ? tabs[0] : event.key === "End" ? tabs[tabs.length - 1] : null;
            if (next) { event.preventDefault(); setTab(next); document.getElementById(`tab-${next}`)?.focus(); }
          }} onClick={() => setTab(value)} className={cn("relative flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full px-4 py-2.5 text-sm font-medium transition-colors", tab === value ? "text-slate-900" : "text-slate-500 hover:text-slate-900")}>{tab === value && <motion.span aria-hidden layoutId="vacancy-tab" transition={{ type: "spring", stiffness: 480, damping: 36 }} className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-black/5 dark:bg-white/10 dark:ring-white/10" />}<Icon aria-hidden className="relative size-4" /><span className="relative">{label}</span></button>)}
        </div>
        {brief ? <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`}>
          <motion.div key={tab} initial={popHidden} animate={popShown} transition={popTransition()}>
          {locked && tab !== "questions" && <Alert tone="info" className="mb-6"><LockKeyhole aria-hidden className="mr-2 inline size-4" />{vacancy.status === "archived" ? "Archived vacancy. Configuration history is read-only." : "Approved snapshot. Create a new draft to make changes."}</Alert>}
          {tab === "brief" && <div className="space-y-6">
          {version && <>
            <ProjectContext key={version.id} vacancyId={id} versionId={version.id} onReady={setContextReady} />
            <DraftingPanel vacancyId={id} version={version} kind="vacancy" dirty={dirty} contextReady={contextReady} onApplied={record => accept(record, version.id)} />
          </>}
          <fieldset disabled={locked || busy} className={cn(cardClass, "min-w-0 space-y-6 p-5 sm:p-7")}>
            <div><h2 className="text-lg font-semibold">Define the role</h2><p className="mt-1 text-sm text-slate-500">Be specific about the work and the level of ownership.</p></div>
            <Field label="Role title"><input aria-label="Role title" value={brief.title} maxLength={200} onChange={e => change({ title: e.target.value })} className={cn(inputClass, "h-11")} /></Field>
            <div className="grid gap-x-4 gap-y-6 sm:grid-cols-2">
              <Field label="Seniority"><select aria-label="Seniority" value={brief.seniority} onChange={e => change({ seniority: e.target.value })} className={selectClass}><option value="">Choose level</option>{["intern", "junior", "mid", "senior", "lead", "manager"].map(v => <option key={v} value={v}>{v[0].toUpperCase() + v.slice(1)}</option>)}</select></Field>
              <Field label="Employment type"><select aria-label="Employment type" value={brief.employment_type} onChange={e => change({ employment_type: e.target.value })} className={selectClass}><option value="">Choose type</option>{["full_time", "part_time", "contract", "internship", "temporary"].map(v => <option key={v} value={v}>{v[0].toUpperCase() + v.slice(1).replaceAll("_", " ")}</option>)}</select></Field>
              <Field label="Location"><input aria-label="Location" value={brief.location} maxLength={200} onChange={e => change({ location: e.target.value })} placeholder="e.g. Kuala Lumpur" className={cn(inputClass, "h-11")} /></Field>
              <Field label="Work mode" hint="Optional"><select aria-label="Work mode" value={brief.work_mode} onChange={e => change({ work_mode: e.target.value })} className={selectClass}><option value="">Choose work mode</option>{WORK_MODES.map(([v, text]) => <option key={v} value={v}>{text}</option>)}</select></Field>
            </div>
            <div className="grid gap-x-4 gap-y-6 sm:grid-cols-2">
              <Field label="Minimum CGPA" hint="Optional · out of 4.00" error={cgpaError}><CgpaInput value={brief.min_cgpa} invalid={Boolean(cgpaError)} onChange={min_cgpa => change({ min_cgpa })} /></Field>
              <Field label="Minimum years of experience" hint="Optional" error={experienceError}><input aria-label="Minimum years of experience" inputMode="numeric" placeholder="e.g. 2" value={brief.min_experience_years ?? ""} aria-invalid={Boolean(experienceError)} onChange={e => { const digits = e.target.value.replace(/\D/g, "").slice(0, 3); change({ min_experience_years: digits ? Number(digits) : null }); }} className={cn(inputClass, "h-11 tabular-nums")} /></Field>
            </div>
            <SalaryField brief={brief} error={salaryError} onChange={change} />
            <Field label="Job description"><textarea aria-label="Job description" value={brief.jd} maxLength={20000} rows={6} onChange={e => change({ jd: e.target.value })} placeholder="Describe the purpose of this role and its contribution to the team…" className={textareaClass} /></Field>
            <Field label="Responsibilities"><textarea aria-label="Responsibilities" value={brief.responsibilities} maxLength={20000} rows={5} onChange={e => change({ responsibilities: e.target.value })} placeholder="What will this person own and deliver?" className={textareaClass} /></Field>
            <div className="flex flex-col gap-4 border-t border-slate-200 pt-6 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-xs leading-5 text-slate-500">Junior and senior roles should use different responsibilities, criteria and evidence anchors.</p>
              {!locked && version && <button type="button" disabled={busy || !validInputs || !dirty} onClick={() => void run(`/versions/${version.id}`, "PUT", { ...brief!, revision: version.revision })} className={buttonClass({ className: "shrink-0 self-end sm:self-auto" })}>{busy ? <Spinner /> : <Save aria-hidden />}Save role brief</button>}
            </div>
          </fieldset>
          {version && <SalaryResearchPanel key={`salary-${version.id}`} vacancyId={id} version={version} dirty={dirty} onApplied={record => accept(record, version.id)} />}
          </div>}

          {tab === "interview" && (version?.status === "approved" ? <DraftingPanel vacancyId={id} version={version} kind="interview" /> : <Alert tone="info">Approve a vacancy configuration before drafting interview questions.</Alert>)}
          {tab === "scorecard" && <div className="space-y-3">
            {version && <>
              <div className={cn(cardClass, "p-5 sm:p-7")}><ScorecardGenerator key={version.id} vacancyId={id} version={version} dirty={dirty} locked={locked} onApplied={record => { accept(record, version.id); setNotice("AI proposal applied. HR approval is still required."); }} /></div>
            </>}
          </div>}
          {tab === "questions" && (version?.status === "approved" ? <QuestionnairePanel key={version.id} vacancyId={id} configurationId={version.id} /> : <Alert tone="info">Approve the vacancy configuration before generating mandatory-rule questions.</Alert>)}
          {tab === "preview" && <div className={cn(cardClass, "space-y-6 p-5 sm:p-7")}>
            <div><Badge tone="brand">{dirty ? "Unsaved preview" : `Version ${version?.version}`}</Badge><h2 className="mt-4 text-2xl font-semibold">{brief.title}</h2><div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-sm"><span className="inline-flex items-center gap-1.5 text-slate-500"><MapPin aria-hidden className="size-4" />{brief.location || "Location needed"}</span><span aria-hidden className="hidden h-4 w-px bg-slate-200 sm:block" /><ul aria-label="Role details" className="flex flex-wrap gap-2"><MetaChip icon={TrendingUp} label="Level" value={brief.seniority} missing="Level needed" /><MetaChip icon={BriefcaseBusiness} label="Type" value={brief.employment_type.replaceAll("_", " ")} missing="Type needed" />{brief.min_cgpa != null && <MetaChip icon={GraduationCap} label="Min. CGPA" value={formatCgpa(brief.min_cgpa)} missing="" plain />}{brief.min_experience_years != null && <MetaChip icon={Hourglass} label="Experience" value={formatExperience(brief.min_experience_years)} missing="" plain />}{brief.work_mode && <MetaChip icon={Building2} label="Work mode" value={workModeLabel(brief.work_mode)} missing="" />}{formatSalary(brief) && <MetaChip icon={Wallet} label="Salary" value={formatSalary(brief)} missing="" plain />}</ul></div></div>
            {([ ["Job description", brief.jd], ["Responsibilities", brief.responsibilities] ] as const).map(([title, value]) => <section key={title}><h3 className="text-sm font-semibold">{title}</h3><p className="mt-2 whitespace-pre-wrap break-words text-sm leading-7 text-slate-600">{value || "Not yet provided"}</p></section>)}
            <div className="border-t border-slate-200/70 pt-6"><ScorecardReview version={version} dirty={dirty} /></div>
          </div>}
        </motion.div>
        </section> : <div className={cn(cardClass, "p-8 text-center text-sm text-slate-500")}>No active configuration. Start a new draft to continue.</div>}
      </div>
      <aside className="space-y-4 lg:sticky lg:top-24">
        {(() => {
          const briefState: Status = dirty || version?.role_brief_errors.length ? "attention" : version ? "done" : "pending";
          const scoreState: Status = dirty ? "attention" : version?.scorecard_state === "ready" ? "done" : version?.scorecard_state === "needs_review" ? "attention" : "pending";
          const doneCount = [briefState, scoreState].filter(state => state === "done").length;
          const weight = Math.min(100, Number(version?.weight_total ?? 0));
          return <section className={cn(cardClass, "overflow-hidden")}>
            <div className="border-b border-slate-200/70 px-5 pb-4 pt-5">
              <div className="flex items-center justify-between gap-3">
                <h2 className="flex items-center gap-2.5 text-sm font-semibold tracking-tight"><InkIcon icon={ClipboardList} />Vacancy readiness</h2>
                <span className="text-xs font-medium tabular-nums text-slate-500"><span className="text-slate-900">{doneCount}</span> of 2 ready</span>
              </div>
              <div aria-hidden className="mt-3.5 grid grid-cols-2 gap-1.5">{[briefState, scoreState].map((state, index) => <span key={index} className={cn("h-1 rounded-full transition-colors duration-500", state === "done" ? "bg-emerald-500" : state === "attention" ? "bg-amber-400" : "bg-slate-200")} />)}</div>
            </div>
            <ol className="px-5 pt-4">
              <ReadinessItem icon={FileText} title="Role brief" state={briefState} live detail={dirty ? "Unsaved changes" : version?.role_brief_errors.length ? "Draft saved · details can be completed later" : "Saved and complete"} />
              <ReadinessItem icon={ClipboardCheck} title="Scorecard" state={scoreState} last detail={dirty ? "Save role changes before review" : version?.scorecard_state === "ready" ? "Ready for review" : version?.scorecard_state === "needs_review" ? "Saved scorecard needs validation" : "Awaiting AI generation"}>
                {!dirty && version?.scorecard_state === "ready" && <div className="mt-2.5">
                  <div className="flex items-center justify-between text-[11px] text-slate-500"><span>Weight allocated</span><span className="font-medium tabular-nums text-slate-700">{Number(version.weight_total)}%</span></div>
                  <div aria-hidden className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-[linear-gradient(90deg,#8b5cf6,#6366f1)] transition-[width] duration-700" style={{ width: `${weight}%` }} /></div>
                </div>}
              </ReadinessItem>
            </ol>
            <div className="px-5 pb-5">
              {contextDirty && version?.criteria.length ? <p className="mt-4 text-xs leading-5 text-amber-700">Changing role details will retire this draft’s scorecard and require regeneration. Approved versions remain unchanged.</p> : null}
              {!dirty && version && version.scorecard_state === "awaiting_generation" && <p className="mt-4 rounded-xl bg-slate-50 p-3 text-xs leading-5 text-slate-500">Your role brief can be saved now. Preparation starts automatically when a complete role brief is saved. Review proposals in the Scorecard tab. No manual weight or anchor entry is required.</p>}
              {!dirty && version && version.scorecard_state !== "awaiting_generation" && version.approval_errors.length > 0 && <ul className="mt-4 space-y-2">{version.approval_errors.map(e => <li key={e} className="flex gap-2 text-xs leading-5 text-slate-500"><ChevronRight aria-hidden className="mt-0.5 size-3 shrink-0 text-amber-500" />{e}</li>)}</ul>}
              {!locked && version?.scorecard_state === "awaiting_generation" && <p className="mt-3 text-xs leading-5 text-slate-500">Approval unlocks after a complete scorecard is available and validated.</p>}
              {!locked && <p className="mt-4 text-xs leading-5 text-slate-500">Any assigned HR or hiring manager can approve the completed configuration. Approval publishes the vacancy to candidates.</p>}
              {!locked && version ? <button disabled={busy || !approveReady} onClick={async () => { if (await confirm({ title: "Approve this configuration?", message: "This snapshot will become immutable. Future changes require a new draft. Approval does not run screening.", confirmLabel: "Approve version" })) void run(`/versions/${version.id}/approve`, "POST", { revision: version.revision }, "HR approval recorded. This version is now immutable."); }} className={buttonClass({ className: "mt-4 w-full" })}><ShieldCheck aria-hidden />Approve version</button> :
                locked && <p className="mt-1 flex items-center gap-2.5 rounded-xl bg-emerald-50 px-3 py-2.5 text-xs leading-5 text-emerald-800 ring-1 ring-inset ring-emerald-200/70"><LockKeyhole aria-hidden className="size-3.5 shrink-0" />{vacancy.status === "archived" ? "Archived · read-only" : "Approved · locked and published"}</p>}
            </div>
          </section>;
        })()}

        <section className={cn(cardClass, "p-5")}>
          <h2 className="flex items-center gap-2.5 text-sm font-semibold tracking-tight"><InkIcon icon={History} />Version history</h2>
          <ol className="mt-4 space-y-1.5">
            {vacancy.versions?.map(v => { const active = versionId === v.id; const approved = v.status === "approved"; return <li key={v.id}>
              <button disabled={busy} onClick={() => void switchVersion(v.id)} aria-current={active ? "true" : undefined}
                className={cn("group flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition", active ? "border-brand-200 bg-brand-50/70 shadow-[0_8px_20px_-14px_var(--color-accent-glow)]" : "border-transparent hover:border-slate-200 hover:bg-slate-50")}>
                <span aria-hidden className={cn("grid size-8 shrink-0 place-items-center rounded-full text-[11px] font-semibold tabular-nums ring-1 ring-inset", active ? "bg-[linear-gradient(155deg,#2e2640,#17121f)] text-white ring-white/10" : "bg-white text-slate-500 ring-slate-200 dark:bg-white/5")}>v{v.version}</span>
                <span className="min-w-0 flex-1"><span className="block text-sm font-medium text-slate-900">Version {v.version}</span>
                  <span className={cn("mt-0.5 inline-flex items-center gap-1 text-[11px] font-medium", approved ? "text-emerald-700" : "text-slate-500")}>{approved ? <><Check aria-hidden className="size-3" />Approved</> : <><Pencil aria-hidden className="size-3" />Draft</>}</span></span>
                {active ? <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-brand-700 ring-1 ring-inset ring-brand-200 dark:bg-white/10"><Eye aria-hidden className="size-3" />Viewing</span>
                  : <ChevronRight aria-hidden className="size-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-slate-500" />}
              </button>
            </li>; })}
          </ol>
          {version?.approved_at && <dl className="mt-4 grid gap-2 rounded-xl bg-slate-50/80 p-3 text-xs ring-1 ring-inset ring-slate-200/60">
            <div className="flex items-center justify-between gap-3"><dt className="flex items-center gap-1.5 text-slate-500"><UserRoundCheck aria-hidden className="size-3.5" />Approved by</dt><dd className="font-medium text-slate-800">User {version.approved_by}</dd></div>
            <div className="flex items-center justify-between gap-3"><dt className="flex items-center gap-1.5 text-slate-500"><CalendarClock aria-hidden className="size-3.5" />Approved on</dt><dd className="text-right font-medium tabular-nums text-slate-800"><time>{formatDateTime(version.approved_at)}</time></dd></div>
          </dl>}
        </section>

        <nav aria-label="Vacancy actions" className={cn(cardClass, "space-y-0.5 overflow-hidden p-1.5")}>
          {vacancy.status !== "archived" && !locked && version && <SideAction icon={Trash2} label="Discard draft" hint="Approved history is kept" tone="danger" disabled={busy} onClick={async () => { if (await confirm({ title: "Discard this draft?", message: "The draft is soft-deleted. Approved history is preserved.", confirmLabel: "Discard draft", tone: "danger" })) void run(`/versions/${version.id}`, "DELETE", { revision: version.revision }, "Draft discarded. Approved history retained."); }} />}
          {vacancy.status !== "archived" && <SideAction icon={Archive} label="Archive vacancy" hint="Make this vacancy read-only" tone="danger" disabled={busy} onClick={async () => { if (await confirm({ title: "Archive this vacancy?", message: "The vacancy becomes read-only. All versions and assignments remain available to authorised staff.", confirmLabel: "Archive vacancy", tone: "danger" })) void run("/archive", "POST", undefined, "Vacancy archived. History retained."); }} />}
          <SideAction icon={ArrowLeft} label="Recruitment workspace" hint="Back to your vacancies" href="/staff" />
        </nav>
      </aside>
    </div>
    {confirmation}
  </>;
}


/** Applied draft or approved scorecard, separate from unapplied AI proposals. */
function ScorecardReview({ version, dirty }: { version?: Configuration; dirty: boolean }) {
  const headingId = useId();
  const hasScorecard = Boolean(version?.criteria.length || version?.mandatory_rules.length);
  const provenance = version?.generation_provenance;
  const status = !hasScorecard ? { tone: "neutral" as const, label: "Not applied yet" } : version?.status === "approved" ? { tone: "success" as const, label: "Approved · read-only" } : { tone: "brand" as const, label: "Draft" };
  return <section className="space-y-6" aria-labelledby={headingId}>
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex min-w-0 items-start gap-3.5">
        <span aria-hidden className="grid size-11 shrink-0 place-items-center rounded-2xl bg-gradient-to-br from-emerald-400 to-teal-600 text-white shadow-md"><ClipboardCheck className="size-5" /></span>
        <div className="min-w-0"><div className="flex flex-wrap items-center gap-2.5"><h2 id={headingId} className="text-lg font-semibold">Saved scorecard</h2><Badge tone={status.tone} dot>{status.label}</Badge></div><p className="mt-1 text-sm leading-6 text-slate-500">What is currently saved on this version. Proposals you have not applied stay in the AI drafting step.</p></div>
      </div>
    </header>

    {!hasScorecard && <div className="rounded-2xl border border-dashed border-slate-300 px-5 py-8 text-center"><ClipboardCheck aria-hidden className="mx-auto size-8 text-slate-400" /><p className="mt-3 text-sm font-medium">No scorecard applied yet</p><p className="mx-auto mt-1 max-w-sm text-sm leading-6 text-slate-500">Generate a proposal from the saved brief, review it, then choose “Apply proposal to draft”.</p></div>}
    {dirty && hasScorecard && <Alert tone="warning">This scorecard reflects the saved brief. Save changed role details before reviewing; changed context requires a new scorecard.</Alert>}

    {hasScorecard && version && <dl className="grid grid-cols-3 gap-3">
      {([["Mandatory rules", String(version.mandatory_rules.length)], ["Criteria", String(version.criteria.length)], ["Weight allocated", `${Number(version.weight_total)}%`]] as const).map(([label, value]) => <div key={label} className="rounded-2xl border border-slate-200/70 bg-slate-50 p-3.5"><dt className="text-xs text-slate-500">{label}</dt><dd className="mt-1 text-xl font-semibold tabular-nums">{value}</dd></div>)}
    </dl>}

    {provenance && <details className="group rounded-2xl border border-slate-200/70 bg-slate-50">
      <summary className="flex cursor-pointer list-none flex-wrap items-center justify-between gap-3 p-4 [&::-webkit-details-marker]:hidden">
        <span className="flex min-w-0 items-center gap-3"><span aria-hidden className="grid size-9 shrink-0 place-items-center rounded-xl bg-brand-50 text-brand-600 ring-1 ring-brand-100"><Bot className="size-4" /></span><span className="min-w-0"><span className="block text-sm font-semibold">Generated by AI · proposal {provenance.job_id}</span><span className="block break-words text-xs text-slate-500">{provenance.provider} / {provenance.model} · source revision r{provenance.source_revision}</span></span></span>
        <span className="flex items-center gap-2 text-xs text-slate-500">{provenance.proposal.unsupported_requirements.length} not enforced<ChevronDown aria-hidden className="size-4 transition-transform group-open:rotate-180" /></span>
      </summary>
      <div className="grid gap-3 border-t border-slate-200/70 p-4">
        <NoteList title="Not enforced · missing from the brief" notes={provenance.proposal.unsupported_requirements} tone="slate" />
      </div>
    </details>}

    {hasScorecard && version && <>
      <section aria-label="Mandatory rules">
        <h3 className="flex items-center gap-2 text-sm font-semibold"><ShieldCheck aria-hidden className="size-4 text-brand-600" />Mandatory rules<span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-500">{version.mandatory_rules.length}</span></h3>
        {version.mandatory_rules.length ? <ol className="mt-3 grid gap-2">{version.mandatory_rules.map((r, i) => <li key={i} className="flex gap-3 rounded-xl border border-slate-200/70 bg-slate-50 p-3.5 text-sm"><span aria-hidden className="grid size-6 shrink-0 place-items-center rounded-full bg-brand-50 text-xs font-semibold text-brand-700 ring-1 ring-brand-100">{i + 1}</span><div className="min-w-0"><p className="break-words font-medium">{r.name}</p><p className="mt-0.5 break-words text-slate-500">{r.requirement}</p></div></li>)}</ol> : <p className="mt-2 text-sm text-slate-500">No mandatory rules saved.</p>}
      </section>
      <section aria-label="Weighted criteria">
        <h3 className="flex items-center gap-2 text-sm font-semibold"><ClipboardCheck aria-hidden className="size-4 text-brand-600" />Weighted criteria<span className="rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-500">{Number(version.weight_total)}% allocated</span></h3>
        <div className="mt-3 space-y-2">{version.criteria.map((c, i) => <details key={i} className="group rounded-xl border border-slate-200/70 bg-slate-50 transition-colors open:bg-surface">
          <summary className="flex cursor-pointer list-none items-center gap-4 p-4 [&::-webkit-details-marker]:hidden">
            <span className="min-w-0 flex-1"><span className="block break-words text-sm font-semibold">{c.name}</span><span aria-hidden className="mt-2 block h-1.5 overflow-hidden rounded-full bg-slate-200"><span className="block h-full rounded-full bg-gradient-to-r from-brand-400 to-brand-600" style={{ width: `${Math.min(100, Number(c.weight) || 0)}%` }} /></span></span>
            <span className="font-mono text-sm font-semibold tabular-nums text-brand-600">{Number(c.weight)}%</span>
            <ChevronDown aria-hidden className="size-4 shrink-0 text-slate-400 transition-transform group-open:rotate-180" />
          </summary>
          <div className="border-t border-slate-200/70 px-4 pb-4 pt-3"><p className="break-words text-sm leading-6 text-slate-500">{c.description}</p><ol className="mt-3 space-y-2 text-sm">{c.anchors.map(a => <li key={a.rating} className="flex gap-3 rounded-lg bg-slate-50 p-3"><span className="grid size-6 shrink-0 place-items-center rounded-full bg-brand-50 text-xs font-semibold text-brand-700">{a.rating}</span><span className="break-words">{a.description}</span></li>)}</ol></div>
        </details>)}</div>
      </section>
      <p className="flex gap-2.5 rounded-xl bg-slate-50 p-3.5 text-xs leading-5 text-slate-500"><Calculator aria-hidden className="mt-0.5 size-4 shrink-0" />Points = weight × evidenced rating ÷ 4. Round half-up to two decimals per criterion, then sum. Missing evidence stays unknown. DISC is separate.</p>
    </>}
  </section>;
}

/** Form field: one fixed-height label row so every title sits the same distance from its control. */
function Field({ label, hint, error, children }: { label: string; hint?: string; error?: string; children: ReactNode }) {
  return <label className="block min-w-0">
    <span className="flex h-5 items-center justify-between gap-3 text-sm font-medium text-slate-700">{label}{hint && <span className="text-xs font-normal text-slate-400">{hint}</span>}</span>
    <span className="mt-2 block">{children}</span>
    {error && <span role="alert" className="mt-2 block text-xs text-red-600">{error}</span>}
  </label>;
}

/** Up to two decimals; keeps a partially typed value such as "3." visible while editing. */
function CgpaInput({ value, invalid, onChange }: { value: number | null; invalid: boolean; onChange: (value: number | null) => void }) {
  const [text, setText] = useState("");
  const shown = text !== "" && Number(text) === value ? text : value == null ? "" : value.toFixed(2);
  return <input aria-label="Minimum CGPA" inputMode="decimal" placeholder="e.g. 3.00" value={shown} aria-invalid={invalid}
    onChange={e => { const next = e.target.value.trim(); if (!/^\d{0,1}(\.\d{0,2})?$/.test(next)) return; setText(next); onChange(next === "" || next === "." ? null : Number(next)); }}
    className={cn(inputClass, "h-11 tabular-nums")} />;
}

/** Advertised pay: staff can type it, or leave it empty for an AI draft to suggest. */
function SalaryField({ brief, error, onChange }: { brief: Brief; error: string; onChange: (values: Partial<Brief>) => void }) {
  const id = useId();
  const amount = (value: string) => { const digits = value.replace(/[^\d]/g, ""); return digits ? Math.min(Number(digits), 1_000_000_000) : null; };
  const shown = (value: number | null) => value == null ? "" : value.toLocaleString("en-US");
  return <div role="group" aria-labelledby={`${id}-label`} className="min-w-0">
    <span className="flex h-5 items-center justify-between gap-3 text-sm font-medium text-slate-700"><span id={`${id}-label`}>Salary range</span><span className="text-xs font-normal text-slate-400">Optional · AI can suggest one</span></span>
    <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-[7.5rem_minmax(0,1fr)_minmax(0,1fr)_9rem]">
      <select aria-label="Salary currency" value={brief.salary_currency} onChange={e => onChange({ salary_currency: e.target.value })} className={selectClass}>{SALARY_CURRENCIES.map(code => <option key={code} value={code}>{code}</option>)}</select>
      <input aria-label="Minimum salary" inputMode="numeric" placeholder="Minimum" value={shown(brief.salary_min)} onChange={e => onChange({ salary_min: amount(e.target.value) })} aria-invalid={Boolean(error)} aria-describedby={error ? `${id}-error` : undefined} className={cn(inputClass, "h-11 tabular-nums")} />
      <input aria-label="Maximum salary" inputMode="numeric" placeholder="Maximum" value={shown(brief.salary_max)} onChange={e => onChange({ salary_max: amount(e.target.value) })} aria-invalid={Boolean(error)} aria-describedby={error ? `${id}-error` : undefined} className={cn(inputClass, "h-11 tabular-nums")} />
      <select aria-label="Salary period" value={brief.salary_period} onChange={e => onChange({ salary_period: e.target.value })} className={selectClass}><option value="month">per month</option><option value="year">per year</option></select>
    </div>
    {error && <p id={`${id}-error`} role="alert" className="mt-2 text-xs text-red-600">{error}</p>}
  </div>;
}

/** One labelled role attribute (level, employment type); an empty value shows as a warning. */
function MetaChip({ icon: Icon, label, value, missing, plain }: { icon: LucideIcon; label: string; value: string; missing: string; plain?: boolean }) {
  return <li className={cn("inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-medium ring-1 ring-inset", value ? "bg-surface text-slate-700 ring-slate-200" : "bg-amber-50 text-amber-800 ring-amber-200/70")}>
    <Icon aria-hidden className={cn("size-3.5", value ? "text-brand-500" : "")} />
    <span className="text-slate-500">{label}</span>
    <span className={plain ? "" : "capitalize"}>{value || missing}</span>
  </li>;
}

function NoteList({ title, notes, tone }: { title: string; notes: string[]; tone: "amber" | "slate" }) {
  return <div className={cn("rounded-xl border p-3.5", tone === "amber" ? "border-amber-200 bg-amber-50" : "border-slate-200/70 bg-surface")}>
    <h4 className="text-xs font-semibold uppercase tracking-wide text-slate-600">{title}</h4>
    {notes.length ? <ul className="mt-2 space-y-1.5 text-sm leading-6">{notes.map((note, i) => <li key={i} className="flex gap-2"><span aria-hidden className={cn("mt-2.5 size-1.5 shrink-0 rounded-full", tone === "amber" ? "bg-amber-500" : "bg-slate-400")} /><span className="break-words">{note}</span></li>)}</ul> : <p className="mt-2 text-sm text-slate-500">None flagged.</p>}
  </div>;
}

type Status = "done" | "attention" | "pending";

/** Small ink-tile heading icon, matching the workspace's classic accent style. */
function InkIcon({ icon: Icon }: { icon: LucideIcon }) {
  return <span aria-hidden className="grid size-7 place-items-center rounded-lg bg-[linear-gradient(155deg,#2e2640,#17121f)] text-violet-200 ring-1 ring-inset ring-white/10 dark:bg-[linear-gradient(155deg,#3a3150,#211b2c)]"><Icon className="size-3.5" /></span>;
}

/** One step of the readiness checklist: a status node on a thin rail, with title, detail and a status pill. */
function ReadinessItem({ icon: Icon, title, detail, state, last = false, live = false, children }: { icon: LucideIcon; title: string; detail: string; state: Status; last?: boolean; live?: boolean; children?: ReactNode }) {
  const [label, pill] = { done: ["Complete", "bg-emerald-50 text-emerald-700 ring-emerald-200/70"], attention: ["Needs attention", "bg-amber-50 text-amber-800 ring-amber-200/70"], pending: ["Pending", "bg-slate-100 text-slate-500 ring-slate-200/70"] }[state];
  return <li className="relative flex gap-3 pb-4">
    {!last && <span aria-hidden className={cn("absolute bottom-0 left-[15px] top-9 w-px", state === "done" ? "bg-emerald-300/70" : "bg-slate-200")} />}
    <span aria-hidden className={cn("relative grid size-8 shrink-0 place-items-center rounded-full ring-1 ring-inset [&_svg]:size-3.5",
      state === "done" ? "bg-emerald-500 text-white ring-emerald-500 shadow-[0_6px_14px_-6px_rgb(16_185_129/0.7)]" : state === "attention" ? "bg-amber-50 text-amber-600 ring-amber-300" : "bg-white text-slate-400 ring-slate-200 dark:bg-white/5")}>
      {state === "done" ? <Check strokeWidth={3} /> : <Icon />}
    </span>
    <div className="min-w-0 flex-1 pt-0.5">
      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1"><p className="text-sm font-medium text-slate-900">{title}</p><span className={cn("rounded-full px-2 py-px text-[10px] font-semibold uppercase tracking-wider ring-1 ring-inset", pill)}>{label}</span></div>
      <p aria-live={live ? "polite" : undefined} className="mt-0.5 text-xs leading-5 text-slate-500">{detail}</p>
      {children}
    </div>
  </li>;
}

/** Quiet sidebar action row: icon tile, label and hint; danger actions turn red on hover. */
function SideAction({ icon: Icon, label, hint, href, onClick, disabled, tone }: { icon: LucideIcon; label: string; hint: string; href?: string; onClick?: () => void; disabled?: boolean; tone?: "danger" }) {
  const body = <>
    <span aria-hidden className={cn("grid size-8 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-500 transition-colors [&_svg]:size-4", tone === "danger" ? "group-hover:bg-red-50 group-hover:text-red-600" : "group-hover:bg-brand-50 group-hover:text-brand-600")}><Icon /></span>
    <span className="min-w-0 flex-1"><span className={cn("block text-sm font-medium text-slate-800 transition-colors", tone === "danger" && "group-hover:text-red-700")}>{label}</span><span className="block text-[11px] text-slate-400">{hint}</span></span>
    <ChevronRight aria-hidden className="size-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-slate-500" />
  </>;
  const className = "group flex w-full items-center gap-3 rounded-xl px-2.5 py-2.5 text-left transition-colors hover:bg-slate-50 disabled:pointer-events-none disabled:opacity-50 dark:hover:bg-white/5";
  return href ? <Link href={href} className={className}>{body}</Link> : <button type="button" disabled={disabled} onClick={onClick} className={className}>{body}</button>;
}
