"use client";
import { ReviewQueue } from "@/components/review-queue";
import { useEffect, useRef, useState } from "react";
import { Archive, BriefcaseBusiness, CalendarClock, ChevronDown, FileSearch, LayoutDashboard, Lock, RefreshCw, ShieldCheck } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { UserMenu } from "@/components/user-menu";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { type Identity } from "@/lib/api";
import { evidenceRequest as request } from "@/lib/resume-evidence";
import { setSearchParams } from "@/lib/url-state";
import type { QueueFilters } from "@/components/review-queue";

type Vacancy = { id: number; title: string; status: string; is_external?: boolean };
/** The vacancy last reviewed on this browser, for visits whose link names none (the header link). */
const LAST_VACANCY = "wehire-review-vacancy";
function remembered() { try { return Number(localStorage.getItem(LAST_VACANCY)) || null; } catch { return null; } }
function remember(id: number) { try { localStorage.setItem(LAST_VACANCY, String(id)); } catch { /* private mode: the address bar still keeps it */ } }

/** Application review: pick a vacancy, then one list of its applications and one review per application. */
export function StaffResumeWorkspace({ user, initialVacancy, initialApplication = null, initialRecommendation, initialDecision, initialFilters }: { user: Identity; initialVacancy: number | null; initialApplication?: number | null; initialRecommendation?:string; initialDecision?:string; initialFilters?: QueueFilters }) {
  const [vacancies, setVacancies] = useState<Vacancy[]>([]);
  const [vacancy, setVacancy] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  const picker = useRef<HTMLSelectElement>(null);
  const [error, setError] = useState("");
  const [ready, setReady] = useState(false);
  // A link named a vacancy this page cannot open: say why instead of quietly showing another vacancy.
  const [blocked, setBlocked] = useState<"unassigned" | "archived" | null>(null);

  useEffect(() => {
    let cancelled = false;
    request<{ vacancies: Vacancy[] }>("/staff/access").then(data => {
      if (cancelled) return;
      // Archived vacancies are read-only history; keep them out of the review picker.
      const active = data.vacancies.filter(item => item.status !== "archived");
      setVacancies(active);
      const linked = initialVacancy === null ? undefined : data.vacancies.find(item => item.id === initialVacancy);
      const reason = initialVacancy === null ? null : !linked ? "unassigned" : linked.status === "archived" ? "archived" : null;
      setBlocked(reason);
      const last = remembered();
      const shown = reason ? null : initialVacancy ?? (active.some(item => item.id === last) ? last : active[0]?.id ?? null);
      setVacancy(shown);
      // Name the vacancy shown in the address bar, so a reload stays on it instead of the first one.
      if (shown !== null) { remember(shown); if (shown !== initialVacancy) setSearchParams({ vacancy_id: shown }); }
      setReady(true);
    }).catch(error => { if (!cancelled) setError(error.message); });
    return () => { cancelled = true; };
  }, [initialVacancy]);

  const chosen = vacancies.find(item => item.id === vacancy);
  function changeVacancy(value: number) {
    setVacancy(value); setBlocked(null); setError(""); remember(value);
    // A new vacancy starts unfiltered on its first application; links for the old one no longer apply.
    setSearchParams({ vacancy_id: value, application_id: null, recommendation: null, decision: null, level: null, below: null, q: null });
  }
  function reload() { setRefresh(value => value + 1); }
  return <div className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user} />} nav={[
      { href: "/staff", label: "Workspace", icon: <LayoutDashboard /> },
      { href: "/staff/vacancies", label: "Vacancies", icon: <BriefcaseBusiness /> },
      { href: "/staff/resumes", label: "Applications", icon: <FileSearch />, current: true },
      { href: "/staff/interviews", label: "Interviews", icon: <CalendarClock /> },
    ...(user.is_admin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []),
    ]} />
    <main id="main" className="mx-auto w-full max-w-[96rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      {/* Compact header: the page title, with the vacancy picker and refresh beside it. */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">Applications</h1>
          <p className="mt-1.5 text-[0.95rem] text-slate-500">Review screening evidence and recommendations, then record a human decision.</p>
        </div>
        <div className="flex w-full items-center gap-2 sm:w-auto">
          <label htmlFor="review-vacancy" className="sr-only">Vacancy</label>
          {/* One pill field: the picker, then the External badge and chevron beside it, so a long title fades out before the badge. */}
          <div onClick={event => { if (!(event.target as HTMLElement).closest("select")) picker.current?.showPicker?.(); }}
            className={cn(inputClass, "flex h-11 min-w-0 flex-1 cursor-pointer items-center gap-2 px-0 pr-3.5 focus-within:border-brand-400 focus-within:ring-4 focus-within:ring-brand-100 sm:w-96 sm:flex-none")}>
            <select ref={picker} id="review-vacancy" value={vacancy ?? ""} disabled={!vacancies.length}
              title={chosen?.is_external ? `${chosen.title} · External screening` : chosen?.title}
              onChange={event => changeVacancy(Number(event.target.value))}
              // Inline styles: the global select rules (chevron, right padding, open ring) are unlayered and would outrank utilities.
              style={{ paddingLeft: 0, paddingRight: "0.25rem", backgroundImage: "none", border: 0, boxShadow: "none", minHeight: 0 }}
              className="h-full min-w-0 flex-1 cursor-pointer rounded-l-full bg-transparent outline-none [mask-image:linear-gradient(to_right,#000_calc(100%-1.5rem),transparent)]">
              {!vacancies.length && <option value="">No active vacancies</option>}
              {vacancies.length > 0 && vacancy === null && <option value="" disabled>Choose a vacancy</option>}
              {vacancies.map(item => <option key={item.id} value={item.id}
                data-external={item.is_external || undefined}
                aria-label={item.is_external ? `${item.title}, external screening` : undefined}>
                <span className="min-w-0 truncate">{item.title}</span>
              </option>)}
            </select>
            {chosen?.is_external && <Badge tone="neutral" className="shrink-0 whitespace-nowrap">External screening</Badge>}
            <ChevronDown aria-hidden className="size-4 shrink-0 text-slate-500" />
          </div>
          <button type="button" disabled={vacancy === null} onClick={reload} aria-label="Refresh applications" title="Refresh applications" className={buttonClass({ variant: "secondary", className: "size-11 shrink-0 rounded-full p-0" })}><RefreshCw aria-hidden /></button>
        </div>
      </div>
      {error && <div className="mt-5"><Alert action={<button onClick={() => window.location.reload()} className="underline">Reload page</button>}>{error}</Alert></div>}
      {ready && blocked && <div role="alert" className={cn(cardClass, "mt-5 p-8 text-center sm:py-12")}>
        <span aria-hidden className="mx-auto grid size-12 place-items-center rounded-2xl bg-amber-50 text-amber-700 ring-1 ring-amber-200/70 dark:bg-amber-400/10 dark:text-amber-300 dark:ring-amber-300/20 [&_svg]:size-5">{blocked === "archived" ? <Archive /> : <Lock />}</span>
        <h2 className="mt-4 font-semibold">{blocked === "archived" ? "This vacancy is archived" : "You do not have access to this vacancy"}</h2>
        <p className="mx-auto mt-2 max-w-md text-sm leading-6 text-slate-500">{blocked === "archived"
          ? "Archived vacancies are kept as read-only history, so their applications cannot be reviewed here."
          : "Hiring managers can open only the vacancies they created. Ask HR if you need to see this one."}</p>
        <div className="mt-6 flex flex-wrap justify-center gap-3">
          {vacancies.length > 0 && <button type="button" onClick={() => changeVacancy(vacancies[0].id)} className={buttonClass({ variant: "secondary" })}>Open my vacancies</button>}
        </div>
      </div>}
      {ready && !vacancies.length && !blocked && <div className={cn(cardClass, "mt-5 p-8 text-center")}><ShieldCheck aria-hidden className="mx-auto size-10 text-brand-400" /><h2 className="mt-4 font-semibold">No active vacancies</h2><p className="mt-2 text-sm text-slate-500">Create a vacancy in the vacancy studio to start receiving and reviewing applications.</p></div>}
      {!ready && !error && <p role="status" className="mt-5 flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading vacancies…</p>}
      {/* The link's filters and application belong to the vacancy it named, not to one picked afterwards. */}
      {chosen && <ReviewQueue key={`reviews-${chosen.id}`} vacancy={chosen} refreshSignal={refresh}
        {...(chosen.id === initialVacancy ? { initialCategory: initialRecommendation, initialDecision, initialApplication, initialFilters } : {})} />}
    </main>
  </div>;
}
