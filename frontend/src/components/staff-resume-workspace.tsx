"use client";
import { ReviewQueue } from "@/components/review-queue";
import { useEffect, useRef, useState } from "react";
import { Archive, ChevronDown, Lock, RefreshCw, ShieldCheck } from "lucide-react";
import { StaffDateAndBell, StaffFrame } from "@/components/staff-frame";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { evidenceRequest as request } from "@/lib/resume-evidence";
import { setSearchParams } from "@/lib/url-state";
import type { QueueFilters } from "@/components/review-queue";

type Vacancy = { id: number; title: string; status: string; is_external?: boolean };
/** The vacancy last reviewed on this browser, for visits whose link names none (the header link). */
const LAST_VACANCY = "wehire-review-vacancy";
function remembered() { try { return Number(localStorage.getItem(LAST_VACANCY)) || null; } catch { return null; } }
function remember(id: number) { try { localStorage.setItem(LAST_VACANCY, String(id)); } catch { /* private mode: the address bar still keeps it */ } }

/** Application review: pick a vacancy, then one list of its applications and one review per application. */
export function StaffResumeWorkspace({ initialVacancy, initialApplication = null, initialRecommendation, initialDecision, initialFilters }: { initialVacancy: number | null; initialApplication?: number | null; initialRecommendation?:string; initialDecision?:string; initialFilters?: QueueFilters }) {
  const [vacancies, setVacancies] = useState<Vacancy[]>([]);
  const [vacancy, setVacancy] = useState<number | null>(null);
  const [refresh, setRefresh] = useState(0);
  // The header's vacancy picker; once it scrolls out of view, a compact copy shows at the top of the application list.
  const header = useRef<HTMLDivElement>(null);
  const [headerHidden, setHeaderHidden] = useState(false);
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
  useEffect(() => {
    const check = () => { const box = header.current?.getBoundingClientRect(); setHeaderHidden(!!box && box.bottom < 0); };
    window.addEventListener("scroll", check, { passive: true });
    window.addEventListener("resize", check);
    return () => { window.removeEventListener("scroll", check); window.removeEventListener("resize", check); };
  }, []);
  return <StaffFrame stamp={false}>
    <main id="main" className="mx-auto w-full max-w-[120rem] px-4 pb-16 pt-8 sm:px-6 lg:px-10">
      <div className="grid items-start gap-x-8 gap-y-4 lg:grid-cols-[minmax(0,1fr)_auto] 2xl:grid-cols-[minmax(0,1fr)_auto_auto]">
        <div className="min-w-0">
          <h1 className="text-3xl font-semibold tracking-tight text-slate-900 sm:text-[2.1rem]">Applications</h1>
          <p className="mt-1.5 text-[0.95rem] text-slate-500">Review screening evidence and recommendations, then record a human decision.</p>
        </div>
        <div className="hidden lg:col-start-2 lg:row-start-1 lg:block 2xl:col-start-3 2xl:self-center print:hidden">
          <StaffDateAndBell />
        </div>
        <div ref={header} className="flex w-full max-w-full items-center gap-2 sm:w-[27.25rem] lg:col-span-2 lg:justify-self-end 2xl:col-span-1 2xl:col-start-2 2xl:row-start-1 2xl:self-center">
          <VacancyPicker id="review-vacancy" vacancies={vacancies} vacancy={vacancy} onChange={changeVacancy} />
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
        vacancySlot={headerHidden ? <div className="hidden items-center gap-2 xl:flex">
          <VacancyPicker id="review-vacancy-side" compact vacancies={vacancies} vacancy={vacancy} onChange={changeVacancy} />
          <button type="button" onClick={reload} aria-label="Refresh applications" title="Refresh applications" className={buttonClass({ variant: "secondary", className: "size-10 shrink-0 rounded-full p-0" })}><RefreshCw aria-hidden /></button>
        </div> : undefined}
        {...(chosen.id === initialVacancy ? { initialCategory: initialRecommendation, initialDecision, initialApplication, initialFilters } : {})} />}
    </main>
  </StaffFrame>;
}

/** The vacancy picker: one pill with the title, an External screening badge and a chevron. compact: the smaller copy
 * at the top of the application list. */
function VacancyPicker({ id, vacancies, vacancy, onChange, compact = false }: {
  id: string; vacancies: Vacancy[]; vacancy: number | null; onChange: (value: number) => void; compact?: boolean;
}) {
  const picker = useRef<HTMLSelectElement>(null);
  const chosen = vacancies.find(item => item.id === vacancy);
  return <>
    <label htmlFor={id} className="sr-only">Vacancy</label>
    {/* One pill field: the picker, then the External badge and chevron beside it, so a long title fades out before the badge. */}
    <div onClick={event => { if (!(event.target as HTMLElement).closest("select")) picker.current?.showPicker?.(); }}
      className={cn(inputClass, "flex min-w-0 flex-1 cursor-pointer items-center gap-2 px-0 pr-3.5 focus-within:border-brand-400 focus-within:ring-4 focus-within:ring-brand-100", compact ? "h-10 text-sm" : "h-11")}>
      <select ref={picker} id={id} value={vacancy ?? ""} disabled={!vacancies.length}
        title={chosen?.is_external ? `${chosen.title} · External screening` : chosen?.title}
        onChange={event => onChange(Number(event.target.value))}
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
      {chosen?.is_external && <Badge tone="neutral" className="shrink-0 whitespace-nowrap">{compact ? "External" : "External screening"}</Badge>}
      <ChevronDown aria-hidden className="size-4 shrink-0 text-slate-500" />
    </div>
  </>;
}
