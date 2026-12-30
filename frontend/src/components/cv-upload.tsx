"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { ExternalScreening } from "@/components/external-screening";
import { Alert, Skeleton } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import { setSearchParams } from "@/lib/url-state";

type Vacancy = { id: number; title: string; is_external: boolean; draft_id: number | null; intake_closed_at: string | null };
type Page = { items: Vacancy[]; total: number };
/** Whether a vacancy takes new resumes now: open, paused by a newer draft, or with intake closed. */
type Intake = "open" | "paused" | "closed";

const intake = (v: Vacancy): Intake => v.intake_closed_at ? "closed" : v.draft_id ? "paused" : "open";
const ORDER: Record<Intake, number> = { open: 0, paused: 1, closed: 2 };
const DOTS: Record<Intake, string> = { open: "bg-emerald-500", paused: "bg-amber-400", closed: "bg-slate-300 dark:bg-[#4b4a63]" };
const NOTES: Record<Intake, string> = { open: "", paused: "Paused while a new draft is open", closed: "Intake closed" };

/** Every approved vacancy the user is on, across pages (the list endpoint returns at most 100 at a time). */
async function approved(): Promise<Vacancy[]> {
  const all: Vacancy[] = [];
  for (let offset = 0; ; offset += 100) {
    const page = await request<Page>(`/staff/vacancies?status=approved&limit=100&offset=${offset}`);
    all.push(...page.items);
    if (!page.items.length || all.length >= page.total) return all;
  }
}

/** CV Upload: pick an approved external vacancy, then upload and screen resumes for it, the same uploader as the
 * vacancy's External screening tab. Internal vacancies take applications through the candidate portal instead. */
export function CvUpload({ initialVacancy }: { initialVacancy?: number }) {
  const [vacancies, setVacancies] = useState<Vacancy[] | null>(null);
  const [selected, setSelected] = useState<number | null>(initialVacancy ?? null);
  const [error, setError] = useState("");

  const load = useCallback(() => approved().then(all => {
    const external = all.filter(v => v.is_external)
      .sort((a, b) => ORDER[intake(a)] - ORDER[intake(b)] || a.title.localeCompare(b.title));
    setVacancies(external);
    setSelected(current => external.some(v => v.id === current) ? current : external.find(v => intake(v) === "open")?.id ?? external[0]?.id ?? null);
    setError("");
  }, (e: Error) => setError(e.message || "Vacancies could not be loaded.")), []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { if (selected !== null) setSearchParams({ vacancy: selected }); }, [selected]);

  if (error) return <Alert className="mt-8" title="CV Upload unavailable" action={<button type="button" onClick={() => void load()} className="underline">Retry</button>}>{error}</Alert>;
  if (!vacancies) return <div className="mt-8 grid gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]"><Skeleton className="h-72 rounded-3xl" /><Skeleton className="h-96 rounded-3xl" /></div>;
  if (!vacancies.length) return <section className={cn(cardClass, "mt-8 px-6 py-14 text-center")}>
    <h2 className="text-lg font-semibold tracking-tight">No external vacancies to upload to</h2>
    <p className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-slate-500">Resumes are uploaded to approved external vacancies, the ones advertised on LinkedIn, JobStreet or elsewhere. Internal vacancies receive applications through the candidate portal.</p>
    <Link href="/staff/vacancies" className={buttonClass({ variant: "secondary", size: "sm", className: "mt-5" })}>Go to Vacancies</Link>
  </section>;

  const vacancy = vacancies.find(v => v.id === selected) ?? null;
  return <div className="mt-8 grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]">
    <nav aria-label="External vacancies" className={cn(cardClass, "min-w-0 p-3 lg:sticky lg:top-6")}>
      <h2 className="px-3 pb-2 pt-1 text-sm font-medium text-slate-500">External vacancies</h2>
      <ul className="flex gap-1.5 overflow-x-auto pb-1 [scrollbar-width:thin] lg:block lg:space-y-0.5 lg:overflow-visible lg:pb-0">
        {vacancies.map(v => {
          const active = v.id === selected, state = intake(v);
          return <li key={v.id} className="shrink-0">
            <button type="button" aria-current={active ? "page" : undefined} onClick={() => setSelected(v.id)} title={NOTES[state] || undefined}
              className={cn("flex w-full items-center gap-2.5 rounded-full px-3.5 py-2 text-left text-sm transition",
                active ? "bg-slate-900 font-medium text-white dark:bg-[#3b3166] dark:text-white" : "text-slate-700 hover:bg-slate-100 dark:hover:bg-[#2a2840]",
                !active && state !== "open" && "text-slate-500")}>
              <span aria-hidden className={cn("size-2 shrink-0 rounded-full", active && state === "open" ? "bg-emerald-300" : DOTS[state])} />
              <span className="min-w-0 flex-1 truncate">{v.title}</span>
              {state !== "open" && <span className={cn("shrink-0 text-xs", active ? "text-white dark:text-slate-500" : "text-slate-400")}>{state === "paused" ? "Paused" : "Closed"}</span>}
            </button>
          </li>;
        })}
      </ul>
      <p className="hidden px-3 pb-1 pt-4 text-xs leading-5 text-slate-400 lg:block">Internal vacancies receive applications through the candidate portal, so they aren&apos;t listed here.</p>
    </nav>

    {vacancy && <ExternalScreening key={`${vacancy.id}-${vacancy.intake_closed_at ?? "open"}`} vacancyId={vacancy.id} approved
      initiallyClosed={Boolean(vacancy.intake_closed_at)} title={vacancy.title}
      intro={<p className="mt-1 text-sm text-slate-500">
        <Link href={`/staff/vacancies?id=${vacancy.id}`} className="font-medium text-brand-700 underline-offset-4 hover:underline dark:text-[#c4b5fd]">Open vacancy</Link>{" · "}
        <Link href={`/staff/resumes?vacancy_id=${vacancy.id}`} className="font-medium text-brand-700 underline-offset-4 hover:underline dark:text-[#c4b5fd]">View in Applications</Link></p>} />}
  </div>;
}
