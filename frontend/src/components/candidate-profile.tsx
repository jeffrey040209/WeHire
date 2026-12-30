"use client";

import Link from "next/link";
import { useCallback, useEffect, useState, type ReactNode } from "react";
import { ArrowLeft, BriefcaseBusiness, FileText, Globe, GraduationCap } from "lucide-react";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { CandidatePhoto } from "@/components/ui/candidate-photo";
import { EmailLink } from "@/components/ui/email-link";
import { PhoneLink } from "@/components/ui/phone-link";
import { GitHubMark, LinkedInMark, WhatsAppMark } from "@/components/ui/social-mark";
import { GmailMark } from "@/components/ui/google-mark";
import { recommendationTones } from "@/components/ui/tones";
import { buttonClass, cn } from "@/components/ui/styles";
import { levelLabel } from "@/lib/vacancies";
import { candidateApi, duration, gradeLabel, gradeParts, listHref, reviewHref, shortDate, yearsText, type CandidateApplication, type CandidateLink, type CandidateProfile, type CandidateScope } from "@/lib/candidates";

export const muted = "text-slate-500 dark:text-slate-500";

export function LinkIcon({ link }: { link: CandidateLink }) {
  return link.kind === "linkedin" ? <LinkedInMark /> : link.kind === "github" ? <GitHubMark /> : <Globe aria-hidden className="size-4 shrink-0" />;
}

/** "Lead at Now Co", or "Most recently Lead at Old Co" when no job is current. */
export function headlineText(profile: Pick<CandidateProfile, "headline">) {
  const h = profile.headline;
  if (!h || (!h.title && !h.employer)) return "";
  const role = h.title && h.employer ? `${h.title} at ${h.employer}` : h.title || `At ${h.employer}`;
  return h.current ? role : `Most recently ${role.replace(/^At /, "at ")}`;
}

// Abbreviations a sentence never ends on, so "e.g. Gemini" or "Sdn. Bhd." stay in one point.
const ABBREVIATION = /(?:\b(?:e\.g|i\.e|etc|vs|incl|approx|no|dr|mr|mrs|ms|sdn|bhd|inc|ltd|co|corp|jr|sr|st)|\b[A-Z])\.$/i;

/**
 * A job description as points. Lines or bullets the resume already used are kept; one long paragraph is split into
 * its sentences. A description of a single sentence stays one point.
 */
export function descriptionPoints(text: string) {
  const lines = text.split(/\n+|\s*[•▪●◦]\s+/).map(line => line.trim().replace(/^[-–*]\s+/, "")).filter(Boolean);
  if (lines.length > 1) return lines;
  const points: string[] = [];
  for (const piece of text.trim().split(/(?<=[.!?])\s+(?=[A-Z(“"])/)) {
    const previous = points[points.length - 1];
    if (previous && ABBREVIATION.test(previous)) points[points.length - 1] = `${previous} ${piece}`;
    else points.push(piece);
  }
  return points;
}

export function RecommendationBadge({ value }: { value?: string | null }) {
  const tone = value ? recommendationTones[value] : undefined;
  return tone ? <Badge tone={tone.badge}>{tone.label}</Badge> : null;
}

/** Each vacancy the person was screened for, newest first. Live ones link to that review; archived vacancies are
 * read-only history, so they are tagged and not linked. */
export function ScreenedFor({ items }: { items: CandidateApplication[] }) {
  const row = "-mx-2 grid grid-cols-[1fr_auto] items-center gap-x-3 gap-y-0.5 rounded-xl px-2 py-1.5 text-[13px]";
  return <ul className="space-y-1">
    {items.map(item => {
      const body = <>
        <span className="min-w-0 font-medium break-words text-slate-800 dark:text-slate-800">{item.vacancy}</span>
        {item.archived ? <Badge>Archived</Badge> : <RecommendationBadge value={item.recommendation} />}
        <span className={cn("text-xs", muted)}>{[item.level ? levelLabel(item.level) : "", item.score != null ? `${Math.round(item.score)} / 100` : "", shortDate(item.uploaded)].filter(Boolean).join(" · ")}</span>
        {item.field_years != null && <span className={cn("col-span-2 text-xs", muted)}><b className="font-semibold text-slate-700 dark:text-slate-700">{yearsText(item.field_years)} yrs</b> in field · <b className="font-semibold text-slate-700 dark:text-slate-700">{yearsText(item.specialist_years)} yrs</b> specialist</span>}
      </>;
      return <li key={item.application_id}>
        {item.archived ? <div className={row} title="This vacancy is archived, so its review is read-only history">{body}</div>
          : <Link href={reviewHref(item)} className={cn(row, "transition hover:bg-white dark:hover:bg-white/5")}>{body}</Link>}
      </li>;
    })}
  </ul>;
}

function Box({ title, section, children }: { title: string; section?: string; children: React.ReactNode }) {
  return <section data-section={section} data-section-aside={section ? "" : undefined} className="rounded-[1.25rem] bg-[#faf8fd] p-4 dark:bg-white/[0.04]">
    <h2 className="mb-3 text-[13.5px] font-semibold text-slate-900 dark:text-white">{title}</h2>
    {children}
  </section>;
}

function Stat({ label, value, sub, title }: { label: string; value: string; sub: string; title?: string }) {
  return <div title={title} className="min-w-0 rounded-[1.1rem] px-4 py-3 ring-1 ring-inset ring-slate-200/80 dark:ring-white/10">
    <p className={cn("text-xs", muted)}>{label}</p>
    <p className="mt-0.5 truncate text-[22px] leading-tight font-bold tracking-tight text-slate-900 dark:text-white">{value}</p>
    <p className={cn("text-xs break-words", muted)}>{sub}</p>
  </div>;
}

function shortQualification(q: string | null) {
  if (!q) return "–";
  const known = [[/ph\.?d|doctor/i, "PhD"], [/master|m\.?sc|mba/i, "Master's"], [/bachelor|degree|honou?rs/i, "Degree"], [/diploma/i, "Diploma"], [/foundation/i, "Foundation"], [/stpm/i, "STPM"], [/spm/i, "SPM"]] as const;
  return known.find(([pattern]) => pattern.test(q))?.[1] ?? q;
}

/** The CV-style profile: purple band, contact/skills/vacancies column, key numbers, career, education, projects.
 *  Used by the full profile page and the slide-out panel; each passes its own band line and header buttons. */
/** lead: shown first in the main column, such as why the person matches a vacancy. */
export function ProfileView({ profile, scope, band, actions, lead, inPanel = false }: { profile: CandidateProfile; scope: CandidateScope; band: ReactNode; actions: ReactNode; lead?: ReactNode; inPanel?: boolean }) {
  const [allSkills, setAllSkills] = useState(false);
  const top = profile.education[0];
  const graded = profile.education.find(e => e.grade);
  const cgpa = gradeParts(graded?.grade ?? null);
  const skills = allSkills ? profile.skills : profile.skills.slice(0, 18);
  const email = profile.email ?? profile.name;
  // The full page lists its parts under Candidates in the sidebar; a profile shown inside a panel doesn't.
  return <article data-sections={inPanel ? undefined : ""} className={cn("overflow-hidden bg-white dark:bg-[#1d1b22]", !inPanel && "rounded-[1.75rem] ring-1 ring-inset ring-slate-200/80 dark:ring-white/10")}>
    <div className="bg-linear-120 from-[#6d4ae0] via-[#4c2fb8] to-[#3a2391] px-6 pt-5 pb-16 text-white sm:px-8">{band}</div>
    <div className="relative -mt-11 grid gap-4 px-6 sm:grid-cols-[auto_1fr_auto] sm:items-end sm:px-8">
      <CandidatePhoto applicationId={profile.id} email={email} scope={scope} size="xl" className="rounded-full ring-[5px] ring-white dark:ring-[#1d1b22]" />
      <div className="min-w-0 sm:self-start sm:pt-[3.4rem]">
        <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">{profile.name}</h1>
        <p className={cn("mt-0.5 text-[14px]", muted)}>{headlineText(profile) || "Role not stated on the resume"}</p>
      </div>
      <div className="flex flex-wrap gap-2 justify-self-start sm:mt-[3.6rem] sm:self-start">{actions}</div>
    </div>

    <div className="grid gap-7 p-6 sm:p-8 lg:grid-cols-[18.5rem_minmax(0,1fr)]">
      <div className="space-y-4">
        <Box title="Contact" section="Contact">
          <ul className="space-y-2.5 text-[13px] text-slate-700 dark:text-slate-700 [&_svg]:text-slate-500">
            <li className="flex min-w-0 items-center gap-2.5"><GmailMark bare />{profile.email ? <EmailLink email={profile.email} className="truncate" /> : <span className={muted}>No email on the resume</span>}</li>
            <li className="flex items-center gap-2.5"><WhatsAppMark />{profile.phone ? <PhoneLink phone={profile.phone} /> : <span className={muted}>No number on the resume</span>}</li>
            {profile.links.map(link => <li key={link.url} className="flex min-w-0 items-center gap-2.5"><LinkIcon link={link} />
              <a href={link.url} target="_blank" rel="noopener noreferrer" className="truncate hover:text-brand-700 hover:underline dark:hover:text-[#ddd3ff]">{link.url.replace(/^https?:\/\/(www\.)?/, "")}</a></li>)}
          </ul>
        </Box>
        <Box title={`Skills · ${profile.skills.length}`} section="Skills">
          {profile.skills.length === 0 ? <p className={cn("text-[13px]", muted)}>No skills listed.</p> : <div className="flex flex-wrap gap-1.5">
            {skills.map(skill => <Badge key={skill} tone="brand" className="whitespace-normal break-words">{skill}</Badge>)}
            {profile.skills.length > 18 && <button type="button" onClick={() => setAllSkills(!allSkills)} className="rounded-full px-2.5 py-0.5 text-xs font-semibold text-brand-700 hover:bg-white dark:text-[#cfc6ff] dark:hover:bg-white/5">{allSkills ? "Show fewer" : `+${profile.skills.length - 18} more`}</button>}
          </div>}
        </Box>
        <Box title="Screened for" section="Screened for"><ScreenedFor items={profile.applications} /></Box>
      </div>

      <div className="min-w-0">
        {lead}
        {!profile.read && <Alert tone="warning" className="mb-5">This resume has not been read yet, so jobs, education and skills are not available. Open the resume review to screen it again.</Alert>}
        <div data-section="Overview" className="grid gap-3 sm:grid-cols-3">
          <Stat label="Experience in field" value={profile.field_years != null ? `${yearsText(profile.field_years)} yrs` : "–"}
            sub={!profile.read ? "Resume not read yet" : profile.field_years == null ? `Not judged for ${profile.years_for} yet`
              : `For ${profile.years_for}${profile.total_years != null ? ` · ${yearsText(profile.total_years)} yrs total` : ""}`}
            title={profile.field_years != null ? `Years in jobs judged in the field of ${profile.years_for}. Total years across every job on the resume: ${yearsText(profile.total_years)}.` : undefined} />
          <Stat label="Highest education" value={shortQualification(top?.qualification ?? null)} sub={top?.field || top?.institution || "Not stated"} />
          <Stat label="CGPA" value={cgpa?.value ?? graded?.grade ?? "–"} sub={cgpa?.scale ? `out of ${cgpa.scale}` : graded ? "As written on the resume" : "Not stated on the resume"} />
        </div>

        <div data-section="Career"><h2 className="mt-8 mb-4 flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-white"><BriefcaseBusiness aria-hidden className="size-4 text-[#7b5cf0]" />Career</h2>
        {profile.jobs.length === 0 ? <p className={cn("text-[13px]", muted)}>No jobs listed on the resume.</p>
          : <ol className="relative space-y-6 pl-7 before:absolute before:top-1.5 before:bottom-1.5 before:left-[7px] before:w-0.5 before:bg-[#e6ddff] dark:before:bg-white/10">
            {profile.jobs.map((job, index) => <li key={index} className="relative">
              <span aria-hidden className={cn("absolute top-1 -left-7 size-4 rounded-full ring-[3px] ring-inset ring-[#7b5cf0]", job.current ? "bg-[#7b5cf0]" : "bg-white dark:bg-[#1d1b22]")} />
              <p className="text-[14.5px]"><span className="font-semibold text-slate-900 dark:text-white">{job.title || "Role not stated"}</span>{job.employer && <span className={muted}> · {job.employer}</span>}</p>
              <p className={cn("mt-0.5 text-xs", muted)}>{[[job.start, job.end].filter(Boolean).join(" – "), duration(job.months), job.type ? job.type.replace("_", " ").replace(/^\w/, c => c.toUpperCase()) : ""].filter(Boolean).join(" · ")}</p>
              {job.description && <ul className="mt-2 space-y-1.5 text-[13.5px] leading-6 text-slate-700 dark:text-slate-700">
                {descriptionPoints(job.description).map((point, at) => <li key={at} className="relative pl-4">
                  <span aria-hidden className="absolute left-0 top-[0.62rem] size-1.5 rounded-full bg-[#b9a4fb] dark:bg-[#8f7ae6]" />{point}
                </li>)}
              </ul>}
            </li>)}
          </ol>}</div>

        <div data-section="Education"><h2 className="mt-9 mb-3 flex items-center gap-2 text-base font-semibold text-slate-900 dark:text-white"><GraduationCap aria-hidden className="size-4 text-[#7b5cf0]" />Education</h2>
        {profile.education.length === 0 ? <p className={cn("text-[13px]", muted)}>No education listed on the resume.</p>
          : <div className="grid gap-3 sm:grid-cols-2">{profile.education.map((study, index) => <div key={index} className="rounded-[1.1rem] p-4 ring-1 ring-inset ring-slate-200/80 dark:ring-white/10">
            <p className="text-[14px] font-semibold text-slate-900 dark:text-white">{study.qualification || "Qualification not stated"}</p>
            <p className={cn("mt-0.5 text-[12.5px] leading-5", muted)}>{[study.institution, [study.start, study.end].filter(Boolean).join(" – ")].filter(Boolean).join(" · ")}</p>
            {study.grade && <Badge tone="success" className="mt-2">{gradeLabel(study.grade)}</Badge>}
          </div>)}</div>}</div>

        {profile.projects.length > 0 && <div data-section="Projects">
          <h2 className="mt-9 mb-3 text-base font-semibold text-slate-900 dark:text-white">Projects</h2>
          <ul className="space-y-3">{profile.projects.map((project, index) => <li key={index} className="border-t border-slate-200/80 pt-3 first:border-t-0 first:pt-0 dark:border-white/10">
            <p className="text-[14px] font-semibold text-slate-900 dark:text-white">{project.name || "Project"}</p>
            {project.description && <p className="mt-0.5 text-[13px] leading-6 text-slate-700 dark:text-slate-700">{project.description}</p>}
            {project.technologies.length > 0 && <p className={cn("mt-1 text-xs", muted)}>{project.technologies.join(", ")}</p>}
          </li>)}</ul>
        </div>}
      </div>
    </div>
  </article>;
}

export function CandidateProfilePage({ id, scope = "staff" }: { id: number; scope?: CandidateScope }) {
  const [profile, setProfile] = useState<CandidateProfile | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => candidateApi.get(id, scope).then(setProfile, e => setError(e instanceof Error ? e.message : "The profile could not be loaded.")), [id, scope]);
  useEffect(() => { void load(); }, [load]);
  if (error) return <Alert className="mt-6">{error}</Alert>;
  if (!profile) return <div className="mt-10 flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading the profile…</div>;
  return <ProfileView profile={profile} scope={scope}
    band={<Link href={listHref(scope)} className="inline-flex items-center gap-1.5 text-[13px] text-white/75 hover:text-white"><ArrowLeft aria-hidden className="size-4" />{scope === "admin" ? "Candidate profiles" : "Candidates"}</Link>}
    actions={profile.review && <Link href={reviewHref(profile.review)} className={buttonClass({ size: "sm" })}><FileText data-button-icon aria-hidden />Open resume review</Link>} />;
}
