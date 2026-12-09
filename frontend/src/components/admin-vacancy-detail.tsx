"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { motion } from "motion/react";
import { ArrowLeft, BriefcaseBusiness, Check, ChevronDown, ClipboardList, Eye, LayoutDashboard, MessagesSquare, PencilLine, ShieldAlert, ShieldCheck, type LucideIcon } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { VacancyPreview } from "@/components/vacancy-workspace";
import { Alert, Badge, Skeleton } from "@/components/ui/feedback";
import { Reveal, popHidden, popShown, popTransition } from "@/components/ui/motion";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { adminRequest } from "@/lib/admin-api";
import type { Identity } from "@/lib/api";
import { formatDateTime } from "@/lib/datetime";
import { editableBrief, type Configuration } from "@/lib/vacancies";

type Rule = { rule_id: number; name: string; requirement: string };
type Item = { id: number; rule_id: number; kind: "question" | "review_flag"; question: string | null; review_reason: string | null; position: number; combination: "all" | "any" | null };
type Questionnaire = { id: number; status: "draft" | "published"; created_at: string; published_by: number | null; published_at: string | null; items: Item[] };
type Question = { question: string; topic: string; purpose: string; criterion_ids: number[]; expected_indicators: string[]; follow_ups: string[] };
type InterviewSet = { id: number; application_id: number | null; saved: boolean; saved_at: string | null; created_at: string; questions: Question[]; assumptions: string[] };
type Overview = {
  id: number; title: string; status: "draft" | "approved" | "archived";
  versions: { id: number; version: number; status: "draft" | "approved" }[];
  configuration: Configuration | null; rules: Rule[]; questionnaire: Questionnaire | null;
  interview_sets: InterviewSet[]; criterion_names: Record<string, string>;
};
type Tab = "preview" | "questions" | "interview";

const statusTone = { draft: "warning", approved: "success", archived: "neutral" } as const;
const serif = { fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' } as const;
const back = "/admin?section=vacancies";

/** Read-only administrator view of one vacancy: what candidates see, mandatory questions and interview questions. */
export function AdminVacancyDetail({ user, vacancyId }: { user: Identity; vacancyId: number }) {
  const [data, setData] = useState<Overview | null>(null);
  const [versionId, setVersionId] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [tab, setTab] = useState<Tab>("preview");
  const load = useCallback(async () => {
    try {
      setData(await adminRequest<Overview>(`/admin/vacancies/${vacancyId}/overview${versionId ? `?version_id=${versionId}` : ""}`));
      setError("");
    } catch (e) { setError(e instanceof Error ? e.message : "Unable to load this vacancy."); }
  }, [vacancyId, versionId]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load]);

  const config = data?.configuration ?? null;
  const questions = data?.questionnaire?.items.filter(item => item.kind === "question").length ?? 0;
  const savedSets = data?.interview_sets.filter(set => set.saved).length ?? 0;
  const tabs: [Tab, string, LucideIcon, string | null][] = [
    ["preview", "Preview", Eye, config ? `v${config.version}` : null],
    ["questions", "Mandatory questions", ClipboardList, data?.questionnaire ? String(questions) : null],
    ["interview", "Interview questions", MessagesSquare, data?.interview_sets.length ? String(data.interview_sets[0]?.questions.length ?? 0) : null],
  ];

  return <div className="min-h-dvh text-slate-900">
    <AppHeader caption="Administration" account={<UserMenu user={user} />} nav={[
      { href: back, label: "Administration", icon: <ShieldCheck />, current: true },
      { href: "/staff", label: "Staff workspace", icon: <LayoutDashboard /> },
    ]} />
    <main id="main" className="mx-auto max-w-[74rem] px-4 py-8 sm:px-6 sm:py-10">
      <Link href={back} className={buttonClass({ variant: "ghost", size: "sm", className: "-ml-3" })}><ArrowLeft aria-hidden />All vacancies</Link>

      {error && <Alert className="mt-5" action={<button onClick={() => void load()} className="shrink-0 underline">Retry</button>}>{error}</Alert>}
      {!data && !error && <div role="status" aria-label="Loading vacancy" className="mt-6 space-y-4"><Skeleton className="h-4 w-24" /><Skeleton className="h-10 w-80 max-w-full" /><Skeleton className="mt-6 h-12 w-full rounded-full" /><Skeleton className="h-96 w-full rounded-3xl" /></div>}

      {data && <>
        <Reveal className="mt-5 flex flex-wrap items-end justify-between gap-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2"><p className="font-mono text-xs text-slate-400">VAC-{String(data.id).padStart(3, "0")}</p><Badge tone={statusTone[data.status]} dot>{data.status}</Badge><Badge tone="neutral">Read-only</Badge></div>
            <h1 className="mt-3 break-words text-3xl font-semibold tracking-tight sm:text-4xl" style={serif}>{config?.title || data.title}</h1>
            <p className="mt-2 text-sm text-slate-500">{config ? `${config.status === "approved" ? "Approved" : "Draft"} configuration · version ${config.version}` : "No configuration yet"}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {data.versions.length > 1 && <label className="flex items-center text-xs font-medium text-slate-500">Version
              <select aria-label="Configuration version" value={config?.id ?? ""} onChange={e => setVersionId(Number(e.target.value))} className="ml-2 h-10 rounded-xl border border-slate-200 bg-surface px-3 text-sm text-slate-800">
                {data.versions.map(v => <option key={v.id} value={v.id}>v{v.version} · {v.status}</option>)}
              </select></label>}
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
            {count && <span className="relative rounded-full bg-slate-100 px-1.5 py-px text-[11px] tabular-nums text-slate-500 dark:bg-white/10">{count}</span>}
          </button>)}
        </div>

        <section id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`}>
          <motion.div key={`${tab}-${config?.id}`} initial={popHidden} animate={popShown} transition={popTransition()}>
            {!config ? <Empty icon={BriefcaseBusiness} title="No configuration yet" body="This vacancy has no role brief. Staff assigned to it can start one in the vacancy studio." />
              : tab === "preview" ? <VacancyPreview brief={editableBrief(config)} version={config} />
              : tab === "questions" ? <MandatoryQuestions rules={data.rules} questionnaire={data.questionnaire} approved={config.status === "approved"} />
              : <InterviewQuestions sets={data.interview_sets} names={data.criterion_names} approved={config.status === "approved"} savedCount={savedSets} />}
          </motion.div>
        </section>
      </>}
    </main>
  </div>;
}

function Empty({ icon: Icon, title, body }: { icon: LucideIcon; title: string; body: string }) {
  return <div className={cn(cardClass, "px-6 py-14 text-center")}>
    <span aria-hidden className="mx-auto grid size-12 place-items-center rounded-2xl bg-slate-100 text-slate-500 dark:bg-white/5"><Icon className="size-5" /></span>
    <p className="mt-4 font-semibold">{title}</p>
    <p className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-slate-500">{body}</p>
  </div>;
}

function PanelHeader({ eyebrow, title, body, badge }: { eyebrow: string; title: string; body: string; badge?: ReactNode }) {
  return <header className="flex flex-wrap items-start justify-between gap-4 border-b border-slate-200/70 pb-5">
    <div className="min-w-0 max-w-2xl"><p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-600">{eyebrow}</p><h2 className="mt-2 text-2xl tracking-tight" style={serif}>{title}</h2><p className="mt-2 text-sm leading-6 text-slate-500">{body}</p></div>
    {badge}
  </header>;
}

function MandatoryQuestions({ rules, questionnaire, approved }: { rules: Rule[]; questionnaire: Questionnaire | null; approved: boolean }) {
  if (!rules.length) return <Empty icon={ShieldCheck} title="No mandatory rules" body="This version has no mandatory requirements, so candidates are not asked any mandatory questions." />;
  if (!questionnaire) return <Empty icon={ClipboardList} title="Mandatory questions not generated yet" body={approved ? "Assigned staff can generate and publish them from the Mandatory questions tab in the vacancy studio." : "Questions are generated after this version is approved."} />;
  const published = questionnaire.status === "published";
  return <div className={cn(cardClass, "p-5 sm:p-7")}>
    <PanelHeader eyebrow="Asked during resume submission" title="Mandatory questions"
      body="Each mandatory rule is split into simple Yes / No / Need to discuss questions. Review flags are rules that staff check by hand instead."
      badge={<div className="text-right"><Badge tone={published ? "success" : "warning"} dot>{published ? "Published" : "Draft · not yet published"}</Badge>{published && questionnaire.published_at && <p className="mt-1.5 text-xs text-slate-500">{formatDateTime(questionnaire.published_at)}</p>}</div>} />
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
                <div className="min-w-0"><p className="break-words text-[15px] leading-6 text-slate-800">{item.question}</p>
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

function InterviewQuestions({ sets, names, approved, savedCount }: { sets: InterviewSet[]; names: Record<string, string>; approved: boolean; savedCount: number }) {
  // Prefer a set staff have reviewed and saved; otherwise show the newest proposal, clearly marked.
  const [selected, setSelected] = useState<number | null>(null);
  const current = sets.find(set => set.id === selected) ?? sets.find(set => set.saved) ?? sets[0];
  if (!current) return <Empty icon={MessagesSquare} title="No interview questions yet" body={approved ? "Assigned staff can generate them from the Interview questions tab in the vacancy studio." : "Interview questions are drafted after this version is approved."} />;
  return <div className={cn(cardClass, "p-5 sm:p-7")}>
    <PanelHeader eyebrow="For interviewers" title="Interview questions"
      body="Questions follow the approved role, seniority and scorecard. Answer indicators are examples to guide the interviewer, not a score."
      badge={<Badge tone={current.saved ? "success" : "warning"} dot>{current.saved ? "Saved by staff" : "Proposal · not yet saved"}</Badge>} />
    {sets.length > 1 && <div className="mt-5 flex flex-wrap items-center gap-2" role="group" aria-label="Question sets">
      <span className="mr-1 text-xs font-medium text-slate-500">{sets.length} sets · {savedCount} saved</span>
      {sets.map(set => <button key={set.id} type="button" aria-pressed={set.id === current.id} onClick={() => setSelected(set.id)}
        className={cn("inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-medium ring-1 ring-inset transition", set.id === current.id ? "bg-brand-600 text-white ring-brand-600 dark:bg-brand-400/25 dark:ring-brand-400/40" : "bg-surface text-slate-600 ring-slate-200 hover:ring-slate-300")}>
        {set.saved && <Check aria-hidden className="size-3" />}{set.application_id ? `Application #${set.application_id}` : "Role-level"} · {formatDateTime(set.created_at)}
      </button>)}
    </div>}
    <ol className="mt-6 space-y-3">
      {current.questions.map((q, i) => <li key={i} className="group rounded-2xl border border-slate-200/70 bg-white/50 dark:bg-white/[0.02]">
        <div className="flex gap-4 p-5">
          <span aria-hidden className="w-7 shrink-0 text-2xl leading-none text-brand-300 tabular-nums dark:text-brand-400/60" style={serif}>{String(i + 1).padStart(2, "0")}</span>
          <div className="min-w-0 flex-1">
            <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-500">{q.topic}</p>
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
