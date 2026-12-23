"use client";

import Link from "next/link";
import { createPortal } from "react-dom";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AnimatePresence, motion } from "motion/react";
import { FileText, Search, UsersRound, X } from "lucide-react";
import { Alert, Skeleton, Spinner } from "@/components/ui/feedback";
import { CandidatePhoto } from "@/components/ui/candidate-photo";
import { buttonClass, cn, inputClass } from "@/components/ui/styles";
import { ProfileView, RecommendationBadge, muted } from "@/components/candidate-profile";
import { candidateApi, profileHref, reviewHref, shortDate, yearsText, type CandidateProfile, type CandidateRow, type CandidateScope } from "@/lib/candidates";

function haystack(row: CandidateRow) {
  return [row.name, row.email, row.headline?.title, row.headline?.employer, row.education?.institution, row.education?.qualification, ...row.skills, ...row.vacancies]
    .filter(Boolean).join(" ").toLowerCase();
}

/** The profile, sliding in from the right over the list; "Open full profile" opens the same layout as its own page. */
function Drawer({ row, scope, onClose }: { row: CandidateRow; scope: CandidateScope; onClose: () => void }) {
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [error, setError] = useState("");
  const panel = useRef<HTMLElement>(null);
  useEffect(() => {
    let live = true;
    candidateApi.get(row.id, scope).then(p => { if (live) setProfile(p); }, e => { if (live) setError(e instanceof Error ? e.message : "The profile could not be loaded."); });
    return () => { live = false; };
  }, [row.id, scope]);
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // Focus the panel, not the close button, so no focus ring shows on open; Tab still reaches every control.
    panel.current?.focus({ preventScroll: true });
    const key = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); previous?.focus(); };
  }, [onClose]);

  const shown = profile && profile.id === row.id ? profile : null;
  return <>
    <motion.div aria-hidden initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}
      onClick={onClose} className="fixed inset-0 z-40 bg-[rgb(12_8_14/0.18)]" />
    <motion.aside ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-label={`${row.name}, profile`}
      initial={{ x: "105%" }} animate={{ x: 0 }} exit={{ x: "105%", transition: { duration: 0.18 } }} transition={{ type: "spring", stiffness: 340, damping: 36 }}
      className="fixed inset-y-2 right-2 z-50 w-[min(62rem,calc(100vw-1rem))] overflow-hidden outline-none rounded-[1.75rem] bg-white shadow-[-24px_0_70px_-24px_rgb(40_10_90/0.45)] ring-1 ring-slate-200/70 dark:bg-[#1d1b22] dark:ring-white/10">
      <button type="button" onClick={onClose} aria-label="Close profile"
        className="absolute top-5 right-5 z-10 grid size-9 place-items-center rounded-full bg-white/15 text-white backdrop-blur-sm transition hover:bg-white/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white active:scale-95"><X aria-hidden className="size-[18px]" /></button>
      <div className="h-full overflow-y-auto overscroll-contain">
        {shown ? <ProfileView profile={shown} scope={scope} inPanel
          band={<p className="pr-12 text-[13px] text-white/75">{scope === "admin" ? "Candidate profiles" : "Candidates"} <span aria-hidden>/</span> <span className="text-white">{shown.name}</span></p>}
          actions={<>
            {shown.review && <Link href={reviewHref(shown.review)} className={buttonClass({ variant: "secondary", size: "sm" })}><FileText data-button-icon aria-hidden />Resume review</Link>}
            <Link href={profileHref(row.id, scope)} className={buttonClass({ size: "sm" })}>Open full profile</Link>
          </>} />
          : <>
            <div className="h-[6.5rem] bg-linear-120 from-[#6d4ae0] via-[#4c2fb8] to-[#3a2391]" />
            <div className="px-6 sm:px-8">
              <p className="mt-6 text-xl font-semibold text-slate-900 dark:text-white">{row.name}</p>
              {error ? <Alert className="mt-4">{error}</Alert> : <div className={cn("mt-4 flex items-center gap-2 text-sm", muted)}><Spinner />Loading the profile…</div>}
            </div>
          </>}
      </div>
    </motion.aside>
  </>;
}

export function CandidatesDirectory({ scope = "staff" }: { scope?: CandidateScope }) {
  const [rows, setRows] = useState<CandidateRow[] | null>(null);
  const [limited, setLimited] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [vacancy, setVacancy] = useState("");
  const [open, setOpen] = useState<CandidateRow | null>(null);
  const load = useCallback(() => candidateApi.list(scope).then(data => { setRows(data.items); setLimited(data.limited); }, e => setError(e instanceof Error ? e.message : "Candidates could not be loaded.")), [scope]);
  useEffect(() => { void load(); }, [load]);
  const closeDrawer = useCallback(() => setOpen(null), []);

  const vacancies = useMemo(() => [...new Set((rows ?? []).flatMap(r => r.vacancies))].sort(), [rows]);
  const index = useMemo(() => new Map((rows ?? []).map(r => [r.id, haystack(r)])), [rows]);
  const shown = useMemo(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return (rows ?? []).filter(r => (!vacancy || r.vacancies.includes(vacancy)) && words.every(w => index.get(r.id)?.includes(w)));
  }, [rows, query, vacancy, index]);

  if (error) return <Alert className="mt-6" action={<button type="button" onClick={() => { setError(""); void load(); }} className={buttonClass({ variant: "secondary", size: "sm" })}>Try again</button>}>{error}</Alert>;

  return <div className="mt-6 overflow-hidden rounded-[1.75rem] bg-white ring-1 ring-inset ring-slate-200/80 dark:bg-[#1d1b22] dark:ring-white/10">
    <div className="flex flex-col gap-2.5 border-b border-slate-200/80 p-4 sm:flex-row sm:items-center dark:border-white/10">
      <label className="relative min-w-0 flex-1">
        <span className="sr-only">Search candidates</span>
        <Search aria-hidden className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" />
        <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search by name, skill, company or university" className={cn(inputClass, "h-11 pl-11 text-[14px]")} />
      </label>
      <label className="sm:w-64">
        <span className="sr-only">Vacancy</span>
        <select value={vacancy} onChange={e => setVacancy(e.target.value)} className={cn(inputClass, "h-11 text-[14px]")}>
          <option value="">All external vacancies</option>
          {vacancies.map(v => <option key={v} value={v}>{v}</option>)}
        </select>
      </label>
    </div>

    {rows === null ? <div className="space-y-2 p-4">{[0, 1, 2, 3].map(i => <Skeleton key={i} className="h-14 rounded-2xl" />)}</div>
      : rows.length === 0 ? <div className="grid place-items-center px-6 py-16 text-center">
        <UsersRound aria-hidden className="size-8 text-[#7b5cf0]" />
        <p className="mt-3 font-semibold text-slate-900 dark:text-white">No external candidates yet</p>
        <p className={cn("mt-1 max-w-md text-sm", muted)}>{scope === "admin" ? "People appear here once resumes are uploaded to an external vacancy." : "People appear here once their resumes are uploaded to an external vacancy you work on."}</p>
        <Link href="/staff/vacancies" className={buttonClass({ variant: "secondary", size: "sm", className: "mt-5" })}>Go to Vacancies</Link>
      </div>
      : <div className="overflow-x-auto">
        <table className="w-full min-w-[56rem] text-left text-[13.5px]">
          <thead><tr className={cn("text-xs", muted)}>
            {["Name", "Current or last role", "Years in field", "Education", "Skills", "Last screened"].map(h => <th key={h} scope="col" className="px-4 py-3 font-semibold first:pl-5">{h}</th>)}
          </tr></thead>
          <tbody>
            {shown.map(row => <tr key={row.id} onClick={() => setOpen(row)} className={cn("cursor-pointer border-t border-slate-200/80 transition hover:bg-[#faf8ff] dark:border-white/10 dark:hover:bg-white/[0.03]", open?.id === row.id && "bg-[#f3efff] dark:bg-[#a594ff]/10")}>
              <td className="py-3 pr-4 pl-5">
                <div className="flex items-center gap-3">
                  <CandidatePhoto applicationId={row.id} email={row.email ?? row.name} scope={scope} size="sm" />
                  <div className="min-w-0">
                    <button type="button" onClick={e => { e.stopPropagation(); setOpen(row); }} className="block max-w-[14rem] truncate text-left font-semibold text-slate-900 hover:underline dark:text-white">{row.name}</button>
                    <p className={cn("max-w-[14rem] truncate text-xs", muted)}>{row.applications > 1 ? `${row.applications} uploads · ${row.vacancies.length} ${row.vacancies.length === 1 ? "vacancy" : "vacancies"}` : row.vacancies[0]}</p>
                  </div>
                </div>
              </td>
              <td className="max-w-[16rem] px-4 py-3">{row.read ? <>
                <p className="truncate font-semibold text-slate-900 dark:text-white">{row.headline?.title || <span className={cn("font-normal", muted)}>Not stated</span>}</p>
                {row.headline?.employer && <p className={cn("truncate text-xs", muted)}>{row.headline.current ? "" : "Until recently · "}{row.headline.employer}</p>}
              </> : <span className={cn("text-xs", muted)}>Resume not read yet</span>}</td>
              <td className="px-4 py-3 tabular-nums" title={row.field_years != null ? `Years in the field of ${row.years_for}` : `Not judged for ${row.years_for} yet`}><span className="font-semibold text-slate-900 dark:text-white">{yearsText(row.field_years)}</span>{row.field_years != null && <span className={cn("ml-1 text-xs", muted)}>yrs</span>}</td>
              <td className="max-w-[15rem] px-4 py-3"><p className="truncate font-semibold text-slate-900 dark:text-white">{row.education?.institution || <span className={cn("font-normal", muted)}>–</span>}</p>
                {row.education?.qualification && <p className={cn("truncate text-xs", muted)}>{row.education.qualification}</p>}</td>
              <td className="max-w-[14rem] px-4 py-3"><p className="truncate font-medium text-slate-800 dark:text-[#ece8f3]">{row.skills.slice(0, 3).join(", ") || <span className={cn("font-normal", muted)}>–</span>}</p>
                {row.skills.length > 3 && <p className={cn("text-xs", muted)}>+{row.skills.length - 3} more</p>}</td>
              <td className="px-4 py-3 whitespace-nowrap"><p className="font-medium tabular-nums text-slate-800 dark:text-[#ece8f3]">{shortDate(row.last_screened)}</p><RecommendationBadge value={row.recommendation} /></td>
            </tr>)}
          </tbody>
        </table>
        {shown.length === 0 && <p className={cn("px-5 py-10 text-center text-sm", muted)}>No one matches. Try another name, skill or vacancy.</p>}
      </div>}
    {rows && rows.length > 0 && <p className={cn("border-t border-slate-200/80 px-5 py-3 text-xs dark:border-white/10", muted)}>
      {shown.length === rows.length ? `${rows.length} ${rows.length === 1 ? "person" : "people"}` : `${shown.length} of ${rows.length} people`}. Uploads with the same email are shown as one person.{limited ? " Showing the newest 1,000 uploads." : ""}</p>}

    {/* rows only load in the browser, so document exists once they do */}
    {rows && createPortal(<AnimatePresence>{open && <Drawer key="drawer" row={open} scope={scope} onClose={closeDrawer} />}</AnimatePresence>, document.body)}
  </div>;
}
