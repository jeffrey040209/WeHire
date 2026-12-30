"use client";

import { useCallback, useEffect, useState } from "react";
import { LockKeyhole } from "lucide-react";
import { InterviewPanel } from "@/components/interview-competencies";
import { QUESTIONS_CHANGED } from "@/components/interview-questions";
import { Alert, Skeleton } from "@/components/ui/feedback";
import { cardClass, cn } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import { setSearchParams } from "@/lib/url-state";

type VacancyRow = { id: number; title: string; status: string; technical: number; behavioural: number };
type Overview = { vacancies: VacancyRow[] };

const DOTS: Record<string, string> = { approved: "bg-emerald-500", draft: "bg-amber-400" };

/** The Question Bank page: pick one of your open vacancies, then read, edit, write or copy its technical questions
 * and behavioural competencies. It is the same data as the vacancy's Interview tab, so edits show in both. */
export function QuestionBank({ initialVacancy }: { initialVacancy?: number }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [selected, setSelected] = useState<number | null>(initialVacancy ?? null);
  const [loadError, setLoadError] = useState("");

  const load = useCallback(() => request<Overview>("/staff/question-bank").then(data => {
    setOverview(data); setLoadError("");
    setSelected(id => (id && data.vacancies.some(v => v.id === id)) ? id : data.vacancies[0]?.id ?? null);
  }, (e: Error) => setLoadError(e.message || "The Question Bank could not be loaded.")), []);
  useEffect(() => { void load(); }, [load]);
  // Counts follow edits, AI writing and approvals made on this page.
  useEffect(() => {
    const refresh = () => void load();
    window.addEventListener(QUESTIONS_CHANGED, refresh);
    return () => window.removeEventListener(QUESTIONS_CHANGED, refresh);
  }, [load]);
  useEffect(() => { if (selected !== null) setSearchParams({ vacancy: selected }); }, [selected]);

  const vacancies = overview?.vacancies ?? [];
  const current = vacancies.find(v => v.id === selected);

  if (loadError && !overview) return <Alert className="mt-8" title="Question Bank unavailable">{loadError}</Alert>;
  if (!overview) return <div className="mt-8 grid gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]"><Skeleton className="h-72 rounded-3xl" /><Skeleton className="h-96 rounded-3xl" /></div>;
  if (!vacancies.length) return <section className={cn(cardClass, "mt-8 px-6 py-14 text-center")}>
    <h2 className="text-lg font-semibold tracking-tight">No vacancies yet</h2>
    <p className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-slate-500">Each vacancy you work on gets its own interview questions. Create or join a vacancy to see them here.</p>
  </section>;

  return <div className="mt-8 grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]">
    <nav aria-label="Vacancies" className={cn(cardClass, "min-w-0 p-3 lg:sticky lg:top-6")}>
      <h2 className="px-3 pb-2 pt-1 text-sm font-medium text-slate-500">Vacancies</h2>
      <ul className="flex gap-1.5 overflow-x-auto pb-1 [scrollbar-width:thin] lg:block lg:space-y-0.5 lg:overflow-visible lg:pb-0">
        {vacancies.map(v => {
          const active = v.id === selected;
          return <li key={v.id} className="shrink-0">
            <button type="button" aria-current={active ? "page" : undefined} onClick={() => setSelected(v.id)}
              className={cn("flex w-full items-start gap-2.5 rounded-[1.25rem] px-3.5 py-2 text-left text-sm transition",
                active ? "bg-slate-900 text-white dark:bg-[#3b3166] dark:text-white" : "text-slate-700 hover:bg-slate-100 dark:hover:bg-[#2a2840]")}>
              <span aria-hidden className={cn("mt-[7px] size-2 shrink-0 rounded-full", active && v.status === "approved" ? "bg-brand-300" : DOTS[v.status] ?? DOTS.draft)} />
              <span className="min-w-0 flex-1">
                <span className={cn("block truncate", active && "font-medium")}>{v.title}</span>
                <span className={cn("block text-xs tabular-nums", active ? "text-white dark:text-slate-500" : "text-slate-400")}>
                  {v.technical} technical, {v.behavioural} behavioural</span>
              </span>
              {v.status === "draft" && <span className="sr-only">(draft)</span>}
            </button>
          </li>;
        })}
      </ul>
      <p className="hidden px-3 pb-1 pt-4 text-xs leading-5 text-slate-400 lg:flex lg:gap-1.5"><LockKeyhole className="mt-0.5 size-3.5 shrink-0" />Only staff on a vacancy can see its questions.</p>
    </nav>

    <div className="min-w-0">
      {current && <InterviewPanel key={current.id} vacancyId={current.id} title={current.title} />}
    </div>
  </div>;
}
