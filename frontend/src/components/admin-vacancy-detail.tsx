"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { setSearchParams } from "@/lib/url-state";
import { motion } from "motion/react";
import { ArrowLeft, BriefcaseBusiness, Check, ChevronDown, ClipboardList, Eye, LayoutDashboard, MessagesSquare, PencilLine, SlidersHorizontal, UsersRound, ShieldAlert, ShieldCheck, type LucideIcon } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { ExternalScreening } from "@/components/external-screening";
import { PotentialCandidates } from "@/components/potential-candidates";
import { ScorecardReview } from "@/components/scorecard-review";
import { VacancyPreview } from "@/components/vacancy-workspace";
import { Alert, Badge, Skeleton } from "@/components/ui/feedback";
import { Reveal, popHidden, popShown, popTransition } from "@/components/ui/motion";
import { EmptyPanel as Empty, PanelHeader } from "@/components/ui/panel";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { adminRequest } from "@/lib/admin-api";
import type { Identity } from "@/lib/api";
import { formatDateTime } from "@/lib/datetime";
import { editableBrief, levelLabel, questionsByLevel, type Configuration } from "@/lib/vacancies";
import { RecordId } from "@/components/ui/record-id";

type Rule = { rule_id: number; name: string; requirement: string };
type Item = { id: number; rule_id: number; kind: "question" | "review_flag"; question: string | null; review_reason: string | null; position: number; combination: "all" | "any" | null };
type Questionnaire = { id: number; status: "draft" | "published"; created_at: string; published_by: number | null; published_at: string | null; items: Item[] };
type Question = { question: string; topic: string; purpose: string; criterion_ids: number[]; level?: string; expected_indicators: string[]; follow_ups: string[] };
type InterviewSet = { id: number; application_id: number | null; saved: boolean; saved_at: string | null; created_at: string; questions: Question[]; assumptions: string[] };
type Overview = {
  id: number; title: string; is_external?: boolean; intake_closed_at?: string | null; status: "draft" | "approved" | "archived";
  versions: { id: number; version: number; status: "draft" | "approved" }[];
  configuration: Configuration | null; rules: Rule[]; questionnaire: Questionnaire | null;
  interview_sets: InterviewSet[]; criterion_names: Record<string, string>;
};
type Tab = "preview" | "scorecard" | "questions" | "interview" | "potential" | "external";
const TABS: Tab[] = ["preview", "scorecard", "questions", "interview", "potential", "external"];

const statusTone = { draft: "warning", approved: "success", archived: "neutral" } as const;
const back = "/admin?section=vacancies";

/** Read-only administrator view of one vacancy: what candidates see, mandatory questions and interview questions. */
export function AdminVacancyDetail({ user, vacancyId }: { user: Identity; vacancyId: number }) {
  const [data, setData] = useState<Overview | null>(null);
  const [error, setError] = useState("");
  // ?tab= opens a panel directly (e.g. the assistant's potential-candidates card). A visited page stays
  // mounted (cacheComponents), so follow the URL whenever it changes.
  const requested = useSearchParams().get("tab");
  const urlTab = TABS.find(value => value === requested) ?? "preview";
  const [tab, setTab] = useState<Tab>(urlTab);
  const [seenTab, setSeenTab] = useState(urlTab);
  if (urlTab !== seenTab) { setSeenTab(urlTab); setTab(urlTab); }
  // Keep the open tab in the address bar, so a reload stays on it.
  useEffect(() => { setSearchParams({ tab: tab === "preview" ? null : tab }); }, [tab]);
  const load = useCallback(async () => {
    try {
      setData(await adminRequest<Overview>(`/admin/vacancies/${vacancyId}/overview`));
      setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Unable to load this vacancy."); }
  }, [vacancyId]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load]);

  const config = data?.configuration ?? null;
  const questions = data?.questionnaire?.items.filter(item => item.kind === "question").length ?? 0;
  const savedSets = data?.interview_sets.filter(set => set.saved).length ?? 0;
  const allTabs: [Tab, string, LucideIcon, string | null][] = [
    ["preview", "Preview", Eye, config ? `v${config.version}` : null],
    ["scorecard", "Scorecard", SlidersHorizontal, config?.criteria.length ? String(config.criteria.length) : null],
    ["questions", "Mandatory questions", ClipboardList, data?.questionnaire ? String(questions) : null],
    ["interview", "Interview questions", MessagesSquare, data?.interview_sets.length ? String(data.interview_sets[0]?.questions.length ?? 0) : null],
    ["potential", "Potential candidates", UsersRound, null],
    ["external", "External screening", BriefcaseBusiness, null],
  ];

  const tabs = allTabs.filter(([key]) => key === "external" ? data?.is_external : key === "questions" ? !data?.is_external : true);

  return <div className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user} />} nav={[
      { href: back, label: "Administration", icon: <ShieldCheck />, current: true },
      { href: "/staff", label: "Staff workspace", icon: <LayoutDashboard /> },
    ]} />
    <main id="main" className="mx-auto w-full max-w-[96rem] px-4 py-8 sm:px-6 sm:py-10 lg:px-10">
      <Link href={back} className={buttonClass({ variant: "ghost", size: "sm", className: "-ml-3" })}><ArrowLeft aria-hidden />All vacancies</Link>

      {error && <Alert className="mt-5" action={<button onClick={() => void load()} className="shrink-0 underline">Retry</button>}>{error}</Alert>}
      {!data && !error && <div role="status" aria-label="Loading vacancy" className="mt-6 space-y-4"><Skeleton className="h-4 w-24" /><Skeleton className="h-10 w-80 max-w-full" /><Skeleton className="mt-6 h-12 w-full rounded-full" /><Skeleton className="h-96 w-full rounded-3xl" /></div>}

      {data && <>
        <Reveal className="mt-5 flex flex-wrap items-end justify-between gap-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2"><RecordId value={data.id} /><Badge tone={statusTone[data.status]} dot>{data.status}</Badge>{data.status === "approved" && data.intake_closed_at && <Badge tone="warning" dot>Intake closed</Badge>}<Badge tone="neutral">{data.is_external ? "External vacancy" : "Candidate portal"}</Badge></div>
            <h1 className="mt-3 break-words text-3xl font-semibold tracking-tight sm:text-4xl">{config?.title || data.title}</h1>
            <p className="mt-2 text-sm text-slate-500">{config ? `${config.status === "approved" ? "Approved" : "Draft"} configuration · version ${config.version}` : "No configuration yet"}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Link href={`/staff/vacancies?id=${data.id}`} className={buttonClass({ variant: "secondary" })}><PencilLine aria-hidden />Open in vacancy studio</Link>
          </div>
        </Reveal>

        <div className="glass mt-7 mb-6 flex flex-wrap items-center gap-1 rounded-[1.75rem] p-1.5 sm:flex-nowrap sm:rounded-full" role="tablist" aria-label="Vacancy details">
          {tabs.map(([value, label, Icon, count]) => <button key={value} id={`tab-${value}`} role="tab" aria-controls={`panel-${value}`} aria-selected={tab === value} tabIndex={tab === value ? 0 : -1}
            onKeyDown={event => {
              const order = tabs.map(([key]) => key), index = order.indexOf(value);
              const next = event.key === "ArrowRight" ? order[(index + 1) % order.length] : event.key === "ArrowLeft" ? order[(index + order.length - 1) % order.length] : null;
              if (next) { event.preventDefault(); setTab(next); document.getElementById(`tab-${next}`)?.focus(); }
            }}
            onClick={() => setTab(value)} className={cn("relative flex flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-full px-4 py-2.5 text-sm font-medium transition-colors", tab === value ? "text-slate-900" : "text-slate-500 hover:text-slate-900")}>
            {tab === value && <motion.span aria-hidden layoutId="admin-vacancy-tab" transition={{ type: "spring", stiffness: 480, damping: 36 }} className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-black/5 dark:bg-white/10 dark:ring-white/10" />}
            <Icon aria-hidden className="relative size-4" /><span className="relative">{label}</span>
            {count && <span className="relative rounded-full bg-slate-100 px-1.5 py-px text-[12px] tabular-nums text-slate-500 dark:bg-white/10">{count}</span>}
          </button>)}
        </div>

        <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`}>
          <motion.div key={`${tab}-${config?.id}`} initial={popHidden} animate={popShown} transition={popTransition()}>
            {!config ? <Empty icon={BriefcaseBusiness} title="No configuration yet" body="This vacancy has no role brief. HR or its creator can start one in the vacancy studio." />
              : tab === "preview" ? <VacancyPreview brief={editableBrief(config)} version={config} scorecard={false} />
              : tab === "scorecard" ? <div className={cn(cardClass, "p-5 sm:p-7")}><ScorecardReview version={config} /></div>
              : tab === "external" ? <ExternalScreening vacancyId={vacancyId} approved={data.status === "approved" && config.status === "approved"} initiallyClosed={Boolean(data.intake_closed_at)} />
              : tab === "potential" ? <PotentialCandidates key={config.id} vacancyId={vacancyId} configurationId={config.id} approved={config.status === "approved"} />
              : tab === "questions" ? <MandatoryQuestions rules={data.rules} questionnaire={data.questionnaire} approved={config.status === "approved"} />
              : <InterviewQuestions sets={data.interview_sets} names={data.criterion_names} approved={config.status === "approved"} savedCount={savedSets} multiLevel={(config.levels?.length ?? 0) > 1} />}
          </motion.div>
        </section>
      </>}
    </main>
  </div>;
}

function MandatoryQuestions({ rules, questionnaire, approved }: { rules: Rule[]; questionnaire: Questionnaire | null; approved: boolean }) {
  if (!rules.length) return <Empty icon={ShieldCheck} title="No mandatory rules" body="This version has no mandatory requirements, so candidates are not asked any mandatory questions." />;
  if (!questionnaire) return <Empty icon={ClipboardList} title="Mandatory questions not generated yet" body={approved ? "HR or the vacancy's creator can generate and publish them from the Mandatory questions tab in the vacancy studio." : "Questions are generated after this version is approved."} />;
  const published = questionnaire.status === "published";
  return <div className={cn(cardClass, "p-5 sm:p-7")}>
    <PanelHeader eyebrow="Asked during resume submission" title="Mandatory questions"
      body="Each mandatory rule is split into simple Yes / No / Need to discuss questions. Review flags are rules that staff check by hand instead."
      aside={<div className="text-right"><Badge tone={published ? "success" : "warning"} dot>{published ? "Published" : "Draft · not yet published"}</Badge>{published && questionnaire.published_at && <p className="mt-1.5 text-xs text-slate-500">{formatDateTime(questionnaire.published_at)}</p>}</div>} />
    <ol className="mt-6 space-y-5">
      {rules.map((rule, index) => {
        const items = questionnaire.items.filter(item => item.rule_id === rule.rule_id);
        const asked = items.filter(item => item.kind === "question");
        const flags = items.filter(item => item.kind === "review_flag");
        const combination = asked[0]?.combination;
        return <li key={rule.rule_id} className="rounded-2xl border border-slate-200/70 bg-white/50 p-5 dark:bg-white/[0.02]">
          <div className="flex items-start gap-3.5">
            <span aria-hidden className="grid size-8 shrink-0 place-items-center rounded-full bg-brand-50 text-sm font-semibold text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-brand-400/10 dark:text-brand-300 dark:ring-brand-400/20">{index + 1}</span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2"><h3 className="break-words font-semibold">{rule.name}</h3>{asked.length > 1 && <Badge tone="brand">{combination === "any" ? "Any one condition is enough" : "All conditions required"}</Badge>}</div>
              <p className="mt-1 break-words text-sm leading-6 text-slate-500">{rule.requirement}</p>
              {asked.length > 0 && <ol className="mt-4 space-y-2.5">{asked.map((item, n) => <li key={item.id} className="flex gap-3 rounded-xl bg-slate-50/80 px-4 py-3 dark:bg-white/[0.03]">
                <span className="mt-0.5 shrink-0 text-xs font-semibold tabular-nums text-slate-400">Q{n + 1}</span>
                <div className="min-w-0"><p className="break-words text-[16px] leading-6 text-slate-800">{item.question}</p>
                  <p className="mt-2 flex flex-wrap gap-1.5" aria-label="Answer options">{["Yes", "No", "Need to discuss"].map(answer => <span key={answer} className="rounded-full border border-slate-200 px-2.5 py-0.5 text-xs text-slate-500">{answer}</span>)}</p></div>
              </li>)}</ol>}
              {flags.map(flag => <p key={flag.id} className="mt-3 flex gap-2.5 rounded-xl border border-amber-200 bg-amber-50/70 px-4 py-3 text-sm leading-6 text-amber-900 dark:border-amber-400/20 dark:bg-amber-400/10 dark:text-amber-200"><ShieldAlert aria-hidden className="mt-0.5 size-4 shrink-0" /><span><span className="font-semibold">Checked by staff, not asked: </span>{flag.review_reason}</span></p>)}
              {!items.length && <p className="mt-3 text-sm text-slate-400">No question for this rule in this questionnaire.</p>}
            </div>
          </div>
        </li>;
      })}
    </ol>
  </div>;
}

function InterviewQuestions({ sets, names, approved, savedCount, multiLevel }: { sets: InterviewSet[]; names: Record<string, string>; approved: boolean; savedCount: number; multiLevel: boolean }) {
  // Prefer a set staff have reviewed and saved; otherwise show the newest proposal, clearly marked.
  const [selected, setSelected] = useState<number | null>(null);
  const [levelPick, setLevelPick] = useState("");
  const current = sets.find(set => set.id === selected) ?? sets.find(set => set.saved) ?? sets[0];
  // Multi-level vacancies: each level has its own questions; the interviewer uses the candidate's level.
  const groups = questionsByLevel(current?.questions ?? []);
  const group = groups.find(item => item.level === levelPick) ?? groups[0];
  if (!current) return <Empty icon={MessagesSquare} title="No interview questions yet" body={approved ? "HR or the vacancy's creator can generate them from the Interview questions tab in the vacancy studio." : "Interview questions are drafted after this version is approved."} />;
  return <div className={cn(cardClass, "p-5 sm:p-7")}>
    <PanelHeader eyebrow="For interviewers" title="Interview questions"
      body="Questions follow the approved role, seniority and scorecard. Answer indicators are examples to guide the interviewer, not a score."
      aside={<Badge tone={current.saved ? "success" : "warning"} dot>{current.saved ? "Saved by staff" : "Proposal · not yet saved"}</Badge>} />
    {sets.length > 1 && <div className="mt-5 flex flex-wrap items-center gap-2" role="group" aria-label="Question sets">
      <span className="mr-1 text-xs font-medium text-slate-500">{sets.length} sets · {savedCount} saved</span>
      {sets.map(set => <button key={set.id} type="button" aria-pressed={set.id === current.id} onClick={() => setSelected(set.id)}
        className={cn("inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium ring-1 ring-inset transition", set.id === current.id ? "bg-brand-600 text-white ring-brand-600 dark:bg-brand-400/25 dark:ring-brand-400/40" : "bg-surface text-slate-600 ring-slate-200 hover:ring-slate-300")}>
        {set.saved && <Check aria-hidden className="size-3" />}{set.application_id ? `Application #${set.application_id}` : "Role-level"} · {formatDateTime(set.created_at)}
      </button>)}
    </div>}
    {group.level ? <div className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-2">
      <div role="group" aria-label="Interview level" className="inline-flex rounded-full bg-slate-100/80 p-1 ring-1 ring-inset ring-slate-200/70 dark:bg-white/5 dark:ring-white/10">
        {groups.map(item => <button key={item.level} type="button" aria-pressed={item.level === group.level} onClick={() => setLevelPick(item.level)}
          className={cn("inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400",
            item.level === group.level ? "bg-[#1c171d] text-white shadow-sm dark:bg-white dark:text-[#1c171d]" : "text-slate-600 hover:text-slate-900")}>
          {levelLabel(item.level)}<span className={cn("text-xs tabular-nums", item.level === group.level ? "text-white/60 dark:text-[#1c171d]/60" : "text-slate-400")}>{item.questions.length}</span>
        </button>)}
      </div>
      <p className="text-xs leading-5 text-slate-500">Use the questions for the level the candidate was matched to.</p>
    </div> : multiLevel && current.questions.length > 0 && <Alert tone="info" className="mt-6">These questions were drafted before each level got its own set. Generate them again in the vacancy studio to get questions for each level.</Alert>}
    <ol className="mt-4 space-y-3">
      {group.questions.map((q, i) => <li key={`${group.level}-${i}`} className="group rounded-2xl border border-slate-200/70 bg-white/50 dark:bg-white/[0.02]">
        <div className="flex gap-4 p-5">
          <span aria-hidden className="w-7 shrink-0 text-xl font-semibold leading-7 tracking-tight text-brand-300 tabular-nums dark:text-brand-400/60">{String(i + 1).padStart(2, "0")}</span>
          <div className="min-w-0 flex-1">
            <p className="text-[12px] font-semibold uppercase tracking-[0.14em] text-slate-500">{q.topic}</p>
            <h3 className="mt-1.5 break-words text-[17px] font-semibold leading-7">{q.question}</h3>
            <p className="mt-1.5 break-words text-sm leading-6 text-slate-500">{q.purpose}</p>
            {q.criterion_ids.length > 0 && <ul aria-label="Scorecard criteria" className="mt-3 flex flex-wrap gap-1.5">{q.criterion_ids.map(id => <li key={id} className="rounded-md bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700 ring-1 ring-inset ring-brand-100 dark:bg-brand-400/10 dark:text-brand-300 dark:ring-brand-400/20">{names[String(id)] ?? `Criterion ${id}`}</li>)}</ul>}
            {(q.expected_indicators.length > 0 || q.follow_ups.length > 0) && <details className="group/d mt-4">
              <summary className="inline-flex cursor-pointer list-none items-center gap-1.5 text-sm font-medium text-slate-600 hover:text-slate-900 [&::-webkit-details-marker]:hidden">What to listen for &amp; follow-ups<ChevronDown aria-hidden className="size-4 transition-transform group-open/d:rotate-180" /></summary>
              <div className="mt-3 grid gap-4 rounded-xl bg-slate-50/80 p-4 text-sm leading-6 sm:grid-cols-2 dark:bg-white/[0.03]">
                {q.expected_indicators.length > 0 && <div><p className="text-xs font-semibold text-slate-500">Good answers may mention</p><ul className="mt-1.5 list-disc space-y-1 pl-4 text-slate-700">{q.expected_indicators.map((x, n) => <li key={n}>{x}</li>)}</ul></div>}
                {q.follow_ups.length > 0 && <div><p className="text-xs font-semibold text-slate-500">Follow-up questions</p><ul className="mt-1.5 list-disc space-y-1 pl-4 text-slate-700">{q.follow_ups.map((x, n) => <li key={n}>{x}</li>)}</ul></div>}
              </div>
            </details>}
          </div>
        </div>
      </li>)}
    </ol>
    {current.assumptions.length > 0 && <div className="mt-5 rounded-xl border border-slate-200/70 p-4"><p className="text-xs font-semibold text-slate-500">Assumptions made when drafting</p><ul className="mt-1.5 list-disc space-y-1 pl-4 text-sm leading-6 text-slate-600">{current.assumptions.map((x, n) => <li key={n}>{x}</li>)}</ul></div>}
  </div>;
}
