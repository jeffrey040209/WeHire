"use client";

import { Archive, ArrowLeft, ArrowLeftRight, ArrowRight, ArrowUp, CalendarClock, BriefcaseBusiness, Building2, Check, ChevronRight, CircleAlert, ClipboardCheck, ClipboardList, ClipboardPaste, Copy, ExternalLink, Eye, FileText, History, Info, Layers, LockKeyhole, MapPin, MessagesSquare, PauseCircle, Pencil, PlayCircle, Type, Plus, Save, Search, ShieldCheck, SlidersHorizontal, Trash2, TrendingUp, UserRoundCheck, Wallet, GraduationCap, Hourglass, Laptop, type LucideIcon } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion, type Variants } from "motion/react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useId, useRef, useState, useSyncExternalStore, type ReactNode } from "react";
import { WorkflowWatcher } from "@/components/pipeline-status";
import { SalaryResearchPanel } from "@/components/salary-research-panel";
import { InterviewPanel } from "@/components/interview-competencies";
import { DescriptionDrafting, dismissedKey, type DescriptionDraftingHandle } from "@/components/description-drafting";
import { JdText, plainText } from "@/components/jd-text";
import { ProjectContext } from "@/components/project-context";
import { QuestionnairePanel } from "@/components/questionnaire-panel";
import { ScorecardReview } from "@/components/scorecard-review";
import { ScorecardGenerator } from "@/components/scorecard-generator";
import { StaffFrame } from "@/components/staff-frame";
import { setSearchParams } from "@/lib/url-state";
import { ExternalScreening } from "@/components/external-screening";
import { ExternalVacancySwitch } from "@/components/external-vacancy-switch";
import { JobTitleField } from "@/components/job-title-field";
import { JobAdImport } from "@/components/job-ad-import";
import { VacancyReadyAcknowledgement, useVacancyReadiness, type StepState } from "@/components/vacancy-ready";
import { Dialog, useChoice, useConfirm } from "@/components/ui/dialog";
import { UnsavedWorkContext, type UnsavedRegistry, type UnsavedWork } from "@/components/unsaved-work";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { Reveal, RollingNumber, popHidden, popShown, popSpring, popTransition } from "@/components/ui/motion";
import { buttonClass, cardClass, cn, inputClass, interactiveCardClass, textareaClass as baseTextareaClass } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import { LEVELS, SALARY_CURRENCIES, WORK_MODES, editableBrief, formatCgpa, formatExperience, formatSalary, levelErrors, levelLabel, levelRange, levelsTitle, workModeLabel, type Brief, type Configuration, type Level, type LevelBand, type Vacancy, type VacancyDetails } from "@/lib/vacancies";
import { formatDateTime } from "@/lib/datetime";
import { RecordId } from "@/components/ui/record-id";

/** "a", "a and b", "a, b and c". */
const listed = (items: string[]) => items.length > 1 ? `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}` : items[0] ?? "";

const base = "/staff/vacancies";
const textareaClass = cn(baseTextareaClass, "py-3 leading-6");
const statusTone = { draft: "warning", approved: "success", archived: "neutral" } as const;
const selectClass = cn(inputClass, "h-11");
const tints = ["from-violet-500/20", "from-amber-500/20", "from-sky-500/20", "from-emerald-500/20", "from-fuchsia-500/20"];

/** Archive confirmation: say what happens to applications, and flag ones still awaiting an outcome. */
function archiveMessage(open: number) {
  const base = "The vacancy becomes read-only and its applications leave the Applications list (turn on Include archived to see them). Nothing is deleted; versions, assignments and decisions remain available to authorised staff.";
  return open > 0 ? `${open} ${open === 1 ? "application is" : "applications are"} still open (not reviewed, on hold or shortlisted). ${base}` : base;
}

export function VacancyWorkspace({ initialId }: { initialId: number | null }) {
  const [rows, setRows] = useState<Vacancy[]>([]);
  const [total, setTotal] = useState(0);
  // The list's search and status live in the address bar, so a reload or Back from a vacancy keeps them.
  const startSearch = useSearchParams();
  const startStatus = startSearch.get("status");
  const [offset, setOffset] = useState(0);
  const [query, setQuery] = useState(startSearch.get("q")?.slice(0, 200) ?? "");
  const [filter, setFilter] = useState(startStatus === "all" ? "" : ["draft", "approved", "archived"].includes(startStatus ?? "") ? startStatus! : "approved");
  const [active, setActive] = useState<number | null>(initialId);
  // cacheComponents keeps a visited studio alive between navigations, so useState(initialId) alone goes stale:
  // follow the URL's ?id= whenever it changes (e.g. arriving from Administration's Create vacancy).
  const search = useSearchParams();
  const urlId = search.get("id");
  // Deep links (e.g. from assistant cards) may name a version, tab and section to open.
  const focus = { tab: search.get("tab"), version: Number(search.get("version")) || null, section: search.get("section") };
  const [seenUrlId, setSeenUrlId] = useState(urlId);
  if (urlId !== seenUrlId) { setSeenUrlId(urlId); setActive(urlId && /^\d+$/.test(urlId) ? Number(urlId) : null); }
  const [createOpen, setCreateOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [isExternal, setIsExternal] = useState(true);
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
  // Opening a vacancy keeps the list's filters for Back; links to one version, tab or section stay with the vacancy they named.
  function open(id: number | null) { setActive(id); setSearchParams({ id, tab: null, version: null, section: null }); }
  useEffect(() => { if (active === null) setSearchParams({ q: query.trim() || null, status: filter === "approved" ? null : filter || "all" }); }, [active, query, filter]);
  async function create() {
    setBusy(true); setError("");
    try {
      const record = await request<Vacancy>(base, "POST", { title: title.trim(), is_external: isExternal });
      setCreateOpen(false); setTitle(""); open(record.id);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  return <StaffFrame stamp={active === null ? "inline" : "row"}>
    <main id="main" className="mx-auto w-full max-w-[120rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      {active !== null ? <VacancyEditor key={`${active}:${focus.version}:${focus.section}`} id={active} focus={String(active) === urlId ? focus : undefined} onBack={() => open(null)} /> : <>
        <Reveal className="flex flex-wrap items-end justify-between gap-5">
          <div className="min-w-0">
            <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">Vacancies</h1>
            <p className="mt-1.5 text-[0.95rem] text-slate-500">Draft, approve and manage the roles you&apos;re hiring for.</p>
          </div>
        </Reveal>
        <div className="mt-7 flex flex-wrap items-center gap-3">
          <div className="relative min-w-48 flex-1"><Search aria-hidden className="absolute left-3 top-3.5 size-4 text-slate-400" /><input aria-label="Search vacancies" placeholder="Search assigned vacancies…" value={query} onChange={e => { setQuery(e.target.value); setOffset(0); }} className={cn(inputClass, "h-11 rounded-full pl-10")} /></div>
          <div className="w-44 shrink-0"><select aria-label="Vacancy status" value={filter} onChange={e => { setFilter(e.target.value); setOffset(0); }} className={cn(selectClass, "rounded-full")}><option value="">All statuses</option>{["draft", "approved", "archived"].map(s => <option key={s} value={s}>{s[0].toUpperCase() + s.slice(1)}</option>)}</select></div>
          <span className="text-xs tabular-nums text-slate-500"><span className="sr-only" aria-live="polite">{total} assigned</span><span aria-hidden><RollingNumber value={total} delay={0} /> assigned</span></span>
          <button onClick={() => { setIsExternal(true); setCreateOpen(true); }} className={buttonClass({ className: "ml-auto" })}><Plus aria-hidden />New vacancy</button>
        </div>
        {error && <Alert className="mt-4" action={<button className="underline" onClick={() => void reload()}>Retry</button>}>{error}</Alert>}
        {loading ? <div role="status" className="flex items-center justify-center gap-3 py-20 text-sm text-slate-500"><Spinner />Loading vacancies…</div> : rows.length ? <div className="mt-5 grid gap-4 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">{rows.map((v, index) => <motion.button key={v.id} initial={{ opacity: 0, y: 32, scale: 0.9 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ ...popSpring, delay: Math.min(index, 8) * 0.08, opacity: { duration: 0.6, delay: Math.min(index, 8) * 0.08 } }} onClick={() => open(v.id)} className={cn(interactiveCardClass, "group flex flex-col overflow-hidden p-5 text-left")}>
          <span aria-hidden className={cn("pointer-events-none absolute inset-0 -z-10 bg-gradient-to-br to-transparent to-60% opacity-80", tints[index % tints.length])} />
          {v.is_external && <span className="pointer-events-none absolute right-0 top-4 z-10 whitespace-nowrap rounded-l-lg bg-[#5b4cc4] py-1 pl-3.5 pr-4 text-xs font-semibold text-white shadow-[0_6px_16px_-8px_rgb(76_60_190/0.75)] ring-1 ring-inset ring-white/10">External vacancy</span>}
          <div className="flex items-center justify-between gap-2">
            <span className="grid size-11 shrink-0 place-items-center rounded-2xl bg-white/70 text-slate-700 shadow-sm ring-1 ring-black/5 dark:bg-white/10 dark:text-white dark:ring-white/10"><BriefcaseBusiness aria-hidden className="size-5" /></span>
            <Badge tone={statusTone[v.status]} dot className={cn(v.is_external && "translate-y-2 self-end")}>{v.status}</Badge>
          </div>
          <h2 className="mt-5 break-words text-lg font-semibold">{v.title}</h2><p className="mt-2 flex items-center gap-2 text-xs text-slate-500"><RecordId value={v.id} />{v.details && levelsTitle(v.details) && <span>{levelsTitle(v.details)}</span>}</p>
          {v.details && <CardDetails details={v.details} />}
          <div className="mt-auto pt-6" />
          <div className="flex items-center justify-between border-t border-slate-200/70 pt-4"><span className="text-xs text-slate-500">{v.approved_version ? `Approved v${v.approved_version}` : "Awaiting approval"}{v.draft_id ? " · Draft available" : ""}</span><ArrowRight aria-hidden className="size-4 text-brand-600 transition group-hover:translate-x-1" /></div>
        </motion.button>)}</div> : <div className={cn(cardClass, "mt-5 px-6 py-16 text-center")}><BriefcaseBusiness aria-hidden className="mx-auto size-10 text-slate-400 motion-safe:animate-float" /><h2 className="mt-4 font-semibold">No matching vacancies</h2><p className="mt-2 text-sm text-slate-500">Create a vacancy to get started. You will be assigned automatically.</p></div>}
        {total > 12 && <div className="mt-5 flex justify-end gap-2"><button disabled={!offset || loading} onClick={() => setOffset(o => Math.max(0, o - 12))} className={buttonClass({ variant: "secondary" })}>Previous</button><button disabled={offset + 12 >= total || loading} onClick={() => setOffset(o => o + 12)} className={buttonClass({ variant: "secondary" })}>Next</button></div>}
      </>}
    </main>
    <Dialog open={createOpen} onClose={() => { if (!busy) setCreateOpen(false); }} dismissible={!busy} title="Create a vacancy" description="Start with a title. You can complete the brief and scorecard in your draft." icon={<BriefcaseBusiness />}>
      <form onSubmit={e => { e.preventDefault(); void create(); }} className="space-y-5">
        <JobTitleField label={isExternal ? "Posted title" : "Role title"} value={title} onChange={setTitle} source="/staff/vacancies" autoFocus disabled={busy} />
        <ExternalVacancySwitch checked={isExternal} onChange={setIsExternal} disabled={busy} />
        <p className="text-xs leading-5 text-slate-500">You and every HR account can open it. Other hiring managers cannot.</p>
        {error && <Alert>{error}</Alert>}
        <button disabled={busy || !title.trim()} className={buttonClass({ className: "w-full" })}>{busy ? <Spinner /> : <Plus aria-hidden />}Create draft</button>
      </form>
    </Dialog>
  </StaffFrame>;
}

type Focus = { tab: string | null; version: number | null; section: string | null };

function VacancyEditor({ id, focus, onBack }: { id: number; focus?: Focus; onBack: () => void }) {
  const [vacancy, setVacancy] = useState<Vacancy | null>(null);
  const [versionId, setVersionId] = useState<number | null>(null);
  const [brief, setBrief] = useState<Brief | null>(null);
  const [tab, setTab] = useState<EditorTab>(EDITOR_TABS.find(([key]) => key === focus?.tab)?.[0] ?? "brief");
  // The open tab lives in the address bar, so a reload stays on it. A link naming another tab while this
  // vacancy is open (an assistant card) switches to it here instead of reopening the vacancy.
  const [seenTab, setSeenTab] = useState(focus?.tab ?? null);
  if ((focus?.tab ?? null) !== seenTab) {
    setSeenTab(focus?.tab ?? null);
    const linkedTab = EDITOR_TABS.find(([key]) => key === focus?.tab)?.[0];
    if (linkedTab && linkedTab !== tab) setTab(linkedTab);
  }
  useEffect(() => { setSearchParams({ tab: tab === "brief" ? null : tab }); }, [tab]);
  const tabsRef = useRef<HTMLDivElement>(null);
  const [docked, setDocked] = useState(false);
  const reduceMotion = useReducedMotion();
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [contextReady, setContextReady] = useState(false);
  // The AI proposal placed in the form; saving the role brief applies it (one save, one scorecard run).
  const [proposalJobId, setProposalJobId] = useState<number | null>(null);
  const [importedJobId, setImportedJobId] = useState<number | null>(null);
  const descriptionRef = useRef<DescriptionDraftingHandle>(null);
  // After saving an "Update description and scorecard" draft: whether the scorecard started regenerating.
  const [followUp, setFollowUp] = useState<{ versionId: number } & FollowUp | null>(null);
  const briefRef = useRef<Brief | null>(null);
  useEffect(() => { briefRef.current = brief; }, [brief]);
  const [confirm, confirmation] = useConfirm();
  const [choose, choice] = useChoice<"save" | "discard">();
  const router = useRouter();
  // Asks about unsaved changes before a link leaves the editor; set each render (it reads the current form).
  const guardRef = useRef<() => Promise<Vacancy | false>>(async () => vacancy ?? false);
  // What the Scorecard and Interview panels report: changes only they hold, and steps still to finish.
  const [work, setWork] = useState<Record<string, UnsavedWork>>({});
  const report = useCallback<UnsavedRegistry>((key, item) => setWork(current => {
    if (item) return { ...current, [key]: item };
    if (!(key in current)) return current;
    const next = { ...current }; delete next[key]; return next;
  }), []);
  const panelEdits = Object.values(work).some(item => item.kind === "edit");
  const anyWork = dirty || Object.keys(work).length > 0;
  const version = vacancy?.versions?.find(v => v.id === versionId);
  const locked = version?.status !== "draft" || vacancy?.status === "archived";
  const approvedId = version?.status === "approved" && vacancy?.status !== "archived" ? version.id : null;
  const readiness = useVacancyReadiness(id, approvedId, Boolean(vacancy?.is_external));
  const editorTabs = EDITOR_TABS.filter(([key]) => vacancy?.is_external ? key !== "questions" : key !== "external");
  function accept(record: Vacancy, preferred?: number | null) {
    setVacancy(record);
    setTab(current => record.is_external && current === "questions" || !record.is_external && current === "external" ? "brief" : current);
    const chosen = record.versions?.find(v => v.id === preferred) ?? record.versions?.find(v => v.id === record.draft_id) ?? record.versions?.[0];
    setVersionId(chosen?.id ?? null); setBrief(chosen ? editableBrief(chosen) : null); setDirty(false); setProposalJobId(null);
  }
  // A linked version and section apply once, on the first load; later reloads keep the staff member's choice.
  const linked = useRef(focus ?? null);
  const load = useCallback(async () => {
    try { accept(await request<Vacancy>(`${base}/${id}`), linked.current?.version); setError(""); }
    catch (e) { setError((e as Error).message); }
  }, [id]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load]);
  const loaded = Boolean(vacancy);
  useEffect(() => {
    const target = linked.current;
    if (!loaded || !target) return;
    linked.current = null;
    if (!target.section && !target.tab) return;
    // Wait a frame so the tab's panels have rendered before scrolling to them.
    const frame = requestAnimationFrame(() => {
      const node = target.section ? document.getElementById(target.section) : null;
      if (node) node.scrollIntoView({ behavior: reduceMotion ? "auto" : "smooth", block: "start" });
      else jumpTo(EDITOR_TABS.find(([key]) => key === target.tab)?.[0] ?? null);
    });
    return () => cancelAnimationFrame(frame);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- runs once when the vacancy first loads
  }, [loaded]);
  useEffect(() => {
    // Dock the section tabs once the bar has scrolled up behind the sticky header.
    const node = tabsRef.current;
    if (!node) return;
    const offset = headerOffset();
    const observer = new IntersectionObserver(([entry]) => setDocked(!entry.isIntersecting && entry.boundingClientRect.bottom <= offset), { rootMargin: `-${offset}px 0px 0px 0px` });
    observer.observe(node);
    return () => observer.disconnect();
  }, [loaded]);
  function jumpTo(next: EditorTab | null) {
    if (next) setTab(next);
    const node = tabsRef.current;
    const top = next && node ? node.getBoundingClientRect().top + window.scrollY - headerOffset() - 16 : 0;
    window.scrollTo({ top: Math.max(0, top), behavior: reduceMotion ? "auto" : "smooth" });
    if (next) document.getElementById(`tab-${next}`)?.focus({ preventScroll: true });
  }
  useEffect(() => {
    // Closing or reloading the tab: browsers only allow their own prompt, which cannot offer to save.
    const warn = (e: BeforeUnloadEvent) => { if (dirty || panelEdits) e.preventDefault(); };
    window.addEventListener("beforeunload", warn); return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, panelEdits]);
  useEffect(() => {
    if (!anyWork) return;
    // A link elsewhere in the app (the sidebar, the header, a card) would leave the draft: ask first. Runs in the
    // capture phase, before Next's link handler, so the navigation can wait for the answer.
    const intercept = (event: MouseEvent) => {
      const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
      if (!link || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      if ((link.target && link.target !== "_self") || link.hasAttribute("download")) return;
      const url = new URL(link.href, window.location.href);
      if (url.origin !== window.location.origin || (url.pathname === window.location.pathname && url.search === window.location.search)) return;
      event.preventDefault(); event.stopPropagation();
      void guardRef.current().then(go => { if (go) router.push(url.pathname + url.search + url.hash); });
    };
    document.addEventListener("click", intercept, true);
    return () => document.removeEventListener("click", intercept, true);
  }, [anyWork, router]);
  // settleUnsaved is declared below the loading return; it checks for a loaded, edited form before reading it.
  useEffect(() => { guardRef.current = settleUnsaved; });
  async function leave() { if (await settleUnsaved()) onBack(); }
  async function switchVersion(nextId: number) {
    const record = await settleUnsaved();
    if (!record) return;
    report("scorecard-proposal", null); // the new version's scorecard panel reports its own
    accept(record, nextId);
  }
  /** Another section tab unmounts this one: ask about changes only its panels hold (the role brief survives). */
  async function goTab(next: EditorTab) {
    if (next === tab || await settleUnsaved("tab")) { setTab(next); return true; }
    return false;
  }
  async function run(path: string, method: string, body?: unknown) {
    setBusy(true); setError(""); setFollowUp(null);
    try { const record = await request<Vacancy & { scorecard_follow_up?: FollowUp }>(`${base}/${id}${path}`, method, body); accept(record); return record; }
    catch (e) { setError((e as Error).message); return null; } finally { setBusy(false); }
  }
  async function saveDraft(configurationId: number, jobId: number) {
    const record: (Vacancy & { scorecard_follow_up?: FollowUp }) | null = await run(`/versions/${configurationId}/drafting/vacancy/jobs/${jobId}/apply`, "POST", { revision: version!.revision, review_confirmed: true, brief });
    window.dispatchEvent(new Event("wehire:workflow-updated"));
    if (record?.scorecard_follow_up) setFollowUp({ versionId: configurationId, ...record.scorecard_follow_up });
    return record;
  }
  /** Approve after confirming; first warns when a finished AI description or scorecard draft of this version was
   * never saved (and not discarded), because approving keeps the older wording. */
  async function approveVersion(details: string) {
    if (!version) return;
    let unsaved: { description: number | null; scorecard: number | null } = { description: null, scorecard: null };
    // The check only adds a warning, so approval goes ahead without it when it can't be read.
    try { unsaved = await request(`${base}/${id}/versions/${version.id}/drafting/unsaved`); } catch { /* no warning */ }
    const description = unsaved.description != null && !sessionStorage.getItem(dismissedKey(unsaved.description));
    const scorecard = unsaved.scorecard != null;
    const parts = [description && "a new AI description draft", scorecard && "a new AI scorecard"].filter(Boolean).join(" and ");
    const warning = parts ? `This version has ${parts} that ${description && scorecard ? "were" : "was"} never saved, so approving keeps the older ${description && scorecard ? "description and scorecard" : description ? "description" : "scorecard"}. To use ${description && scorecard ? "them" : "it"}, cancel, then ${description ? "keep the draft and save the role brief" : ""}${description && scorecard ? ", and " : ""}${scorecard ? "apply the scorecard on the Scorecard tab" : ""}. ` : "";
    if (await confirm({ title: parts ? "Approve without the new AI draft?" : "Approve this configuration?", message: warning + details,
      confirmLabel: parts ? "Approve anyway" : "Approve version", tone: parts ? "danger" : undefined }))
      void run(`/versions/${version.id}/approve`, "POST", { revision: version.revision });
  }
  async function changeType() {
    if (!vacancy?.type_change) return;
    const external = !vacancy.is_external, plan = vacancy.type_change;
    const message = !external
      ? `${vacancy.intake_closed_at ? "Candidates can apply after intake reopens." : vacancy.approved_version ? "It appears in the candidate job list and candidates can apply." : "Once approved, it appears in the candidate job list and candidates can apply."} The role form, scorecard and interview questions stay the same. ${vacancy.draft_id
        ? "There are no mandatory questions yet. To add some, draft the scorecard again in the draft before approving it."
        : "This version has no mandatory questions. To add some, create a new version and draft its scorecard again."}`
      : plan.new_version
        ? "A new version opens with the same role form and criteria, without mandatory rules. Approve it to start uploading resumes. Saved interview questions are copied when you approve it, as long as the role form and criteria stay the same."
        : `HR uploads resumes for screening instead of candidates applying.${plan.removes_rules ? " Mandatory rules are removed from the draft." : ""} The role form and criteria stay the same.${vacancy.draft_id && vacancy.approved_version ? " Approve the draft to start uploading resumes." : ""}`;
    if (!await confirm({ title: external ? "Make this an external vacancy?" : "Make this an internal vacancy?", message, icon: <ArrowLeftRight />,
      confirmLabel: external ? plan.new_version ? "Create external version" : "Make external" : "Make internal" })) return;
    await run("/type", "POST", { is_external: external });
  }
  async function changeIntake(closed: boolean) {
    if (!vacancy) return;
    const message = closed
      ? vacancy.is_external
        ? "Uploads will close. Your team can still screen and review resumes already uploaded. You can reopen intake at any time."
        : "New applications will close. Candidates who already applied can finish their outstanding steps, and your team can continue screening and reviewing them. You can reopen intake at any time."
      : vacancy.is_external
        ? "Staff can upload resumes again when the approved scorecard is ready."
        : "Candidates can apply again once the vacancy is ready to accept applications.";
    const label = closed ? "Close intake" : "Reopen intake";
    if (!await confirm({ title: `${label}?`, message, confirmLabel: label, icon: closed ? <PauseCircle /> : <PlayCircle /> })) return;
    setBusy(true); setError("");
    try {
      const record = await request<Vacancy>(`${base}/${id}/intake`, "PUT", { closed });
      setVacancy(record);
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }
  // Values read from a pasted job ad go into the form as unsaved changes; HR reviews and saves them.
  const fillFromAd = useCallback(async (values: Partial<Brief>, jobId: number) => {
    const current = briefRef.current;
    if (current && (current.jd.trim() || current.responsibilities.trim()) && !await confirm({ title: "Replace the form with the job ad?",
      message: "The fields the ad covers are replaced, including the job description and responsibilities. Nothing is saved until you save the role brief.",
      confirmLabel: "Replace with the job ad", icon: <ClipboardPaste /> })) return false;
    // One level from the ad replaces any level bands; several levels replace the single-level fields.
    change(values.levels?.length ? { ...values, seniority: values.levels[0].level } : values.seniority ? { ...values, levels: [] } : values);
    setImportedJobId(jobId);
    return true;
  }, [confirm]);
  function change(values: Partial<Brief>) { setBrief(current => current ? { ...current, ...values } : current); setDirty(true); }
  if (!vacancy) return <div className="space-y-5"><button onClick={onBack} className={buttonClass({ variant: "ghost" })}><ArrowLeft aria-hidden />All vacancies</button>{error ? <Alert action={<button onClick={() => void load()} className="underline">Retry</button>}>{error}</Alert> : <div role="status" className="flex items-center gap-3 py-20"><Spinner />Loading configuration…</div>}</div>;
  const salaryError = brief && brief.salary_min != null && brief.salary_max != null && brief.salary_min > brief.salary_max ? "Minimum salary cannot exceed the maximum." : "";
  const cgpaError = brief?.min_cgpa != null && brief.min_cgpa > 4 ? "CGPA must be between 0.00 and 4.00." : "";
  const experienceError = brief?.min_experience_years != null && brief.min_experience_years > 50 ? "Enter 50 years or fewer." : "";
  const missingBriefFields = ([['title', vacancy.is_external ? 'Posted title' : 'Role title'], ['seniority', 'Level'], ['employment_type', 'Employment type'], ['location', 'Location'], ['jd', 'Job description'], ['responsibilities', 'Responsibilities']] as const).filter(([key]) => !brief?.[key]?.trim()).map(([, label]) => label);
  const bandErrors = brief ? levelErrors(brief.levels) : [];
  const adError = brief?.ad_url && !/^https?:\/\/\S+$/.test(brief.ad_url) ? "Enter a full link starting with https://" : "";
  const validInputs = missingBriefFields.length === 0 && !salaryError && !cgpaError && !experienceError && !bandErrors.length && !adError;
  // Salary is advertised pay, not scorecard evidence: only role-context edits retire the scorecard.
  const contextDirty = Boolean(dirty && brief && version && ((["title", "jd", "responsibilities", "seniority", "location", "employment_type", "work_mode", "min_cgpa", "min_experience_years"] as const).some(key => brief[key] !== editableBrief(version)[key])
    || bandShape(brief.levels) !== bandShape(version.levels ?? [])));
  /** Saves the role brief (with the AI proposal placed in the form, if any); the saved vacancy, or null on failure. */
  async function saveBrief() {
    if (!version) return null;
    return proposalJobId ? saveDraft(version.id, proposalJobId) : run(`/versions/${version.id}`, "PUT", { ...brief!, revision: version.revision });
  }
  /** Before leaving the draft, opening another version or (scope "tab") another section, ask about unsaved changes:
   * save, leave without saving, or keep editing. Steps still to finish (a proposal to apply, a list to approve) lose
   * nothing, so they are only mentioned. Resolves to the vacancy to carry on with (the saved one after saving), or
   * false to stay. */
  async function settleUnsaved(scope: "leave" | "tab" = "leave"): Promise<Vacancy | false> {
    if (!vacancy) return false;
    const briefChanged = scope === "leave" && dirty;
    const edits = Object.values(work).filter(item => item.kind === "edit");
    const pending = scope === "leave" ? Object.values(work).filter(item => item.kind === "pending") : [];
    if (!briefChanged && !edits.length && !pending.length) return vacancy;
    const briefBlocker = missingBriefFields.length ? `Complete ${missingBriefFields.join(", ")} in the role brief.` : !validInputs ? "Fix the role brief fields marked in red." : "";
    const changed: { label: string; blocker?: string; save?: () => Promise<boolean> }[] = [...(briefChanged ? [{ label: "the role brief", blocker: briefBlocker || undefined }] : []), ...edits];
    const blockers = changed.flatMap(item => item.blocker ? [item.blocker] : []);
    const unfinished = pending.length > 0 && <p className="mt-2">Not finished yet: {listed(pending.map(item => item.label))}. That stays as it is, so you can finish it later.</p>;
    if (!changed.length) {
      const answer = await choose({ title: "Leave before finishing?", icon: <CircleAlert />, cancelLabel: "Stay", message: unfinished,
        choices: [{ value: "discard", label: "Leave anyway", variant: "secondary" }] });
      return answer === "discard" ? vacancy : false;
    }
    const answer = await choose({ title: "Save your changes?", icon: <Save />, cancelLabel: "Keep editing", message: <>
      <p>You have unsaved changes to {listed(changed.map(item => item.label))}. {blockers.length ? `To save them, keep editing first. ${blockers.join(" ")} Leaving now loses them.` : "Save them before you go? Changes you don't save are lost."}</p>
      {unfinished}</>,
      choices: [{ value: "discard", label: "Don't save", variant: "secondary" }, ...(blockers.length ? [] : [{ value: "save" as const, label: "Save", variant: "primary" as const }])] });
    if (answer === "discard") { if (briefChanged) setDirty(false); return vacancy; }
    if (answer !== "save") return false;
    let record: Vacancy = vacancy;
    if (briefChanged) { const saved = await saveBrief(); if (!saved) return false; record = saved; }
    for (const item of edits) if (!await item.save?.()) return false;
    return record;
  }
  const approveReady = !dirty && version && !version.approval_errors.length && !locked;
  // AI drafting needs the basics first, so the description it writes matches the levels and years.
  const missingBasics = brief ? [...(([["title", vacancy.is_external ? "Posted title" : "Role title"], ["seniority", "Levels"], ["employment_type", "Employment type"], ["location", "Location"]] as const)
    .filter(([key]) => !brief[key]?.trim()).map(([, label]) => label)), ...(bandErrors.length ? ["the level years"] : [])] : [];
  const descriptionFields = brief && <>
    {/* Remount after a kept draft or a save, so the new text opens in the formatted view. */}
    <FormattedField key={`jd-${version?.revision}-${proposalJobId}-${importedJobId}`} label="Job description" value={brief.jd} rows={14} locked={locked} onChange={jd => change({ jd })} placeholder="The AI draft lands here, or describe the purpose of this role yourself…" />
    <FormattedField key={`duties-${version?.revision}-${proposalJobId}-${importedJobId}`} label="Responsibilities" value={brief.responsibilities} rows={10} locked={locked} onChange={responsibilities => change({ responsibilities })} placeholder="What will this person own and deliver?" />
  </>;

  return <UnsavedWorkContext.Provider value={report}>
    <button onClick={() => void leave()} className={buttonClass({ variant: "ghost", size: "sm", className: "-ml-3" })}><ArrowLeft aria-hidden />All vacancies</button>
    <Reveal className="mt-5 flex flex-wrap items-start justify-between gap-5">
      <div><div className="flex flex-wrap items-center gap-2"><RecordId value={id} /><Badge tone={statusTone[vacancy.status]} dot>{vacancy.status}</Badge>{vacancy.status === "approved" && vacancy.intake_closed_at && <Badge tone="warning" dot>Intake closed</Badge>}{dirty && <Badge tone="warning">Unsaved changes</Badge>}</div><h1 className="mt-3 break-words text-3xl font-semibold tracking-tight">{brief?.title || vacancy.title}</h1><div className="mt-2.5 flex flex-wrap items-center gap-x-2.5 gap-y-1.5 text-sm text-slate-500"><VacancyType vacancy={vacancy} busy={busy} dirty={dirty} onChange={changeType} /><span>{vacancy.approved_version ? `Approved v${vacancy.approved_version} preserved` : "Not yet approved"}</span></div></div>
      <div className="flex flex-wrap gap-2">
        {vacancy.status !== "archived" && !vacancy.draft_id && <button disabled={busy} onClick={() => void run("/drafts", "POST", { source_version_id: version?.id })} className={buttonClass({ variant: "secondary" })}><Copy aria-hidden />{version ? "Create new draft" : "Start configuration"}</button>}
        {locked && vacancy.draft_id && vacancy.status !== "archived" && <button onClick={() => void switchVersion(vacancy.draft_id!)} className={buttonClass({ variant: "secondary" })}>Open current draft</button>}
      </div>
    </Reveal>
    <WorkflowWatcher vacancyId={id} />
    {error && <Alert className="mt-5" action={<button onClick={() => void load()} className="shrink-0 underline">Reload</button>}>{error}</Alert>}
    <div className="mt-7 grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_290px] xl:gap-8">
      <div className="min-w-0">
        <div ref={tabsRef} className="glass mb-6 flex flex-wrap items-center gap-1 rounded-[1.75rem] p-1.5 xl:flex-nowrap xl:rounded-full" role="tablist" aria-label="Vacancy editor">
          {editorTabs.map(([value, label, Icon]) => <button key={value} id={`tab-${value}`} role="tab" aria-controls={`panel-${value}`} aria-selected={tab === value} tabIndex={tab === value ? 0 : -1} onKeyDown={event => {
            const tabs = editorTabs.map(([key]) => key);
            const index = tabs.indexOf(value);
            const next = event.key === "ArrowRight" ? tabs[(index + 1) % tabs.length] : event.key === "ArrowLeft" ? tabs[(index + tabs.length - 1) % tabs.length] : event.key === "Home" ? tabs[0] : event.key === "End" ? tabs[tabs.length - 1] : null;
            if (next) { event.preventDefault(); void goTab(next).then(moved => { if (moved) document.getElementById(`tab-${next}`)?.focus(); }); }
          }} onClick={() => void goTab(value)} className={cn("relative flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full px-4 py-2.5 text-sm font-medium transition-colors", tab === value ? "text-slate-900" : "text-slate-500 hover:text-slate-900")}>{tab === value && <motion.span aria-hidden layoutId="vacancy-tab" transition={{ type: "spring", stiffness: 480, damping: 36 }} className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-black/5 dark:bg-white/10 dark:ring-white/10" />}<Icon aria-hidden className="relative size-4" /><span className="relative">{label}</span></button>)}
        </div>
        {brief ? <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`}>
          <motion.div key={tab} initial={popHidden} animate={popShown} transition={popTransition()}>
          {locked && tab !== "questions" && (tab !== "external" || vacancy.status === "archived") && <Alert tone="info" className="mb-6"><LockKeyhole aria-hidden className="mr-2 inline size-4" />{vacancy.status === "archived" ? "Archived vacancy. Configuration history is read-only." : "Approved snapshot. Create a new draft to make changes."}</Alert>}
          {tab === "brief" && <div className="space-y-6">
          {version && <>
            <ProjectContext vacancyId={id} versionId={version.id} revision={version.revision} locked={locked} onReady={setContextReady}
              onGo={target => target === "scorecard" ? setTab("scorecard") : document.getElementById("description-step")?.scrollIntoView({ behavior: "smooth", block: "start" })}
              onUpdate={shortBrief => { document.getElementById("description-step")?.scrollIntoView({ behavior: "smooth", block: "start" }); descriptionRef.current?.update(shortBrief); }}
              newDraft={vacancy.status === "archived" ? null : vacancy.draft_id ? { label: "Open current draft", onClick: () => void switchVersion(vacancy.draft_id!) }
                : { label: "Create new draft", onClick: () => void run("/drafts", "POST", { source_version_id: version.id }) }} />
          </>}
          <fieldset disabled={locked || busy} className={cn(cardClass, "min-w-0 space-y-6 p-5 sm:p-7")}>
            <div><h2 className="text-lg font-semibold">Define the role</h2><p className="mt-1 text-sm text-slate-500">Fill in the basics, then write the description yourself or let AI draft it from them.</p></div>
            {!locked && version && <JobAdImport key={version.id} vacancyId={id} versionId={version.id} onFill={fillFromAd} />}
            <StepHead n={1} title="Role basics" note="The AI drafts from these exactly as written, including each level's years." />
            {vacancy.is_external ? <div className="grid gap-x-4 gap-y-6 sm:grid-cols-2">
              <Field label="Posted title" hint="As written on JobStreet"><input aria-label="Posted title" required value={brief.title} maxLength={200} onChange={e => change({ title: e.target.value })} placeholder="e.g. Data Analyst ( Junior / Senior )" className={cn(inputClass, "h-11")} /></Field>
              <Field label="Job ad link" hint="Optional" error={adError}><span className="relative block"><input aria-label="Job ad link" type="url" inputMode="url" value={brief.ad_url} maxLength={500} onChange={e => change({ ad_url: e.target.value.trim() })} placeholder="https://my.jobstreet.com/job/…" aria-invalid={Boolean(adError)} className={cn(inputClass, "h-11 pr-11")} />
              {/^https?:\/\/\S+$/.test(brief.ad_url) ? <a href={brief.ad_url} target="_blank" rel="noopener noreferrer" aria-label="Open the job ad in a new tab" className="absolute right-3 top-1/2 grid size-7 -translate-y-1/2 place-items-center rounded-full text-slate-500 hover:bg-brand-50 hover:text-brand-700"><ExternalLink aria-hidden className="size-4" /></a> : <ExternalLink aria-hidden className="pointer-events-none absolute right-4 top-1/2 size-4 -translate-y-1/2 text-slate-300" />}</span></Field>
            </div> : <Field label="Role title"><input aria-label="Role title" required value={brief.title} maxLength={200} onChange={e => change({ title: e.target.value })} className={cn(inputClass, "h-11")} /></Field>}
            <LevelsField brief={brief} onChange={change} />
            <div className="grid gap-x-4 gap-y-6 sm:grid-cols-2">
              <Field label="Employment type"><select aria-label="Employment type" required value={brief.employment_type} onChange={e => change({ employment_type: e.target.value })} className={selectClass}><option value="">Choose type</option>{["full_time", "part_time", "contract", "internship", "temporary"].map(v => <option key={v} value={v}>{v[0].toUpperCase() + v.slice(1).replaceAll("_", " ")}</option>)}</select></Field>
              <Field label="Location"><input aria-label="Location" required value={brief.location} maxLength={200} onChange={e => change({ location: e.target.value })} placeholder="e.g. Kuala Lumpur" className={cn(inputClass, "h-11")} /></Field>
              <Field label="Work mode" hint="Optional"><select aria-label="Work mode" value={brief.work_mode} onChange={e => change({ work_mode: e.target.value })} className={selectClass}><option value="">Choose work mode</option>{WORK_MODES.map(([v, text]) => <option key={v} value={v}>{text}</option>)}</select></Field>
            </div>
            {brief.levels.length > 1 ? <>
              <LevelBands brief={brief} onChange={change} />
              <div className="grid gap-x-4 gap-y-6 sm:grid-cols-2">
                <Field label="Minimum CGPA" hint="Optional · out of 4.00" error={cgpaError}><CgpaInput value={brief.min_cgpa} invalid={Boolean(cgpaError)} onChange={min_cgpa => change({ min_cgpa })} /></Field>
              </div>
            </> : <>
              <div className="grid gap-x-4 gap-y-6 sm:grid-cols-2">
                <Field label="Minimum CGPA" hint="Optional · out of 4.00" error={cgpaError}><CgpaInput value={brief.min_cgpa} invalid={Boolean(cgpaError)} onChange={min_cgpa => change({ min_cgpa })} /></Field>
                <Field label="Minimum years of experience" hint="Optional" error={experienceError}><input aria-label="Minimum years of experience" inputMode="numeric" placeholder="e.g. 2" value={brief.min_experience_years ?? ""} aria-invalid={Boolean(experienceError)} onChange={e => { const digits = e.target.value.replace(/\D/g, "").slice(0, 3); change({ min_experience_years: digits ? Number(digits) : null }); }} className={cn(inputClass, "h-11 tabular-nums")} /></Field>
              </div>
              <SalaryField brief={brief} error={salaryError} onChange={change} />
            </>}
            <div id="description-step" className="scroll-mt-6 border-t border-slate-200/70 pt-6 dark:border-white/10"><StepHead n={2} title="Description" note="Describe the role in a sentence or two and let AI write the job description and responsibilities, or type them yourself." /></div>
            {version ? <DescriptionDrafting ref={descriptionRef} vacancyId={id} version={version} brief={brief} locked={locked} contextReady={contextReady} missingBasics={missingBasics}
              filledJobId={proposalJobId} onKeep={(jobId, fields) => { change(fields); setProposalJobId(jobId); }}>{descriptionFields}</DescriptionDrafting> : descriptionFields}
            <div className="flex flex-col gap-4 border-t border-slate-200 pt-6 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-xs leading-5 text-slate-500">{brief.levels.length > 1 ? "Every level shares this description. Each level gets its own scorecard, and each resume is scored against the level its years of experience fall in." : "Pick two or more levels when one ad covers several, such as Junior and Senior."}{!locked && bandErrors.length > 0 && <span className="mt-2 block" role="status">Fix the level ranges: {bandErrors.join(" ")}</span>}{!locked && missingBriefFields.length > 0 && <span className="mt-2 block" role="status">Complete before saving: {missingBriefFields.join(", ")}.</span>}{!locked && !dirty && missingBriefFields.length === 0 && <span className="mt-2 block" role="status">All changes are saved. Edit any field to save again.</span>}</p>
              {!locked && version && <button type="button" disabled={busy || !validInputs || !dirty} onClick={() => void saveBrief()} className={buttonClass({ className: "shrink-0 self-end sm:self-auto" })}>{busy ? <Spinner /> : dirty || missingBriefFields.length ? <Save aria-hidden /> : <Check aria-hidden />}{dirty || missingBriefFields.length ? "Save role brief" : "Role brief saved"}</button>}
            </div>
            {followUp && followUp.versionId === version?.id && (followUp.status === "started"
              ? <Alert tone="success" action={<button type="button" onClick={() => setTab("scorecard")} className="shrink-0 underline">Open Scorecard</button>}>Role brief saved. The scorecard is regenerating from the new description; review and apply it on the Scorecard tab.</Alert>
              : <Alert tone="warning" action={<button type="button" onClick={() => setTab("scorecard")} className="shrink-0 underline">Open Scorecard</button>}>Role brief saved, but the scorecard couldn&apos;t regenerate{followUp.detail ? `: ${followUp.detail}` : ""}. Regenerate it on the Scorecard tab.</Alert>)}
          </fieldset>
          {version && <SalaryResearchPanel key={`salary-${version.id}`} vacancyId={id} version={version} dirty={dirty} onApplied={record => accept(record, version.id)} />}
          </div>}

          {tab === "external" && vacancy.is_external && <ExternalScreening key={vacancy.intake_closed_at ?? "open"} vacancyId={id}
            approved={vacancy.status === "approved" && vacancy.approved_version_id != null} initiallyClosed={Boolean(vacancy.intake_closed_at)} />}
          {tab === "interview" && <InterviewPanel vacancyId={id} bankLink />}
          {tab === "scorecard" && <div className="space-y-3">
            {version && <>
              <div className={cn(cardClass, "p-5 sm:p-7")}><ScorecardGenerator key={version.id} vacancyId={id} version={version} dirty={dirty} locked={locked} onApplied={record => accept(record, version.id)} /></div>
            </>}
          </div>}
          {tab === "questions" && (version?.status === "approved" ? <QuestionnairePanel key={version.id} vacancyId={id} configurationId={version.id} /> : <Alert tone="info">Approve the vacancy configuration before generating mandatory-rule questions.</Alert>)}
          {tab === "preview" && <VacancyPreview brief={brief} version={version} dirty={dirty} />}
        </motion.div>
        </section> : <div className={cn(cardClass, "p-8 text-center text-sm text-slate-500")}>No active configuration. Start a new draft to continue.</div>}
      </div>
      <aside className="space-y-4 lg:sticky lg:top-6">
        {(() => {
          const briefState: Status = dirty || version?.role_brief_errors.length ? "attention" : version ? "done" : "pending";
          const scoreState: Status = dirty ? "attention" : version?.scorecard_state === "ready" ? "done" : version?.scorecard_state === "needs_review" ? "attention" : "pending";
          const [mandatoryState, mandatoryDetail] = stepStatus(readiness.mandatoryState, "publish", readiness.mandatory);
          const [interviewState, interviewDetail] = competenciesStatus(readiness.interviewState, readiness.interview);
          // External vacancies have no mandatory questions, so that step is neither listed nor counted.
          const steps = vacancy.is_external ? [briefState, scoreState, interviewState] : [briefState, scoreState, mandatoryState, interviewState];
          const doneCount = steps.filter(state => state === "done").length;
          const weight = Math.min(100, Number(version?.weight_total ?? 0));
          return <section className={cn(cardClass, "overflow-hidden")}>
            <div className="border-b border-slate-200/70 px-5 pb-4 pt-5">
              <div className="flex items-center justify-between gap-3">
                <h2 className="flex items-center gap-2.5 text-sm font-semibold tracking-tight"><InkIcon icon={ClipboardList} />Vacancy readiness</h2>
                <span className="text-xs font-medium tabular-nums text-slate-500"><span className="text-slate-900">{doneCount}</span> of {steps.length} ready</span>
              </div>
              <div aria-hidden className={cn("mt-3.5 grid gap-1.5", steps.length === 3 ? "grid-cols-3" : "grid-cols-4")}>{steps.map((state, index) => <span key={index} className={cn("h-1 rounded-full transition-colors duration-500", state === "done" ? "bg-emerald-500" : state === "attention" ? "bg-amber-400" : "bg-slate-200")} />)}</div>
            </div>
            <ol className="px-5 pt-4">
              <ReadinessItem icon={FileText} title="Role brief" state={briefState} live detail={dirty ? "Unsaved changes" : version?.role_brief_errors.length ? "Fill in the required fields and save" : "Saved and complete"} />
              <ReadinessItem icon={ClipboardCheck} title="Scorecard" state={scoreState} detail={dirty ? "Save role changes before review" : version?.scorecard_state === "ready" ? "Ready for review" : version?.scorecard_state === "needs_review" ? "Saved scorecard needs validation" : "Awaiting AI generation"}>
                {!dirty && version?.scorecard_state === "ready" && <div className="mt-2.5">
                  <div className="flex items-center justify-between text-[12px] text-slate-500"><span>Weight allocated</span><span className="font-medium tabular-nums text-slate-700">{Number(version.weight_total)}%</span></div>
                  <div aria-hidden className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-slate-100"><div className="h-full rounded-full bg-[linear-gradient(90deg,#8b5cf6,#6366f1)] transition-[width] duration-700" style={{ width: `${weight}%` }} /></div>
                </div>}
              </ReadinessItem>
              {!vacancy.is_external && <ReadinessItem icon={ClipboardList} title="Mandatory questions" state={mandatoryState} live detail={mandatoryDetail} />}
              <ReadinessItem icon={MessagesSquare} title="Behavioural competencies" state={interviewState} live last detail={interviewDetail} />
            </ol>
            <div className="px-5 pb-5">
              {contextDirty && version?.criteria.length ? <p className="mt-4 text-xs leading-5 text-amber-700">Changing role details will retire this draft’s scorecard and require regeneration. Approved versions remain unchanged.</p> : null}
              {!dirty && version && version.scorecard_state === "awaiting_generation" && <p className="mt-4 rounded-xl bg-slate-50 p-3 text-xs leading-5 text-slate-500">{version.role_brief_errors.length ? "Complete the role brief and save it. The scorecard is prepared automatically once the brief is complete." : "Role brief saved. The scorecard is prepared automatically; review the proposal in the Scorecard tab. No manual weight or anchor entry is required."}</p>}
              {!dirty && version && version.scorecard_state !== "awaiting_generation" && version.approval_errors.length > 0 && <ul className="mt-4 space-y-2">{version.approval_errors.map(e => <li key={e} className="flex gap-2 text-xs leading-5 text-slate-500"><ChevronRight aria-hidden className="mt-0.5 size-3 shrink-0 text-amber-500" />{e}</li>)}</ul>}
              {!locked && version?.scorecard_state === "awaiting_generation" && <p className="mt-3 text-xs leading-5 text-slate-500">Approval unlocks after a complete scorecard is available and validated.</p>}
              {!locked && <p className="mt-4 text-xs leading-5 text-slate-500">HR or the hiring manager who created it can approve the completed configuration.{vacancy.intake_closed_at
                ? " Intake will stay closed after approval."
                : !vacancy.is_external && " Candidates can apply once its mandatory questions are published, or straight after approval if it has none."}</p>}
              {!locked && version ? <button disabled={busy || !approveReady} onClick={() => void approveVersion(`This snapshot will become immutable. Future changes require a new draft. Approval does not run screening.${vacancy.intake_closed_at ? " Intake will stay closed after approval." : version.mandatory_rules.length && !vacancy.is_external
                ? vacancy.approved_version_id
                  ? " Candidates will stop seeing this vacancy until the mandatory questions for this version are published."
                  : " Candidates can see and apply once its mandatory questions are published."
                : ""}`)} className={buttonClass({ className: "mt-4 w-full" })}><ShieldCheck aria-hidden />Approve version</button> :
                locked && <p className="mt-1 flex items-center gap-2.5 rounded-xl bg-emerald-50 px-3 py-2.5 text-xs leading-5 text-emerald-800 ring-1 ring-inset ring-emerald-200/70"><LockKeyhole aria-hidden className="size-3.5 shrink-0" />{vacancy.status === "archived" ? "Archived · read-only" : vacancy.intake_closed_at ? "Approved · intake closed" : vacancy.is_external ? "Approved · external screening only" : readiness.mandatoryState === "done" || readiness.mandatoryState === "not_required" ? "Approved · open to candidates" : readiness.mandatoryState === "locked" ? "Approved · locked" : "Approved. Candidates can apply once the mandatory questions are published."}</p>}
            </div>
          </section>;
        })()}

        <section className={cn(cardClass, "p-5")}>
          <h2 className="flex items-center gap-2.5 text-sm font-semibold tracking-tight"><InkIcon icon={History} />Version history</h2>
          <ol className="mt-4 space-y-1.5">
            {vacancy.versions?.map(v => { const active = versionId === v.id; const approved = v.status === "approved"; return <li key={v.id}>
              <button disabled={busy} onClick={() => void switchVersion(v.id)} aria-current={active ? "true" : undefined}
                className={cn("group flex w-full items-center gap-3 rounded-xl border px-3 py-2.5 text-left transition", active ? "border-brand-200 bg-brand-50/70 shadow-[0_8px_20px_-14px_var(--color-accent-glow)]" : "border-transparent hover:border-slate-200 hover:bg-slate-50")}>
                <span aria-hidden className={cn("grid size-8 shrink-0 place-items-center rounded-full text-[12px] font-semibold tabular-nums ring-1 ring-inset", active ? "bg-[linear-gradient(155deg,#2e2640,#17121f)] text-white ring-white/10" : "bg-white text-slate-500 ring-slate-200 dark:bg-white/5")}>v{v.version}</span>
                <span className="min-w-0 flex-1"><span className="block text-sm font-medium text-slate-900">Version {v.version}</span>
                  <span className={cn("mt-0.5 inline-flex items-center gap-1 text-[12px] font-medium", approved ? "text-emerald-700" : "text-slate-500")}>{approved ? <><Check aria-hidden className="size-3" />Approved</> : <><Pencil aria-hidden className="size-3" />Draft</>}</span></span>
                {active ? <span className="inline-flex items-center gap-1 rounded-full bg-white px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wider text-brand-700 ring-1 ring-inset ring-brand-200 dark:bg-white/10"><Eye aria-hidden className="size-3" />Viewing</span>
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
          {vacancy.status !== "archived" && !locked && version && <SideAction icon={Trash2} label="Discard draft" hint="Approved history is kept" tone="danger" disabled={busy} onClick={async () => {
            const only = !vacancy.approved_version_id && (vacancy.versions?.length ?? 0) <= 1;
            if (!await confirm(only
              ? { title: "Discard this vacancy?", message: "This vacancy has never been approved, so discarding its only draft removes the vacancy from your workspace and the candidate portal. Administrators can still see it under archived vacancies.", confirmLabel: "Discard vacancy", tone: "danger" }
              : { title: "Discard this draft?", message: "The draft is removed. Approved versions stay as they are.", confirmLabel: "Discard draft", tone: "danger" })) return;
            setBusy(true); setError("");
            try {
              const record = await request<Vacancy>(`${base}/${id}/versions/${version.id}`, "DELETE", { revision: version.revision });
              if (record.discarded) onBack(); else accept(record);
            } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
          }} />}
          {vacancy.status === "approved" && <SideAction icon={vacancy.intake_closed_at ? PlayCircle : PauseCircle}
            label={vacancy.intake_closed_at ? "Reopen intake" : "Close intake"}
            hint={vacancy.intake_closed_at ? "Resume accepting submissions" : vacancy.is_external ? "Stop new resume uploads" : "Stop new applications"}
            disabled={busy} onClick={() => void changeIntake(!vacancy.intake_closed_at)} />}
          {vacancy.status !== "archived" && <SideAction icon={Archive} label="Archive vacancy" hint="Make this vacancy read-only" tone="danger" disabled={busy} onClick={async () => { if (await confirm({ title: "Archive this vacancy?", message: archiveMessage(vacancy.open_applications ?? 0), confirmLabel: "Archive vacancy", tone: "danger" })) void run("/archive", "POST"); }} />}
          <SideAction icon={ArrowLeft} label="Recruitment workspace" hint="Back to your vacancies" href="/staff" />
        </nav>
      </aside>
    </div>
    <AnimatePresence>{docked && <DockedTabs external={Boolean(vacancy?.is_external)} key="dock" tab={tab} onSelect={value => void goTab(value).then(moved => { if (moved) jumpTo(value); })} onTop={() => jumpTo(null)} />}</AnimatePresence>
    {!vacancy.is_external && !vacancy.intake_closed_at && <VacancyReadyAcknowledgement vacancyId={id} versionId={approvedId} version={version?.version} title={brief?.title || vacancy.title}
      readiness={readiness} onPreview={() => jumpTo("preview")} />}
    {confirmation}
    {choice}
  </UnsavedWorkContext.Provider>;
}

/** Returned when an "Update description and scorecard" draft is saved: the scorecard regeneration it started. */
type FollowUp = { status: "started" | "failed"; job_id?: number; detail?: string };
const EDITOR_TABS = [["brief", "Role brief", FileText], ["scorecard", "Scorecard", SlidersHorizontal], ["preview", "Preview", Eye], ["questions", "Mandatory questions", ClipboardList], ["interview", "Interview", MessagesSquare], ["external", "External screening", FileText]] as const;
/** Role details on a list card, mirroring the candidate vacancy card; missing values are simply omitted. */
function CardDetails({ details: d }: { details: VacancyDetails }) {
  const salary = formatSalary(d);
  const items: [LucideIcon, string][] = [
    [MapPin, d.location],
    [BriefcaseBusiness, d.employment_type.replaceAll("_", " ")],
    [Laptop, workModeLabel(d.work_mode)],
    [Wallet, salary],
    [GraduationCap, d.min_cgpa != null ? `Min. CGPA ${formatCgpa(d.min_cgpa)}` : ""],
    [Hourglass, d.levels?.length ? d.levels.map(band => `${levelLabel(band.level)} ${levelRange(band).toLowerCase()}`).join(" · ")
      : d.min_experience_years != null ? (d.min_experience_years === 0 ? "No minimum experience" : `${formatExperience(d.min_experience_years)} experience`) : ""],
  ];
  const shown = items.filter(([, text]) => text);
  return <>
    {shown.length > 0 && <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2 text-xs text-slate-600">{shown.map(([Icon, text]) => <span key={text} className="inline-flex items-center gap-1.5"><Icon aria-hidden className="size-3.5 shrink-0 text-slate-500" /><span className="first-letter:uppercase">{text}</span></span>)}</div>}
    {d.jd.trim() && <p className="mt-4 line-clamp-3 text-sm leading-6 text-slate-500">{plainText(d.jd)}</p>}
  </>;
}

type EditorTab = (typeof EDITOR_TABS)[number][0];
/** Bottom edge of the sticky app header; it wraps to two rows on narrower screens. */
const headerOffset = () => Math.round(document.querySelector("header")?.getBoundingClientRect().bottom ?? 80);
/** The docked rail's width with its border, and the room it keeps on each side in the gutter. */
const RAIL_WIDTH = 56, RAIL_ROOM = 8;

/** Where the docked tabs go, as "side:<left px>" or "bottom:<centre px>". The side rail sits in the gap between the staff
 * sidebar and the page content when it fits there (wide screens); otherwise the tabs dock to the bottom, centred under
 * the content rather than the window, so the sidebar never covers them. */
function railSpot() {
  const aside = document.querySelector<HTMLElement>('aside[aria-label="Workspace"]');
  const sidebar = aside && aside.offsetParent !== null ? aside.getBoundingClientRect().right : 0;
  const main = document.getElementById("main");
  if (!main) return `bottom:${Math.round(window.innerWidth / 2)}`;
  const box = main.getBoundingClientRect(), style = getComputedStyle(main);
  const left = box.left + (parseFloat(style.paddingLeft) || 0), right = box.right - (parseFloat(style.paddingRight) || 0);
  const gutter = left - sidebar;
  return gutter >= RAIL_WIDTH + 2 * RAIL_ROOM ? `side:${Math.round(sidebar + (gutter - RAIL_WIDTH) / 2)}` : `bottom:${Math.round((left + right) / 2)}`;
}

function useRailSpot() {
  return useSyncExternalStore(change => {
    // The sidebar collapsing or expanding resizes the page, so watch both as well as the window.
    const observer = new ResizeObserver(change);
    for (const node of [document.getElementById("main"), document.querySelector('aside[aria-label="Workspace"]')]) if (node) observer.observe(node);
    window.addEventListener("resize", change);
    return () => { observer.disconnect(); window.removeEventListener("resize", change); };
  }, railSpot, () => "bottom:0");
}

/** Section tabs docked to the left gutter (or the bottom edge on narrower screens) once the tab bar scrolls away. */
function DockedTabs({ tab, onSelect, onTop, external = false }: { external?: boolean; tab: EditorTab; onSelect: (value: EditorTab) => void; onTop: () => void }) {
  const [where, at] = useRailSpot().split(":");
  const wide = where === "side";
  const reduce = useReducedMotion();
  const offset = (distance: number) => reduce ? {} : wide ? { x: -distance } : { y: distance };
  const rail: Variants = {
    hidden: { opacity: 0, scale: reduce ? 1 : 0.94, filter: reduce ? "blur(0px)" : "blur(8px)", ...offset(28), transition: { duration: 0.2, ease: [0.4, 0, 1, 1] } },
    shown: { opacity: 1, scale: 1, filter: "blur(0px)", x: 0, y: 0, transition: reduce ? { duration: 0.15 } : { type: "spring", stiffness: 380, damping: 30, staggerChildren: 0.045, delayChildren: 0.08 } },
  };
  const item: Variants = {
    hidden: { opacity: 0, ...offset(10) },
    shown: { opacity: 1, x: 0, y: 0, transition: { type: "spring", stiffness: 520, damping: 34 } },
  };
  const tip = cn("pointer-events-none absolute z-10 whitespace-nowrap rounded-lg bg-[#141417] px-2.5 py-1.5 text-xs font-medium text-white opacity-0 shadow-[0_10px_24px_-10px_rgb(0_0_0/0.55)] ring-1 ring-white/10 transition duration-150 group-hover:opacity-100 group-focus-visible:opacity-100",
    wide ? "left-full top-1/2 ml-3 -translate-x-1 -translate-y-1/2 group-hover:translate-x-0 group-focus-visible:translate-x-0" : "bottom-full left-1/2 mb-3 -translate-x-1/2 translate-y-1 group-hover:translate-y-0 group-focus-visible:translate-y-0");
  const button = "group relative grid size-10 shrink-0 place-items-center rounded-full outline-none transition-colors focus-visible:ring-2 focus-visible:ring-brand-400/60";
  return <motion.div initial="hidden" animate="shown" exit="hidden" variants={rail}
    // Bottom: a zero-width box at the content's centre; justify-center centres the wider pill on it.
    className={cn("pointer-events-none fixed z-30 flex", wide ? "inset-y-0 items-center" : "bottom-5 w-0 justify-center")}
    style={{ left: Number(at) || undefined }}>
    <nav aria-label="Vacancy sections" className={cn("pointer-events-auto relative flex shrink-0 gap-1 rounded-full border border-slate-200 bg-white p-1.5 shadow-md dark:border-white/10 dark:bg-[#2f2f2f] dark:shadow-[0_10px_30px_-12px_rgb(0_0_0/0.8)]", wide ? "flex-col" : "flex-row")}>
      {EDITOR_TABS.filter(([key]) => external ? key !== "questions" : key !== "external").map(([value, label, Icon]) => {
        const active = tab === value;
        return <motion.button key={value} type="button" variants={item} onClick={() => onSelect(value)} aria-label={label} aria-current={active ? "page" : undefined}
          className={cn(button, active ? "text-white dark:text-[#111114]" : "text-slate-500 hover:bg-slate-100 hover:text-slate-900 dark:text-white/75 dark:hover:bg-white/10 dark:hover:text-white")}>
          {active && <motion.span aria-hidden layoutId="vacancy-rail-active" transition={{ type: "spring", stiffness: 480, damping: 36 }} className="btn-ink absolute inset-0 rounded-full shadow-[0_8px_18px_-8px_rgb(0_0_0/0.6)] ring-1 ring-white/10 dark:bg-white dark:[background-image:none] dark:shadow-[0_8px_20px_-8px_rgb(255_255_255/0.35)]" />}
          <Icon aria-hidden className="relative size-[18px] transition-transform duration-300 group-hover:scale-110" />
          <span aria-hidden className={tip}>{label}</span>
        </motion.button>;
      })}
      <motion.span aria-hidden variants={item} className={cn("shrink-0 self-center bg-slate-200 dark:bg-white/15", wide ? "my-0.5 h-px w-5" : "mx-0.5 h-5 w-px")} />
      <motion.button type="button" variants={item} onClick={onTop} aria-label="Back to top" className={cn(button, "text-slate-400 hover:bg-slate-100 hover:text-slate-900 dark:text-white/55 dark:hover:bg-white/10 dark:hover:text-white")}>
        <ArrowUp aria-hidden className="relative size-[18px] transition-transform group-hover:-translate-y-0.5" />
        <span aria-hidden className={tip}>Back to top</span>
      </motion.button>
    </nav>
  </motion.div>;
}


/** The candidate-facing role summary plus the saved scorecard; the admin overview shows the scorecard in its own tab. */
export function VacancyPreview({ brief, version, dirty = false, scorecard = true }: { brief: Brief; version?: Configuration; dirty?: boolean; scorecard?: boolean }) {
  return <div className={cn(cardClass, "space-y-6 p-5 sm:p-7")}>
    <div><Badge tone="brand">{dirty ? "Unsaved preview" : `Version ${version?.version}`}</Badge><h2 className="mt-4 text-2xl font-semibold">{brief.title}</h2><div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-2 text-sm"><span className="inline-flex items-center gap-1.5 text-slate-500"><MapPin aria-hidden className="size-4" />{brief.location || "Location needed"}</span><span aria-hidden className="hidden h-4 w-px bg-slate-200 sm:block" /><ul aria-label="Role details" className="flex flex-wrap gap-2"><MetaChip icon={TrendingUp} label={brief.levels.length > 1 ? "Levels" : "Level"} value={levelsTitle(brief)} missing="Level needed" /><MetaChip icon={BriefcaseBusiness} label="Type" value={brief.employment_type.replaceAll("_", " ")} missing="Type needed" />{brief.min_cgpa != null && <MetaChip icon={GraduationCap} label="Min. CGPA" value={formatCgpa(brief.min_cgpa)} missing="" plain />}{brief.levels.length < 2 && brief.min_experience_years != null && <MetaChip icon={Hourglass} label="Experience" value={formatExperience(brief.min_experience_years)} missing="" plain />}{brief.work_mode && <MetaChip icon={Building2} label="Work mode" value={workModeLabel(brief.work_mode)} missing="" />}{formatSalary(brief) && <MetaChip icon={Wallet} label="Salary" value={formatSalary(brief)} missing="" plain />}</ul></div></div>
    {brief.levels.length > 1 && <section aria-label="Levels"><h3 className="text-sm font-semibold">Levels</h3>
      <ul className="mt-2 grid gap-2 sm:grid-cols-2">{brief.levels.map(band => { const pay = formatSalary({ ...brief, salary_min: band.salary_min, salary_max: band.salary_max });
        return <li key={band.level} className="rounded-2xl bg-white/60 px-4 py-3 ring-1 ring-inset ring-slate-200/70 dark:bg-white/[0.04] dark:ring-white/10">
          <p className="text-sm font-medium text-slate-900">{levelLabel(band.level)}</p>
          <p className="mt-0.5 text-xs text-slate-500">Experience: {levelRange(band).toLowerCase()}{pay && <><br />{pay}</>}</p>
        </li>; })}</ul></section>}
    {([ ["Job description", brief.jd], ["Responsibilities", brief.responsibilities] ] as const).map(([title, value]) => <section key={title}><h3 className="text-sm font-semibold">{title}</h3><JdText text={value} className="mt-2" empty={<p className="mt-2 text-sm text-slate-500">Not yet provided</p>} /></section>)}
    {scorecard && <div className="border-t border-slate-200/70 pt-6"><ScorecardReview version={version} dirty={dirty} /></div>}
  </div>;
}

/** Form field: one fixed-height label row so every title sits the same distance from its control. */
/** Job description and responsibilities: formatted (headings, bold, tech stack chips) whenever there is text,
 *  and a plain text box while editing. The saved text stays plain, with **bold** marks. */
function FormattedField({ label, value, rows, locked, placeholder, onChange }: { label: string; value: string; rows: number; locked: boolean; placeholder: string; onChange: (value: string) => void }) {
  const [editing, setEditing] = useState(!value.trim());
  const id = useId();
  const editor = editing && !locked;
  return <div className="min-w-0">
    <div className="flex h-5 items-center justify-between gap-3 text-sm font-medium text-slate-700">
      <label htmlFor={id}>{label}</label>
      {!locked && value.trim() && <div role="group" aria-label={`${label} view`} className="inline-flex rounded-full bg-slate-100/80 p-0.5 ring-1 ring-inset ring-slate-200/70 dark:bg-white/5 dark:ring-white/10">
        {([[false, "Formatted", Eye], [true, "Plain text", Type]] as const).map(([plain, name, Icon]) =>
          <button key={name} type="button" aria-pressed={editor === plain} onClick={() => setEditing(plain)}
            className={cn("inline-flex h-6 items-center gap-1.5 rounded-full px-2.5 text-xs font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400",
              editor === plain ? "bg-white text-slate-900 shadow-sm dark:bg-white/15 dark:text-white" : "text-slate-500 hover:text-slate-800")}>
            <Icon aria-hidden className="size-3" />{name}</button>)}
      </div>}
    </div>
    <div className="mt-2">{editor
      ? <textarea id={id} required value={value} maxLength={20000} rows={rows} autoFocus={Boolean(value.trim())} onChange={e => onChange(e.target.value)} placeholder={placeholder} className={textareaClass} />
      : <div id={id} role="region" aria-label={label} className={cn(textareaClass, "max-h-[40rem] overflow-y-auto py-3.5")}><JdText text={value} empty={<p className="text-sm text-slate-400">Not yet provided</p>} /></div>}
    </div>
  </div>;
}

/** Numbered step inside the role card: basics come first, then the description drafted from them. */
function StepHead({ n, title, note }: { n: number; title: string; note: string }) {
  return <div className="flex items-start gap-3">
    <span aria-hidden className="mt-0.5 grid size-7 shrink-0 place-items-center rounded-full bg-[#1c171d] text-xs font-semibold text-white dark:bg-white dark:text-[#1c171d]">{n}</span>
    <div><h3 className="text-base font-semibold"><span className="sr-only">Step {n}: </span>{title}</h3><p className="mt-0.5 text-sm leading-6 text-slate-500">{note}</p></div>
  </div>;
}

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

/** Level ranges without pay: pay is advertised information and never retires a scorecard. */
function bandShape(levels: LevelBand[]) {
  return JSON.stringify(levels.map(({ level, min_years, max_years }) => [level, min_years, max_years]));
}

/** Each level after the first starts where the previous one ends, so the ranges can never leave a gap. */
function chain(levels: LevelBand[]) {
  return levels.map((band, index) => index === 0 ? band : { ...band, min_years: levels[index - 1].max_years ?? 0 });
}

const levelPill = (on: boolean) => cn("inline-flex h-10 items-center gap-1.5 rounded-full px-4 text-sm font-medium ring-1 transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400",
  on ? "bg-[#1c171d] text-white ring-[#1c171d] dark:bg-white dark:text-[#1c171d] dark:ring-white" : "bg-white/70 text-slate-600 ring-slate-200 hover:ring-brand-300 dark:bg-white/5 dark:text-white/70 dark:ring-white/10");

/** The levels one ad hires for. One level keeps the classic fields; two or more get their own ranges and scorecards. */
function LevelsField({ brief, onChange }: { brief: Brief; onChange: (values: Partial<Brief>) => void }) {
  const chosen: string[] = brief.levels.length ? brief.levels.map(band => band.level) : brief.seniority ? [brief.seniority] : [];
  function toggle(level: Level) {
    const next = LEVELS.filter(item => item === level ? !chosen.includes(item) : chosen.includes(item));
    if (next.length < 2) {
      const kept = brief.levels.find(band => band.level === next[0]);
      onChange({ seniority: next[0] ?? "", levels: [], ...(kept ? { min_experience_years: kept.min_years || null, salary_min: kept.salary_min, salary_max: kept.salary_max } : {}) });
      return;
    }
    const known = new Map(brief.levels.map(band => [band.level, band]));
    // Moving from one level to several: that level keeps the single-level minimum years and pay.
    if (!brief.levels.length && brief.seniority) known.set(brief.seniority as Level, { level: brief.seniority as Level, min_years: brief.min_experience_years ?? 0, max_years: null, salary_min: brief.salary_min, salary_max: brief.salary_max });
    const bands = next.map(item => ({ level: item, min_years: 0, max_years: null, salary_min: null, salary_max: null, ...known.get(item) }));
    onChange({ seniority: next[0], levels: chain(bands) });
  }
  const legacy = brief.seniority && !brief.levels.length && !LEVELS.includes(brief.seniority as Level);
  return <div role="group" aria-labelledby="levels-label">
    <span className="flex min-h-5 flex-wrap items-baseline justify-between gap-x-3 text-sm font-medium text-slate-700"><span id="levels-label">Levels hiring for</span><span className="text-xs font-normal text-slate-400">Pick more than one when the ad covers several levels</span></span>
    <div className="mt-2.5 flex flex-wrap gap-2">{LEVELS.map(level => { const on = chosen.includes(level);
      return <button key={level} type="button" aria-pressed={on} onClick={() => toggle(level)} className={levelPill(on)}>{on && <Check aria-hidden className="size-3.5" />}{levelLabel(level)}</button>; })}</div>
    {legacy && <p className="mt-2 text-xs text-amber-700 dark:text-[#fcd34d]">This draft uses the retired level &ldquo;{levelLabel(brief.seniority)}&rdquo;. Pick one of the levels above.</p>}
  </div>;
}

/** Years and pay per level. HR types where each level ends; the next level starts there. */
function LevelBands({ brief, onChange }: { brief: Brief; onChange: (values: Partial<Brief>) => void }) {
  const levels = brief.levels;
  const set = (index: number, values: Partial<LevelBand>) => onChange({ levels: chain(levels.map((band, i) => i === index ? { ...band, ...values } : band)) });
  const years = (value: string) => { const digits = value.replace(/\D/g, "").slice(0, 2); return digits ? Number(digits) : null; };
  const amount = (value: string) => { const digits = value.replace(/\D/g, ""); return digits ? Math.min(Number(digits), 1_000_000_000) : null; };
  const shown = (value: number | null) => value == null ? "" : value.toLocaleString("en-US");
  const field = cn(inputClass, "h-10 px-2 text-center tabular-nums");
  return <div role="group" aria-labelledby="bands-label">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <span className="text-sm font-medium text-slate-700"><span id="bands-label">Experience and pay by level</span><span className="ml-2 text-xs font-normal text-slate-400">Pay is optional</span></span>
      <span className="flex gap-2">
        <select aria-label="Salary currency" value={brief.salary_currency} onChange={e => onChange({ salary_currency: e.target.value })} style={{ width: "6.75rem", fontSize: "0.875rem", paddingRight: "2.5rem", minHeight: 0, backgroundPosition: "right 0.9rem center", backgroundSize: "1rem" }} className={cn(inputClass, "h-10")}>{SALARY_CURRENCIES.map(code => <option key={code} value={code}>{code}</option>)}</select>
        <select aria-label="Salary period" value={brief.salary_period} onChange={e => onChange({ salary_period: e.target.value })} style={{ width: "8.75rem", fontSize: "0.875rem", paddingRight: "2.5rem", minHeight: 0, backgroundPosition: "right 0.9rem center", backgroundSize: "1rem" }} className={cn(inputClass, "h-10")}><option value="month">per month</option><option value="year">per year</option></select>
      </span>
    </div>
    <div className={cn("mt-2.5 grid gap-3", levels.length === 2 ? "md:grid-cols-2" : "md:grid-cols-2 xl:grid-cols-3")}>{levels.map((band, index) => {
      const name = levelLabel(band.level), last = index === levels.length - 1, linked = index > 0;
      const startKnown = !linked || levels[index - 1].max_years != null;
      const problem = !last && band.max_years == null ? `Fill in where ${name} ends.` : band.max_years != null && band.max_years <= band.min_years ? `${name} must end above ${band.min_years} years.` : "";
      const payProblem = band.salary_min != null && band.salary_max != null && band.salary_min > band.salary_max ? "Minimum pay cannot exceed the maximum." : "";
      return <div key={band.level} className="rounded-2xl bg-white/70 p-4 ring-1 ring-slate-200/80 dark:bg-white/[0.04] dark:ring-white/10">
        <span className="inline-flex items-center gap-2 text-sm font-semibold text-slate-900"><span aria-hidden className="grid size-7 place-items-center rounded-full bg-brand-50 text-brand-700 ring-1 ring-brand-100 dark:bg-brand-500/15 dark:text-[#ddd3ff] dark:ring-brand-400/20"><Layers className="size-3.5" /></span>{name}</span>
        <div className="mt-3 grid gap-3">
          <div>
            <span className="flex items-baseline justify-between gap-2 text-xs font-medium text-slate-600">Years of experience{linked && <span className="font-normal text-slate-400">Starts where {levelLabel(levels[index - 1].level)} ends</span>}</span>
            <div className="mt-1.5 grid grid-cols-[1fr_auto_1fr] items-center gap-1.5">
              <input aria-label={`${name} from (years)`} inputMode="numeric" readOnly={linked} value={startKnown ? band.min_years : ""} placeholder={linked ? "–" : "0"}
                onChange={e => set(index, { min_years: years(e.target.value) ?? 0 })} className={cn(field, linked && "cursor-default bg-slate-100/80 text-slate-500 dark:bg-white/[0.03] dark:text-white/50")} />
              <span className="text-xs text-slate-400">to</span>
              <input aria-label={`${name} to (years)`} inputMode="numeric" required={!last} aria-invalid={Boolean(problem)} value={band.max_years ?? ""} placeholder={last ? "And above" : "Required"}
                onChange={e => set(index, { max_years: years(e.target.value) })} className={cn(field, problem && "ring-2 ring-rose-300 dark:ring-rose-400/50")} />
            </div>
            {problem ? <p role="alert" className="mt-1.5 flex items-center gap-1.5 text-xs text-rose-700 dark:text-rose-300"><CircleAlert aria-hidden className="size-3.5 shrink-0" />{problem}</p>
              : <p className="mt-1.5 text-xs text-slate-500">{startKnown ? levelRange(band) : `Fill in ${levelLabel(levels[index - 1].level)} first`}</p>}
          </div>
          <div>
            <span className="text-xs font-medium text-slate-600">{brief.salary_currency} {brief.salary_period === "year" ? "per year" : "per month"}</span>
            <div className="mt-1.5 grid grid-cols-[1fr_auto_1fr] items-center gap-1.5">
              <input aria-label={`${name} minimum pay`} inputMode="numeric" placeholder="Minimum" value={shown(band.salary_min)} aria-invalid={Boolean(payProblem)} onChange={e => set(index, { salary_min: amount(e.target.value) })} className={field} />
              <span className="text-xs text-slate-400">–</span>
              <input aria-label={`${name} maximum pay`} inputMode="numeric" placeholder="Maximum" value={shown(band.salary_max)} aria-invalid={Boolean(payProblem)} onChange={e => set(index, { salary_max: amount(e.target.value) })} className={field} />
            </div>
            {payProblem && <p role="alert" className="mt-1.5 text-xs text-rose-700 dark:text-rose-300">{payProblem}</p>}
          </div>
        </div>
      </div>; })}</div>
    <p className="mt-3 flex gap-2 text-xs leading-5 text-slate-500"><Info aria-hidden className="mt-0.5 size-3.5 shrink-0 text-brand-600" />Years count full-time, part-time and contract jobs, with overlapping jobs counted once. Internships and project work are not counted. Staff can still change a candidate&rsquo;s level on their review.</p>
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

type Status = "done" | "attention" | "pending";

/** Card status and detail line for the post-approval question steps. */
function stepStatus(state: StepState, verb: "publish" | "save", count: number | null): [Status, string] {
  const questions = (n: number | null) => n ? ` · ${n} question${n === 1 ? "" : "s"}` : "";
  switch (state) {
    case "done": return ["done", `${verb === "publish" ? "Published" : "Saved"}${questions(count)}`];
    case "not_required": return ["done", "Not required · no mandatory rules"];
    case "processing": return ["pending", "Generating questions…"];
    case "review": return ["attention", `Draft ready · review and ${verb}`];
    case "failed": return ["attention", "Generation failed · retry in its tab"];
    case "loading": return ["pending", "Checking…"];
    case "none": return ["pending", "Not generated yet"];
    default: return ["pending", "Available after approval"];
  }
}

/** The behavioural competencies step: approved once staff approve the behavioural competencies. */
function competenciesStatus(state: StepState, count: number | null): [Status, string] {
  switch (state) {
    case "done": return ["done", `Approved${count ? ` · ${count} competenc${count === 1 ? "y" : "ies"}` : ""}`];
    case "review": return ["attention", "Draft · review and approve"];
    case "loading": return ["pending", "Checking…"];
    default: return ["pending", "Not set up yet"];
  }
}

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
      <div className="flex items-start justify-between gap-2"><p className="min-w-0 text-sm font-medium leading-5 text-slate-900">{title}</p><span className={cn("mt-0.5 shrink-0 whitespace-nowrap rounded-full px-2 py-px text-[11px] font-semibold uppercase tracking-wider ring-1 ring-inset", pill)}>{label}</span></div>
      <p aria-live={live ? "polite" : undefined} className="mt-0.5 text-xs leading-5 text-slate-500">{detail}</p>
      {children}
    </div>
  </li>;
}

/** Quiet sidebar action row: icon tile, label and hint; danger actions turn red on hover. */
function SideAction({ icon: Icon, label, hint, href, onClick, disabled, tone }: { icon: LucideIcon; label: string; hint: string; href?: string; onClick?: () => void; disabled?: boolean; tone?: "danger" }) {
  const body = <>
    <span aria-hidden className={cn("grid size-8 shrink-0 place-items-center rounded-lg bg-slate-100 text-slate-500 transition-colors [&_svg]:size-4", tone === "danger" ? "group-hover:bg-red-50 group-hover:text-red-600" : "group-hover:bg-brand-50 group-hover:text-brand-600")}><Icon /></span>
    <span className="min-w-0 flex-1"><span className={cn("block text-sm font-medium text-slate-800 transition-colors", tone === "danger" && "group-hover:text-red-700")}>{label}</span><span className="block text-[12px] text-slate-400">{hint}</span></span>
    <ChevronRight aria-hidden className="size-4 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-slate-500" />
  </>;
  const className = "group flex w-full items-center gap-3 rounded-xl px-2.5 py-2.5 text-left transition-colors hover:bg-slate-50 disabled:pointer-events-none disabled:opacity-50 dark:hover:bg-white/5";
  return href ? <Link href={href} className={className}>{body}</Link> : <button type="button" disabled={disabled} onClick={onClick} className={className}>{body}</button>;
}

/** Internal / External pill with a Change link while nothing has come in yet; otherwise the reason it is fixed. */
function VacancyType({ vacancy, busy, dirty, onChange }: { vacancy: Vacancy; busy: boolean; dirty: boolean; onChange: () => void }) {
  const plan = vacancy.type_change;
  const reason = dirty ? "Save your changes first" : plan && !plan.allowed ? plan.reason : null;
  const archived = vacancy.status === "archived";
  return <span className="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
    <span className="inline-flex items-center gap-1.5 rounded-full bg-brand-50 px-2.5 py-1 text-xs font-semibold text-brand-700 ring-1 ring-inset ring-brand-200/80">
      {vacancy.is_external ? <ExternalLink aria-hidden className="size-3.5" /> : <Building2 aria-hidden className="size-3.5" />}
      {vacancy.is_external ? "External" : "Internal"}
    </span>
    {plan && !archived && <button type="button" disabled={busy || Boolean(reason)} onClick={onChange}
      aria-describedby={reason ? `type-reason-${vacancy.id}` : undefined}
      className="rounded-full px-1 text-xs font-medium text-brand-700 underline decoration-brand-300 underline-offset-4 transition hover:text-brand-900 hover:decoration-brand-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 disabled:cursor-not-allowed disabled:text-slate-400 disabled:no-underline">Change</button>}
    {plan && !archived && reason && <span id={`type-reason-${vacancy.id}`} className="text-xs text-slate-400">{reason}</span>}
    <span aria-hidden className="text-slate-300">·</span>
  </span>;
}
