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

/** A table row: someone from the directory, a match, or both (a matched portal applicant has no directory row). */
type Line = { key: string; row: CandidateRow | null; item: MatchItem | null };

/** A long vacancy name fades out before the chevron, in the field's colour as it shows on a card (white; the dark
 *  field over the dark card). The fade covers the select's own chevron, so it draws the same one. */
function SelectFade() {
  return <span aria-hidden className="pointer-events-none absolute inset-y-px right-px flex w-[5.5rem] items-center justify-end rounded-r-full bg-linear-to-r from-white/0 via-white via-50% to-white pr-[calc(1.05rem-1px)] text-[#46404d] dark:from-[#29282e]/0 dark:via-[#29282e] dark:to-[#29282e] dark:text-[#cfc7d6]">
    <ChevronDown className="size-[1.1rem]" strokeWidth={2.2} />
  </span>;
}

const card = "overflow-hidden rounded-[1.75rem] bg-white ring-1 ring-inset ring-slate-200/80 dark:bg-[#1d1b22] dark:ring-white/10";
const headCell = "px-4 py-3 font-semibold first:pl-5";
const rowClass = (active: boolean) => cn("cursor-pointer border-t border-slate-200/80 transition hover:bg-[#faf8ff] dark:border-white/10 dark:hover:bg-white/[0.03]", active && "bg-[#f3efff] dark:bg-[#a594ff]/10");

function NameCell({ line, scope, sub, onOpen }: { line: Line; scope: CandidateScope; sub: string; onOpen: () => void }) {
  const { row, item } = line;
  const name = row?.name ?? item?.name ?? "";
  return <td className="py-3 pr-4 pl-5">
    <div className="flex items-center gap-3">
      <CandidatePhoto applicationId={row?.id ?? item!.application_id} email={row?.email ?? name} scope={scope} size="sm" />
      <div className="min-w-0">
        <button type="button" onClick={e => { e.stopPropagation(); onOpen(); }} className="block max-w-[14rem] truncate text-left font-semibold text-slate-900 hover:underline dark:text-white">{name}</button>
        {/* The line names one vacancy and a count, and can cut off: hovering lists every vacancy in full. */}
        <p title={row ? `Uploaded to ${row.vacancies.join(", ")}` : undefined} className={cn("max-w-[14rem] truncate text-xs", muted)}>{sub}</p>
      </div>
    </div>
  </td>;
}

function RoleCell({ row }: { row: CandidateRow }) {
  return <td className="max-w-[16rem] px-4 py-3">{row.read ? <>
    <p className="truncate font-semibold text-slate-900 dark:text-white">{row.headline?.title || <span className={cn("font-normal", muted)}>Not stated</span>}</p>
    {row.headline?.employer && <p className={cn("truncate text-xs", muted)}>{row.headline.current ? "" : "Until recently · "}{row.headline.employer}</p>}
  </> : <span className={cn("text-xs", muted)}>Resume not read yet</span>}</td>;
}

function DirectoryCells({ row }: { row: CandidateRow }) {
  return <>
    <RoleCell row={row} />
    <td className="px-4 py-3 tabular-nums" title={row.field_years != null ? `Years in the field of ${row.years_for}` : `Not judged for ${row.years_for} yet`}><span className="font-semibold text-slate-900 dark:text-white">{yearsText(row.field_years)}</span>{row.field_years != null && <span className={cn("ml-1 text-xs", muted)}>yrs</span>}</td>
    <td className="max-w-[15rem] px-4 py-3"><p className="truncate font-semibold text-slate-900 dark:text-white">{row.education?.institution || <span className={cn("font-normal", muted)}>–</span>}</p>
      {row.education?.qualification && <p className={cn("truncate text-xs", muted)}>{row.education.qualification}</p>}</td>
    <td className="max-w-[14rem] px-4 py-3"><p className="truncate font-medium text-slate-800 dark:text-[#ece8f3]">{row.skills.slice(0, 3).join(", ") || <span className={cn("font-normal", muted)}>–</span>}</p>
      {row.skills.length > 3 && <p className={cn("text-xs", muted)}>+{row.skills.length - 3} more</p>}</td>
    <td className="px-4 py-3 whitespace-nowrap"><p className="font-medium tabular-nums text-slate-800 dark:text-[#ece8f3]">{shortDate(row.last_screened)}</p><RecommendationBadge value={row.recommendation} /></td>
  </>;
}

/** The one-line reason in the matches table; the full reasons open in the profile. */
function why(item: MatchItem) {
  if (item.data) return item.data.summary.replaceAll("**", "");
  if (item.status === "pending") return "Still being checked against the scorecard.";
  return item.failure_reason ?? "This resume could not be checked.";
}

const uploads = (row: CandidateRow) => row.applications > 1 ? `${row.applications} uploads · ${row.vacancies.length} ${row.vacancies.length === 1 ? "vacancy" : "vacancies"}` : row.vacancies[0];
const source = (row: CandidateRow | null) => !row ? "Applied through the candidate portal"
  : `Uploaded to ${row.vacancies[0]}${row.vacancies.length > 1 ? ` and ${row.vacancies.length - 1} more` : ""}`;
const people = (n: number) => `${n} ${n === 1 ? "person" : "people"}`;

export function CandidatesDirectory({ scope = "staff" }: { scope?: CandidateScope }) {
  const [rows, setRows] = useState<CandidateRow[] | null>(null);
  const [limited, setLimited] = useState(false);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [vacancy, setVacancy] = useState("");
  const [open, setOpen] = useState<string | null>(null);
  // Matching people to a vacancy's approved scorecard; ?match=<vacancy id> picks the vacancy (the assistant links here).
  const params = useSearchParams();
  const [chosen, setChosen] = useState(() => Number(params.get("match")) || 0);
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
  // Without a choice, show the vacancy matched most recently (opening it only reads the saved matches).
  const recent = useMemo(() => matchable.filter(v => v.latest_run)
    .sort((a, b) => b.latest_run!.created_at.localeCompare(a.latest_run!.created_at))[0] ?? matchable[0] ?? null, [matchable]);
  const target = matchable.find(v => v.vacancy_id === chosen) ?? recent;
  const matches = useMatches(target);
  // People a search can find now; the run's count is newer than the one listed with the vacancies.
  const pool = matches.detail?.pool ?? listedPool;
  function chooseMatch(id: number) {
    setChosen(id); setFit("all"); setOpen(null);
    setSearchParams({ match: id || null });
  }

  const vacancies = useMemo(() => [...new Set((rows ?? []).flatMap(r => r.vacancies))].sort(), [rows]);
  const index = useMemo(() => new Map((rows ?? []).map(r => [r.id, haystack(r)])), [rows]);
  const poolLines = useMemo<Line[]>(() => {
    const words = query.toLowerCase().split(/\s+/).filter(Boolean);
    return (rows ?? []).filter(r => (!vacancy || r.vacancies.includes(vacancy)) && words.every(w => index.get(r.id)?.includes(w)))
      .map(row => ({ key: `row:${row.id}`, row, item: null }));
  }, [rows, query, vacancy, index]);
  // The matched people, best first; the rank stays the same when a fit filter hides some.
  const matchLines = useMemo<Line[]>(() => {
    const byPerson = new Map((rows ?? []).map(r => [r.person, r]));
    return (matches.detail?.items ?? []).map(item => ({ key: `match:${item.id}`, row: byPerson.get(item.person) ?? null, item }));
  }, [rows, matches.detail]);
  const counts = useMemo(() => {
    const out: Record<Fit, number> = { strong_potential: 0, potential_fit: 0, limited_fit: 0 };
    for (const { item } of matchLines) if (item && scored(item)) out[item.category as Fit] += 1;
    return out;
  }, [matchLines]);
  const rank = new Map(matchLines.map((line, i) => [line.key, i + 1]));
  const shownMatches = fit === "all" ? matchLines : matchLines.filter(({ item }) => item && scored(item) && item.category === fit);
  const opened = [...matchLines, ...poolLines].find(line => line.key === open) ?? null;
  const busy = matches.loading || matches.running || matches.refreshing;

  const best = target && <section aria-labelledby="best-matches" className={cn(card, "[&>*:last-child]:border-b-0")}>
    <div className="flex flex-col gap-3 border-b border-slate-200/80 px-5 py-4 sm:flex-row sm:items-center dark:border-white/10">
      <div className="min-w-0">
        <h2 id="best-matches" className="text-[15px] font-semibold text-slate-900 dark:text-white">Best matches</h2>
        <p className={cn("mt-0.5 text-xs", muted)}>The closest five people in your talent pool, checked against the vacancy&apos;s approved scorecard. People already in the vacancy are left out.</p>
      </div>
      <div className="flex min-w-0 items-center gap-3 sm:ml-auto">
        <span className={cn("shrink-0 text-[13.5px]", muted)}>for</span>
        <label className="relative min-w-0 flex-1 sm:w-72 sm:flex-none">
          <span className="sr-only">Vacancy to match</span>
          <UsersRound aria-hidden className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-[#6d4ae0] dark:text-[#c9bcff]" />
          <select value={target.vacancy_id} onChange={e => chooseMatch(Number(e.target.value))} title={target.title} className={cn(inputClass, "h-11 pl-11 text-[14px]")}>
            {matchable.map(v => <option key={v.vacancy_id} value={v.vacancy_id}>{v.title}</option>)}
          </select>
          <SelectFade />
        </label>
      </div>
    </div>
    <MatchBar target={target} matches={matches} fit={fit} onFit={setFit} counts={counts} total={matchLines.length} pool={pool} />
    {rows === null || (matches.loading && !matches.detail) ? <div className="space-y-2 p-4">{[0, 1, 2].map(i => <Skeleton key={i} className="h-14 rounded-2xl" />)}</div>
      : matches.detail && <div className="overflow-x-auto">
        {shownMatches.length > 0 && <table className="w-full min-w-[56rem] text-left text-[13.5px]">
          <thead><tr className={cn("text-xs", muted)}>
            <th scope="col" className="w-12 py-3 pl-5 font-semibold"><span className="sr-only">Rank</span>#</th>
            {["Name", "Fit", "Current or last role", "Why"].map(h => <th key={h} scope="col" className={cn(headCell, h === "Why" && "w-[38%]")}>{h}</th>)}
          </tr></thead>
          <tbody>
            {shownMatches.map(line => <tr key={line.key} onClick={() => setOpen(line.key)} className={rowClass(open === line.key)}>
              <td className="py-3 pl-5 font-semibold tabular-nums text-slate-400 dark:text-[#8f88a0]">{rank.get(line.key)}</td>
              <NameCell line={line} scope={scope} sub={source(line.row)} onOpen={() => setOpen(line.key)} />
              <td className="px-4 py-3">{line.item && <FitPill item={line.item} />}</td>
              {line.row ? <RoleCell row={line.row} /> : <td className={cn("px-4 py-3 text-xs", muted)}>Not an uploaded resume</td>}
              <td className="max-w-[26rem] px-4 py-3"><p className={cn("line-clamp-2 text-xs leading-5", muted)}>{line.item && why(line.item)}</p></td>
            </tr>)}
          </tbody>
        </table>}
        {/* Before the first match, the strip above already says what to do. */}
        {shownMatches.length === 0 && !busy && <p className={cn("px-5 py-10 text-center text-sm", muted)}>{
          matchLines.length === 0 ? (pool === 0 ? NOT_READY : target.pool === 0 ? `Everyone in your talent pool is already in ${target.title}.` : `No one in your talent pool is close enough to ${target.title}. People already in ${target.title} are left out.`)
            : "No match has this fit. Choose another fit."}</p>}
      </div>}
  </section>;

  const footer = `${poolLines.length === (rows ?? []).length ? people(poolLines.length) : `${poolLines.length} of ${(rows ?? []).length} people`}. Uploads with the same email are shown as one person.${limited ? " Showing the newest 1,000 uploads." : ""}`;
  const talent = error ? <Alert action={<button type="button" onClick={() => { setError(""); void load(); }} className={buttonClass({ variant: "secondary", size: "sm" })}>Try again</button>}>{error}</Alert>
    : <section aria-labelledby="talent-pool" className={card}>
      <div className="flex flex-col gap-2.5 border-b border-slate-200/80 p-4 sm:flex-row sm:items-center dark:border-white/10">
        <h2 id="talent-pool" className="shrink-0 pl-1 text-[15px] font-semibold whitespace-nowrap text-slate-900 sm:mr-3 dark:text-white">Talent pool
          {rows && <span className={cn("ml-1.5 text-xs font-normal", muted)}>{people(rows.length)}</span>}</h2>
        <label className="relative min-w-0 flex-1">
          <span className="sr-only">Search the talent pool</span>
          <Search aria-hidden className="pointer-events-none absolute top-1/2 left-4 size-4 -translate-y-1/2 text-slate-400" />
          <input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search by name, skill, company or university" className={cn(inputClass, "h-11 pl-11 text-[14px]")} />
        </label>
        <label className="relative min-w-0 sm:w-64">
          <span className="sr-only">Uploaded to</span>
          <select value={vacancy} onChange={e => setVacancy(e.target.value)} title={vacancy || "All external vacancies"} className={cn(inputClass, "h-11 text-[14px]")}>
            <option value="">All external vacancies</option>
            {vacancies.map(v => <option key={v} value={v}>{v}</option>)}
          </select>
          <SelectFade />
        </label>
      </div>
      {rows === null ? <div className="space-y-2 p-4">{[0, 1, 2, 3].map(i => <Skeleton key={i} className="h-14 rounded-2xl" />)}</div>
        : rows.length === 0 ? <div className="grid place-items-center px-6 py-16 text-center">
          <UsersRound aria-hidden className="size-8 text-[#7b5cf0]" />
          <p className="mt-3 font-semibold text-slate-900 dark:text-white">No external candidates yet</p>
          <p className={cn("mt-1 max-w-md text-sm", muted)}>{scope === "admin" ? "People appear here once resumes are uploaded to an external vacancy." : "People appear here once their resumes are uploaded to an external vacancy you work on."}</p>
          <Link href="/staff/vacancies" className={buttonClass({ variant: "secondary", size: "sm", className: "mt-5" })}>Go to Vacancies</Link>
        </div>
        : <>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[56rem] text-left text-[13.5px]">
              <thead><tr className={cn("text-xs", muted)}>
                {["Name", "Current or last role", "Years in field", "Education", "Skills", "Last screened"].map(h => <th key={h} scope="col" className={headCell}>{h}</th>)}
              </tr></thead>
              <tbody>
                {poolLines.map(line => <tr key={line.key} onClick={() => setOpen(line.key)} className={rowClass(open === line.key)}>
                  <NameCell line={line} scope={scope} sub={uploads(line.row!)} onOpen={() => setOpen(line.key)} />
                  <DirectoryCells row={line.row!} />
                </tr>)}
              </tbody>
            </table>
            {poolLines.length === 0 && <p className={cn("px-5 py-10 text-center text-sm", muted)}>No one matches. Try another name, skill or vacancy.</p>}
          </div>
          <p className={cn("border-t border-slate-200/80 px-5 py-3 text-xs dark:border-white/10", muted)}>{footer}</p>
        </>}
    </section>;

  return <div className="mt-6 space-y-5">
    {best}
    {talent}
    {/* The drawer opens once the page is in the browser, so document exists by then */}
    {rows && createPortal(<AnimatePresence>{opened && <Drawer key={opened.key} row={opened.row} scope={scope} onClose={closeDrawer}
      match={opened.item && target ? { item: opened.item, title: target.title } : null} />}</AnimatePresence>, document.body)}
  </div>;
}
