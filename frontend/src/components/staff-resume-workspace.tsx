"use client";
import { ReviewQueue } from "@/components/review-queue";
import { useEffect, useState } from "react";
import { BriefcaseBusiness, FileSearch, LayoutDashboard, RefreshCw, ShieldCheck } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { Reveal } from "@/components/ui/motion";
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
    <AppHeader caption="Application review" account={<UserMenu user={user} />} nav={[
      { href: "/staff", label: "Workspace", icon: <LayoutDashboard /> },
      { href: "/staff/vacancies", label: "Vacancies", icon: <BriefcaseBusiness /> },
      { href: "/staff/resumes", label: "Applications", icon: <FileSearch />, current: true },
    ...(user.is_admin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []),
    ]} />
    <main id="main" className="mx-auto max-w-6xl px-4 pb-16 pt-8 sm:px-6">
      <Reveal className="feature-panel relative overflow-hidden rounded-[2rem] p-7 text-white sm:p-10">
        <div aria-hidden className="pointer-events-none absolute -right-16 -top-24 size-80 rounded-full bg-violet-400/20 blur-3xl dark:hidden" />
        <p className="text-xs font-semibold uppercase tracking-[0.2em] text-violet-200">Evidence before decisions</p>
        <h1 className="relative mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">Every application. A clearer picture.</h1>
        <p className="relative mt-3 max-w-xl text-sm leading-7 text-white/70">Review applications, screening evidence and recommendations, then record your decisions.</p>
        <div className="mt-6 flex flex-wrap gap-2"><Badge className="bg-white/10 text-white ring-white/20">Assigned vacancies only</Badge><Badge className="bg-white/10 text-white ring-white/20">Human review</Badge></div>
      </Reveal>
      <div className={cn(cardClass, "mt-5 flex flex-wrap items-end gap-4 p-5")}>
        <div className="w-full min-w-0 sm:w-auto sm:flex-1"><label className="mb-2 block text-sm font-medium" htmlFor="review-vacancy">Vacancy</label>
          <select id="review-vacancy" value={vacancy ?? ""} disabled={!vacancies.length} onChange={event => changeVacancy(Number(event.target.value))} className={cn(inputClass, "h-12")}>
            {!vacancies.length && <option value="">No active assigned vacancies</option>}{vacancies.map(item => <option key={item.id} value={item.id}><span className="min-w-0 truncate">{item.title}</span>{item.is_external && <><span className="sr-only"> · </span><span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600 ring-1 ring-inset ring-slate-200 dark:bg-white/10 dark:text-white/75 dark:ring-white/15">External screening</span></>}</option>)}
          </select></div>
        <button type="button" disabled={vacancy === null} onClick={reload} className={buttonClass({ variant: "secondary", size: "lg", className: "w-full sm:w-auto" })}><RefreshCw aria-hidden />Refresh applications</button>
      </div>
      {error && <div className="mt-5"><Alert action={<button onClick={() => window.location.reload()} className="underline">Reload page</button>}>{error}</Alert></div>}
      {ready && !vacancies.length && <div className={cn(cardClass, "mt-5 p-8 text-center")}><ShieldCheck aria-hidden className="mx-auto size-10 text-brand-400" /><h2 className="mt-4 font-semibold">No vacancies assigned</h2><p className="mt-2 text-sm text-slate-500">An administrator must assign a vacancy before you can review its candidates.</p></div>}
      {!ready && !error && <p role="status" className="mt-5 flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading vacancies…</p>}
      {chosen && <ReviewQueue key={`reviews-${chosen.id}`} vacancy={chosen} refreshSignal={refresh} initialCategory={initialRecommendation} initialDecision={initialDecision}
        initialApplication={chosen.id === initialVacancy ? initialApplication : null} />}
    </main>
  </div>;
}
