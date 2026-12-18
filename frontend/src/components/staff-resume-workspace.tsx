"use client";
import { ReviewQueue } from "@/components/review-queue";
import { useEffect, useState } from "react";
import { BriefcaseBusiness, FileSearch, LayoutDashboard, RefreshCw, ShieldCheck } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { type Identity } from "@/lib/api";
import { evidenceRequest as request } from "@/lib/resume-evidence";

type Vacancy = { id: number; title: string; status: string; is_external?: boolean };

/** Application review: pick a vacancy, then one list of its applications and one review per application. */
export function StaffResumeWorkspace({ user, initialVacancy, initialApplication = null, initialRecommendation, initialDecision }: { user: Identity; initialVacancy: number | null; initialApplication?: number | null; initialRecommendation?:string; initialDecision?:string }) {
  const [vacancies, setVacancies] = useState<Vacancy[]>([]);
  const [vacancy, setVacancy] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let cancelled = false;
    request<{ vacancies: Vacancy[] }>("/staff/access").then(data => {
      if (cancelled) return;
      // Archived vacancies are read-only history; keep them out of the review picker.
      const active = data.vacancies.filter(item => item.status !== "archived");
      setVacancies(active);
      setVacancy(active.some(item => item.id === initialVacancy) ? initialVacancy : active[0]?.id ?? null);
      setReady(true);
    }).catch(error => { if (!cancelled) setError(error.message); });
    return () => { cancelled = true; };
  }, [initialVacancy]);

  const chosen = vacancies.find(item => item.id === vacancy);
  function changeVacancy(value: number) { setVacancy(value); setError(""); }
  function reload() { setRefresh(value => value + 1); }
  return <div className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user} />} nav={[
      { href: "/staff", label: "Workspace", icon: <LayoutDashboard /> },
      { href: "/staff/vacancies", label: "Vacancies", icon: <BriefcaseBusiness /> },
      { href: "/staff/resumes", label: "Applications", icon: <FileSearch />, current: true },
    ...(user.is_admin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []),
    ]} />
    <main id="main" className="mx-auto w-full max-w-[108rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      {/* Compact header: the page title, with the vacancy picker and refresh beside it. */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">Applications</h1>
          <p className="mt-1.5 text-[0.95rem] text-slate-500">Review screening evidence and recommendations, then record a human decision.</p>
        </div>
        <div className="flex w-full items-center gap-2 sm:w-auto">
          <label htmlFor="review-vacancy" className="sr-only">Vacancy</label>
          <div className="relative min-w-0 flex-1 sm:w-96 sm:flex-none">
            <select id="review-vacancy" value={vacancy ?? ""} disabled={!vacancies.length}
              data-external={chosen?.is_external || undefined}
              title={chosen?.is_external ? `${chosen.title} · External screening` : chosen?.title}
              onChange={event => changeVacancy(Number(event.target.value))} className={cn(inputClass, "h-11 min-w-0 rounded-full")}>
              {!vacancies.length && <option value="">No active assigned vacancies</option>}
              {vacancies.map(item => <option key={item.id} value={item.id}
                data-external={item.is_external || undefined}
                aria-label={item.is_external ? `${item.title}, external screening` : undefined}>
                <span className="min-w-0 truncate">{item.title}</span>
              </option>)}
            </select>
            {chosen?.is_external && <span aria-hidden className="pointer-events-none absolute right-10 top-1/2 -translate-y-1/2">
              <Badge tone="neutral" className="whitespace-nowrap">External screening</Badge>
            </span>}
          </div>
          <button type="button" disabled={vacancy === null} onClick={reload} aria-label="Refresh applications" title="Refresh applications" className={buttonClass({ variant: "secondary", className: "size-11 shrink-0 rounded-full p-0" })}><RefreshCw aria-hidden /></button>
        </div>
      </div>
      {error && <div className="mt-5"><Alert action={<button onClick={() => window.location.reload()} className="underline">Reload page</button>}>{error}</Alert></div>}
      {ready && !vacancies.length && <div className={cn(cardClass, "mt-5 p-8 text-center")}><ShieldCheck aria-hidden className="mx-auto size-10 text-brand-400" /><h2 className="mt-4 font-semibold">No vacancies assigned</h2><p className="mt-2 text-sm text-slate-500">An administrator must assign a vacancy before you can review its candidates.</p></div>}
      {!ready && !error && <p role="status" className="mt-5 flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading vacancies…</p>}
      {chosen && <ReviewQueue key={`reviews-${chosen.id}`} vacancy={chosen} refreshSignal={refresh} initialCategory={initialRecommendation} initialDecision={initialDecision}
        initialApplication={chosen.id === initialVacancy ? initialApplication : null} />}
    </main>
  </div>;
}
