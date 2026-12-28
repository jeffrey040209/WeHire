"use client";

import Link from "next/link";
import { createPortal } from "react-dom";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { ChevronDown, FileText, Search, UsersRound, X } from "lucide-react";
import { Alert, Skeleton, Spinner } from "@/components/ui/feedback";
import { CandidatePhoto } from "@/components/ui/candidate-photo";
import { buttonClass, cn, inputClass } from "@/components/ui/styles";
import { ProfileView, RecommendationBadge, muted } from "@/components/candidate-profile";
import { AttachmentCards } from "@/components/assistant/attachment-cards";
import { FitPill, MatchBar, NOT_READY, WhyMatch, matchApi, scored, useMatches, type Fit, type MatchItem, type Matchable } from "@/components/talent-matches";
import { candidateApi, profileHref, reviewHref, shortDate, yearsText, type CandidateProfile, type CandidateRow, type CandidateScope } from "@/lib/candidates";
import { setSearchParams } from "@/lib/url-state";

function haystack(row: CandidateRow) {
  return [row.name, row.email, row.headline?.title, row.headline?.employer, row.education?.institution, row.education?.qualification, ...row.skills, ...row.vacancies]
    .filter(Boolean).join(" ").toLowerCase();
}

/** A match to show beside the profile: the result and the vacancy it was matched to. */
type Match = { item: MatchItem; title: string };

/** The profile, sliding in from the right over the list; "Open full profile" opens the same layout as its own page.
 * A matched portal applicant has no profile here (the page lists uploaded resumes), so only the match is shown. */
function Drawer({ row, match, scope, onClose }: { row: CandidateRow | null; match: Match | null; scope: CandidateScope; onClose: () => void }) {
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [error, setError] = useState("");
  const panel = useRef<HTMLElement>(null);
  const id = row?.id;
  const name = row?.name ?? match?.item.name ?? "";
  useEffect(() => {
    if (!id) return;
    let live = true;
    candidateApi.get(id, scope).then(p => { if (live) setProfile(p); }, e => { if (live) setError(e instanceof Error ? e.message : "The profile could not be loaded."); });
    return () => { live = false; };
  }, [id, scope]);
  useEffect(() => {
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // Focus the panel, not the close button, so no focus ring shows on open; Tab still reaches every control.
    panel.current?.focus({ preventScroll: true });
    const key = (event: KeyboardEvent) => { if (event.key === "Escape") onClose(); };
    window.addEventListener("keydown", key);
    return () => { window.removeEventListener("keydown", key); previous?.focus(); };
  }, [onClose]);

  const shown = profile && profile.id === id ? profile : null;
  const why = match && <WhyMatch item={match.item} title={match.title} />;
  return <>
    <motion.div aria-hidden initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }}
      onClick={onClose} className="fixed inset-0 z-40 bg-[rgb(12_8_14/0.18)]" />
    <motion.aside ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-label={`${name}, profile`}
      initial={{ x: "105%" }} animate={{ x: 0 }} exit={{ x: "105%", transition: { duration: 0.18 } }} transition={{ type: "spring", stiffness: 340, damping: 36 }}
      className="fixed inset-y-2 right-2 z-50 w-[min(74rem,calc(100vw-1rem))] overflow-hidden outline-none rounded-[1.75rem] bg-white shadow-[-24px_0_70px_-24px_rgb(40_10_90/0.45)] ring-1 ring-slate-200/70 dark:bg-[#1d1b22] dark:ring-white/10">
      <button type="button" onClick={onClose} aria-label="Close profile"
        className="absolute top-5 right-5 z-10 grid size-9 place-items-center rounded-full bg-white/15 text-white backdrop-blur-sm transition hover:bg-white/30 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-white active:scale-95"><X aria-hidden className="size-[18px]" /></button>
      <div className="h-full overflow-y-auto overscroll-contain">
        {!row && match ? <>
          <div className="bg-linear-120 from-[#6d4ae0] via-[#4c2fb8] to-[#3a2391] px-6 pt-5 pb-7 text-white sm:px-8">
            <p className="pr-12 text-[13px] text-white/75">Candidates <span aria-hidden>/</span> <span className="text-white">{name}</span></p>
            <div className="mt-4 flex items-center gap-4">
              <CandidatePhoto applicationId={match.item.application_id} email={name} scope={scope} size="lg" className="rounded-full ring-4 ring-white/25" />
              <div className="min-w-0"><p className="truncate text-2xl font-semibold">{name}</p><p className="mt-0.5 text-sm text-white/80">Applied through the candidate portal</p></div>
            </div>
          </div>
          <div className="px-6 py-6 sm:px-8">
            {why}
            {match.item.attachments.length > 0 && <AttachmentCards attachments={match.item.attachments} />}
          </div>
        </> : shown ? <ProfileView profile={shown} scope={scope} inPanel lead={why}
          band={<p className="pr-12 text-[13px] text-white/75">{scope === "admin" ? "Candidate profiles" : "Candidates"} <span aria-hidden>/</span> <span className="text-white">{shown.name}</span></p>}
          actions={<>
            {shown.review && <Link href={reviewHref(shown.review)} className={buttonClass({ variant: "secondary", size: "sm" })}><FileText data-button-icon aria-hidden />Resume review</Link>}
            <Link href={profileHref(shown.id, scope)} className={buttonClass({ size: "sm" })}>Open full profile</Link>
          </>} />
          : <>
            <div className="h-[6.5rem] bg-linear-120 from-[#6d4ae0] via-[#4c2fb8] to-[#3a2391]" />
            <div className="px-6 sm:px-8">
              <p className="mt-6 text-xl font-semibold text-slate-900 dark:text-white">{name}</p>
              {error ? <Alert className="mt-4">{error}</Alert> : <div className={cn("mt-4 flex items-center gap-2 text-sm", muted)}><Spinner />Loading the profile…</div>}
            </div>
          </>}
      </div>
    </motion.aside>
  </>;
}

/** A table row: someone from the directory, a match (when matching to a vacancy), or both. */
type Line = { key: string; row: CandidateRow | null; item: MatchItem | null };

function NameCell({ line, scope, onOpen }: { line: Line; scope: CandidateScope; onOpen: () => void }) {
  const { row, item } = line;
  const name = row?.name ?? item?.name ?? "";
  const sub = row ? (row.applications > 1 ? `${row.applications} uploads · ${row.vacancies.length} ${row.vacancies.length === 1 ? "vacancy" : "vacancies"}` : row.vacancies[0]) : "Applied through the candidate portal";
  return <td className="py-3 pr-4 pl-5">
    <div className="flex items-center gap-3">
      <CandidatePhoto applicationId={row?.id ?? item!.application_id} email={row?.email ?? name} scope={scope} size="sm" />
      <div className="min-w-0">
        <button type="button" onClick={e => { e.stopPropagation(); onOpen(); }} className="block max-w-[14rem] truncate text-left font-semibold text-slate-900 hover:underline dark:text-white">{name}</button>
        <p className={cn("max-w-[14rem] truncate text-xs", muted)}>{sub}</p>
      </div>
    </div>
  </td>;
}

function DirectoryCells({ row }: { row: CandidateRow }) {
  return <>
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
  </>;
}

export function CandidatesDirectory({ scope = "staff" }: { scope?: CandidateScope }) {
  const [rows, setRows] = useState<CandidateRow[] | null>(null);
  const [limited, setLimited] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [vacancy, setVacancy] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  // Matching people to a vacancy's approved scorecard; ?match=<vacancy id> opens it (the assistant links here).
  const params = useSearchParams();
  const [matchId, setMatchId] = useState(() => Number(params.get("match")) || 0);
  const [matchable, setMatchable] = useState<Matchable[]>([]);
  const [listedPool, setListedPool] = useState<number | null>(null);
  const [fit, setFit] = useState<Fit | "all">("all");
  const load = useCallback(() => candidateApi.list(scope).then(data => { setRows(data.items); setLimited(data.limited); }, e => setError(e instanceof Error ? e.message : "Candidates could not be loaded.")), [scope]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (scope !== "staff") return;
    let live = true;
    // Matching is optional: if the list cannot load, the page works as a plain directory.
    matchApi.vacancies().then(data => { if (live) { setMatchable(data.enabled ? data.items : []); setListedPool(data.pool); } }, () => undefined);
    return () => { live = false; };
  }, [scope]);
  const closeDrawer = useCallback(() => setOpen(null), []);
  const target = matchable.find(v => v.vacancy_id === matchId) ?? null;
  const matches = useMatches(target);
  // People a search can find now; the run's count is newer than the one listed with the vacancies.
  const pool = matches.detail?.pool ?? listedPool;
  function chooseMatch(id: number) {
    setMatchId(id); setFit("all"); setOpen(null);
    setSearchParams({ match: id || null });
  }

  const vacancies = useMemo(() => [...new Set((rows ?? []).flatMap(r => r.vacancies))].sort(), [rows]);
  const index = useMemo(() => new Map((rows ?? []).map(r => [r.id, haystack(r)])), [rows]);
  const lines = useMemo<Line[]>(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    const found = (text: string | undefined) => words.every(w => text?.includes(w));
    if (!target) return (rows ?? []).filter(r => (!vacancy || r.vacancies.includes(vacancy)) && found(index.get(r.id)))
      .map(row => ({ key: `row:${row.id}`, row, item: null }));
    // Matching: the matched people, best first, kept to the chosen source vacancy and the search words.
    const byPerson = new Map((rows ?? []).map(r => [r.person, r]));
    return (matches.detail?.items ?? []).map(item => ({ key: `match:${item.id}`, row: byPerson.get(item.person) ?? null, item }))
      .filter(({ row, item }) => (!vacancy || Boolean(row?.vacancies.includes(vacancy))) && found(row ? index.get(row.id) : item!.name.toLowerCase()));
  }, [rows, query, vacancy, index, target, matches.detail]);
  const counts = useMemo(() => {
    const out: Record<Fit, number> = { strong_potential: 0, potential_fit: 0, limited_fit: 0 };
    for (const { item } of lines) if (item && scored(item)) out[item.category as Fit] += 1;
    return out;
  }, [lines]);
  const shown = target && fit !== "all" ? lines.filter(({ item }) => item && scored(item) && item.category === fit) : lines;
  const opened = lines.find(line => line.key === open) ?? null;
  const heads = ["Name", ...(target ? ["Fit"] : []), "Current or last role", "Years in field", "Education", "Skills", "Last screened"];

  if (error) return <Alert className="mt-6" action={<button type="button" onClick={() => { setError(""); void load(); }} className={buttonClass({ variant: "secondary", size: "sm" })}>Try again</button>}>{error}</Alert>;

  const people = (n: number) => `${n} ${n === 1 ? "person" : "people"}`;
  const footer = target
    ? `${people(shown.length)}${vacancy ? ` from ${vacancy}` : ""} matched to ${target.title}. The closest five resumes are checked each time, and people already in ${target.title} are left out.`
    : `${shown.length === (rows ?? []).length ? people(shown.length) : `${shown.length} of ${(rows ?? []).length} people`}. Uploads with the same email are shown as one person.${limited ? " Showing the newest 1,000 uploads." : ""}`;

  return <div className="mt-6 overflow-hidden rounded-[1.75rem] bg-white ring-1 ring-inset ring-slate-200/80 dark:bg-[#1d1b22] dark:ring-white/10">
    <div className="flex flex-col gap-2.5 border-b border-slate-200/80 p-4 sm:flex-row sm:items-center dark:border-white/10">
      <label className="relative min-w-0 flex-1">
        <span className="sr-only">Search candidates</span>
        <Search aria-hidden className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" />
        <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search by name, skill, company or university" className={cn(inputClass, "h-11 pl-11 text-[14px]")} />
      </label>
      <label className="sm:w-64">
        <span className="sr-only">Uploaded to</span>
        <select value={vacancy} onChange={e => setVacancy(e.target.value)} className={cn(inputClass, "h-11 text-[14px]")}>
          <option value="">All external vacancies</option>
          {vacancies.map(v => <option key={v} value={v}>{v}</option>)}
        </select>
      </label>
      {matchable.length > 0 && <>
        <span aria-hidden className="hidden h-7 w-px bg-slate-200 sm:block dark:bg-white/10" />
        <label className="relative sm:w-64">
          <span className="sr-only">Match to a vacancy</span>
          <UsersRound aria-hidden className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-[#6d4ae0] dark:text-[#c9bcff]" />
          <select value={target ? target.vacancy_id : 0} onChange={e => chooseMatch(Number(e.target.value))} title={target ? `Match to: ${target.title}` : undefined}
            className={cn(inputClass, "h-11 pl-11 text-[14px]")}>
            <option value={0}>Match to a vacancy…</option>
            {matchable.map(v => <option key={v.vacancy_id} value={v.vacancy_id}>Match to: {v.title}</option>)}
          </select>
          {/* A long vacancy name fades out before the chevron, in the field's colour as it shows on this card
              (white; the dark field over the dark card). The fade covers the select's own chevron, so it draws the same one. */}
          {target && <span aria-hidden className="pointer-events-none absolute inset-y-px right-px flex w-[5.5rem] items-center justify-end rounded-r-full bg-linear-to-r from-white/0 via-white via-50% to-white pr-[calc(1.05rem-1px)] text-[#46404d] dark:from-[#29282e]/0 dark:via-[#29282e] dark:to-[#29282e] dark:text-[#cfc7d6]">
            <ChevronDown className="size-[1.1rem]" strokeWidth={2.2} />
          </span>}
        </label>
      </>}
    </div>

    <AnimatePresence initial={false}>{target && <motion.div key={target.vacancy_id} initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: "auto" }} exit={{ opacity: 0, height: 0 }} transition={{ duration: 0.2 }} className="overflow-hidden">
      <MatchBar target={target} matches={matches} fit={fit} onFit={setFit} counts={counts} total={lines.length} pool={pool} />
    </motion.div>}</AnimatePresence>

    {rows === null ? <div className="space-y-2 p-4">{[0, 1, 2, 3].map(i => <Skeleton key={i} className="h-14 rounded-2xl" />)}</div>
      : rows.length === 0 && !target ? <div className="grid place-items-center px-6 py-16 text-center">
        <UsersRound aria-hidden className="size-8 text-[#7b5cf0]" />
        <p className="mt-3 font-semibold text-slate-900 dark:text-white">No external candidates yet</p>
        <p className={cn("mt-1 max-w-md text-sm", muted)}>{scope === "admin" ? "People appear here once resumes are uploaded to an external vacancy." : "People appear here once their resumes are uploaded to an external vacancy you work on."}</p>
        <Link href="/staff/vacancies" className={buttonClass({ variant: "secondary", size: "sm", className: "mt-5" })}>Go to Vacancies</Link>
      </div>
      : <div className="overflow-x-auto">
        <table className={cn("w-full text-left text-[13.5px]", target ? "min-w-[62rem]" : "min-w-[56rem]")}>
          <thead><tr className={cn("text-xs", muted)}>
            {heads.map(h => <th key={h} scope="col" className="px-4 py-3 font-semibold first:pl-5">{h}</th>)}
          </tr></thead>
          <tbody>
            {shown.map(line => <tr key={line.key} onClick={() => setOpen(line.key)} className={cn("cursor-pointer border-t border-slate-200/80 transition hover:bg-[#faf8ff] dark:border-white/10 dark:hover:bg-white/[0.03]", open === line.key && "bg-[#f3efff] dark:bg-[#a594ff]/10")}>
              <NameCell line={line} scope={scope} onOpen={() => setOpen(line.key)} />
              {target && <td className="px-4 py-3">{line.item && <FitPill item={line.item} />}</td>}
              {line.row ? <DirectoryCells row={line.row} />
                : <td colSpan={5} className={cn("px-4 py-3 text-xs", muted)}>Not an uploaded resume, so only the match is shown. Open to see why they match.</td>}
            </tr>)}
          </tbody>
        </table>
        {shown.length === 0 && (!target || !matches.loading) && <p className={cn("px-5 py-10 text-center text-sm", muted)}>{
          !target ? "No one matches. Try another name, skill or vacancy."
            : !matches.detail ? (pool === 0 ? NOT_READY : `Find matches to see who in your talent pool fits ${target.title}.`)
            : matches.running ? "Reading resumes for the closest people…"
            : matches.detail.items.length === 0 ? (pool === 0 ? NOT_READY : `No one in your talent pool is close enough to ${target.title}. People already in ${target.title} are left out.`)
            : "No match fits these filters. Try another fit, name or vacancy."}</p>}
      </div>}
    {rows && (rows.length > 0 || target) && <p className={cn("border-t border-slate-200/80 px-5 py-3 text-xs dark:border-white/10", muted)}>{footer}</p>}

    {/* rows only load in the browser, so document exists once they do */}
    {rows && createPortal(<AnimatePresence>{opened && <Drawer key={opened.key} row={opened.row} scope={scope} onClose={closeDrawer}
      match={opened.item && target ? { item: opened.item, title: target.title } : null} />}</AnimatePresence>, document.body)}
  </div>;
}
