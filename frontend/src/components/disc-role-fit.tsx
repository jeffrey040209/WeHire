"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { BookOpenText, Check, CircleAlert, Compass, Database, FileText, FlaskConical, Gauge, Handshake, Lightbulb, ListChecks,
  MessageSquareText, RefreshCw, Shield, Target, Users, Zap, type LucideIcon } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { CopyButton } from "@/components/ui/copy-button";
import { Alert, Spinner } from "@/components/ui/feedback";
import { RevealIn, RevealScope, TypedText, revealEnd, revealPlan, useRevealAfterWait, type RevealSlot } from "@/components/ui/typing-reveal";
import { buttonClass, cn } from "@/components/ui/styles";

/** strength_topics and consideration_topics label each point (one per point, same order); interview_questions has one
 * question per consideration and strength_questions one for each of the first strengths, three to five in all. Fits saved
 * before topics existed have neither, and may have a different number of questions: they show the point's bold phrase as
 * its title and the questions as their own list. */
export type RoleFit = {
  profile: string; alignment: "strong" | "partial" | "limited"; summary: string;
  strengths: string[]; strength_topics?: string[]; considerations: string[]; consideration_topics?: string[];
  interview_questions?: string[]; strength_questions?: string[]; advisory_only: true;
};
export type RoleFitValue = {
  role_title: string | null; fit: RoleFit | null; available: boolean;
  job: { id: number; status: string; failure_reason: string | null } | null;
};

/** Three bars, filled up to the level: limited 1, partial 2, strong 3. */
const ALIGNMENT = {
  strong: { label: "Strong alignment", bars: 3, ring: "from-[#8fe0bd] via-[#e3f8ee] to-[#8fe0bd] dark:from-[#2f8f68] dark:via-[#1b2b26] dark:to-[#2f8f68]",
    text: "text-[#0b6b49] dark:text-[#8fe5bf]", fill: "bg-[#14a06f] dark:bg-[#5fd3a2]" },
  partial: { label: "Partial alignment", bars: 2, ring: "from-[#c3b1ff] via-[#efeaff] to-[#c3b1ff] dark:from-[#6a55c9] dark:via-[#221d38] dark:to-[#6a55c9]",
    text: "text-[#3b2196] dark:text-[#d6ceff]", fill: "bg-[#6d4ae0] dark:bg-[#a594ff]" },
  limited: { label: "Limited alignment", bars: 1, ring: "from-[#f3cf8a] via-[#fdf4e2] to-[#f3cf8a] dark:from-[#a5782a] dark:via-[#2b2418] dark:to-[#a5782a]",
    text: "text-[#8a5300] dark:text-[#f3c47a]", fill: "bg-[#d18a12] dark:bg-[#f0b452]" },
} as const;

function AlignmentLabel({ alignment }: { alignment: RoleFit["alignment"] }) {
  const a = ALIGNMENT[alignment];
  return <span className={cn("inline-flex shrink-0 rounded-full bg-gradient-to-r p-px shadow-[0_6px_18px_-10px_rgba(76,47,184,0.45)]", a.ring)}>
    <span className="inline-flex items-center gap-2.5 rounded-full bg-white/95 py-1.5 pr-4 pl-3 dark:bg-[#17142a]">
      <span aria-hidden className="flex items-end gap-[3px]">{[0, 1, 2].map(i =>
        <span key={i} className={cn("w-[3px] rounded-full", ["h-[7px]", "h-[10px]", "h-[13px]"][i], i < a.bars ? a.fill : "bg-slate-200 dark:bg-white/15")} />)}</span>
      <span className={cn("text-[13px] font-semibold tracking-[0.01em]", a.text)}>{a.label}</span>
    </span>
  </span>;
}

/** An icon for a topic, by the work it names; the section's own icon when nothing matches. */
const TOPIC_ICONS: [RegExp, LucideIcon][] = [
  [/test|quality|qa|evaluat|review|check/i, FlaskConical], [/doc|writ|report/i, FileText], [/privacy|secur|risk|complian|safety/i, Shield],
  [/stakeholder|client|customer|people|team|collab|communicat|present/i, Users], [/prototyp|speed|pace|fast|deliver|ship/i, Zap],
  [/own|lead|decision|initiative|charge/i, Target], [/data|analys|record/i, Database], [/plan|organi|process|detail|priorit/i, ListChecks],
  [/change|adapt|ambigu/i, RefreshCw], [/learn|research|knowledge/i, BookOpenText], [/idea|innovat|creativ|design/i, Lightbulb],
  [/support|mentor|help|relationship/i, Handshake], [/strateg|direction|vision/i, Compass], [/pressure|deadline|workload|focus/i, Gauge],
];
const iconFor = (topic: string, fallback: LucideIcon) => TOPIC_ICONS.find(([pattern]) => pattern.test(topic))?.[1] ?? fallback;
/** The point's topic; older fits use its first bold phrase, else its first words. */
function titleOf(topics: string[] | undefined, index: number, text: string) {
  const topic = topics?.[index]?.trim();
  if (topic) return topic;
  const phrase = text.match(/\*\*(.+?)\*\*/)?.[1] ?? text.split(/\s+/).slice(0, 4).join(" ");
  return phrase.charAt(0).toUpperCase() + phrase.slice(1);
}

/** Staff-only: how the candidate's DISC work style lines up with the role this application is for. */
export function DiscRoleFit({ applicationId, value, canRequest, onRefresh }: {
  applicationId: number; value: RoleFitValue; canRequest: boolean; onRefresh?: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const key = useRef<string | null>(null);
  const { fit, job } = value;
  const pending = !!job && ["queued", "running"].includes(job.status);
  const role = value.role_title ?? "This role";
  // Generated while watching (job seen running, then a new result): reveal the summary, the lists, then the questions.
  const reveal = useRevealAfterWait(applicationId, pending, fit?.summary);
  const questions = fit?.interview_questions ?? [], checks = fit?.strength_questions ?? [];
  const strengths = fit?.strengths ?? [], considerations = fit?.considerations ?? [];
  // Each point to explore shows the question that checks it; older fits may not have one question per point.
  const paired = considerations.length > 0 && questions.length === considerations.length;
  const { plan, at } = layout(fit?.summary ?? "", strengths, checks, considerations, questions, paired);
  const asked = [...(paired ? questions : []), ...checks];

  useEffect(() => {
    if (!pending || !onRefresh) return;
    const timer = setInterval(() => { if (document.visibilityState !== "hidden") void onRefresh(); }, 4000);
    return () => clearInterval(timer);
  }, [pending, onRefresh]);

  async function assess() {
    if (busy || pending) return;
    setBusy(true); setError("");
    key.current ??= crypto.randomUUID();
    try {
      await request(`/staff/applications/${applicationId}/disc-role-fit`, "POST", undefined, { "Idempotency-Key": key.current });
      key.current = null; await onRefresh?.();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const heading = <div className="flex flex-wrap items-end justify-between gap-3">
    <div className="min-w-0">
      <span className="text-sm font-medium text-slate-500 dark:text-slate-500">Work-style fit</span>
      <h3 className="mt-1 text-2xl font-bold tracking-tight text-slate-950 dark:text-white">{role}</h3>
    </div>
    {fit && <AlignmentLabel alignment={fit.alignment} />}
  </div>;

  if (!fit) return <section aria-label="DISC role fit" className="rounded-2xl border border-slate-200/80 bg-white/60 p-5 sm:p-6 dark:border-white/10 dark:bg-white/5">
    {heading}
    {pending ? <p role="status" className="mt-3 flex items-center gap-2 text-sm text-slate-500"><Spinner />Comparing the DISC result with this role…</p>
      : <p className="mt-3 text-sm leading-6 text-slate-500">{value.available
        ? "Compare the candidate's DISC work style with the demands of this role."
        : "AI analysis is currently unavailable. The DISC scores above are still accurate."}</p>}
    {canRequest && value.available && !pending && <button type="button" disabled={busy} onClick={() => void assess()} className={buttonClass({ variant: "secondary", size: "sm", className: "mt-4" })}>
      {busy && <Spinner />}{job?.status === "failed" ? "Retry role fit" : "Assess role fit"}
    </button>}
    {job?.failure_reason && !pending && <Alert className="mt-3" tone="warning">{job.failure_reason}</Alert>}
    {error && <Alert className="mt-3">{error}</Alert>}
  </section>;

  return <section aria-label="DISC role fit" className="rounded-2xl border border-slate-200/80 bg-white/60 p-5 sm:p-6 dark:border-white/10 dark:bg-white/5"><RevealScope active={reveal} revealKey={fit.summary}>
    {heading}
    <p className="mt-3 text-sm leading-7 text-slate-700 dark:text-slate-700"><TypedText text={fit.summary} slot={plan[0]} /></p>
    <div className="mt-6 flex flex-wrap items-center justify-between gap-2">
      <h4 className="text-sm font-semibold text-slate-900 dark:text-white">Suits the role</h4>
      {!paired && checks.length > 1 && <CopyButton text={checks.map((q, i) => `${i + 1}. ${q}`).join("\n")} label="Copy all questions" caption="Copy all" />}
    </div>
    <div className={cn("mt-2.5 grid gap-3", columns(strengths.length))}>{strengths.map((text, i) =>
      <TopicCard key={i} at={plan[at.strengths[i]]} title={titleOf(fit.strength_topics, i, text)} icon={iconFor(titleOf(fit.strength_topics, i, text), Check)} text={text}
        className="bg-emerald-50/50 ring-emerald-100 dark:bg-emerald-400/[0.06] dark:ring-emerald-400/15" tone="text-[#0b6b49] dark:text-[#8fe5bf]"
        ask={checks[i] ? { question: checks[i], at: plan[at.checks[i]], number: (paired ? questions.length : 0) + i + 1 } : undefined} />)}</div>
    {considerations.length > 0 && <>
      <div className="mt-6 flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold text-slate-900 dark:text-white">{paired ? "Explore in the interview" : "Worth exploring"}</h4>
        {paired && asked.length > 1 && <CopyButton text={asked.map((q, i) => `${i + 1}. ${q}`).join("\n")} label="Copy all questions" caption="Copy all" />}
      </div>
      <div className={cn("mt-2.5 grid gap-3", columns(considerations.length))}>{considerations.map((text, i) =>
        <TopicCard key={i} at={plan[at.considerations[i]]} title={titleOf(fit.consideration_topics, i, text)} icon={iconFor(titleOf(fit.consideration_topics, i, text), CircleAlert)} text={text}
          className="bg-white/80 ring-slate-200 dark:bg-white/[0.04] dark:ring-white/10" tone="text-[#8a5300] dark:text-[#f3c47a]"
          ask={paired ? { question: questions[i], at: plan[at.questions[i]], number: i + 1 } : undefined} />)}</div>
    </>}
    {!paired && questions.length > 0 && <Questions questions={questions} slots={at.questions.map(n => plan[n])} />}
    <RevealIn as="p" at={revealEnd(plan)} className="mt-5 text-xs leading-5 text-slate-500">Based on preferred work style only, not skills, experience or ability. Use it alongside the screening results and interview.</RevealIn>
  </RevealScope></section>;
}

/** Open questions about past behaviour that check the "Worth exploring" points in the interview. */
function Questions({ questions, slots }: { questions: string[]; slots: RevealSlot[] }) {
  return <RevealIn className="mt-5" at={slots[0]}>
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h4 className="flex items-center gap-2 text-sm font-semibold"><MessageSquareText aria-hidden className="size-4 text-brand-600 dark:text-[#c4b5fd]" />Questions for the interview</h4>
      {questions.length > 1 && <CopyButton text={questions.map((question, index) => `${index + 1}. ${question}`).join("\n")} label="Copy all questions" caption="Copy all" />}
    </div>
    <ol className="mt-3 space-y-2">{questions.map((question, index) => <RevealIn as="li" key={index} at={slots[index]} className="group flex items-start gap-3 rounded-xl border border-slate-200/70 bg-white/60 py-3 pl-4 pr-2 text-sm leading-6 text-slate-700 transition-colors hover:border-brand-200 dark:border-white/10 dark:bg-white/5 dark:text-slate-700 dark:hover:border-white/20">
      <span aria-hidden className="mt-0.5 grid size-5 shrink-0 place-items-center rounded-full bg-brand-50 text-[0.76rem] font-semibold leading-none tabular-nums text-brand-700 dark:bg-white/10 dark:text-[#c4b5fd]">{index + 1}</span>
      <span className="min-w-0 flex-1 select-text"><TypedText text={question} slot={slots[index]} /></span>
      <CopyButton text={question} label={`Copy question ${index + 1}`} />
    </RevealIn>)}</ol>
  </RevealIn>;
}

/** The reveal order: the summary, each strength then its question, each point to explore then its question (or, when
 * they don't pair, the points and then the questions); with where each one sits in the plan. */
function layout(summary: string, strengths: string[], checks: string[], considerations: string[], questions: string[], paired: boolean) {
  const texts = [summary];
  const at = { strengths: [] as number[], checks: [] as number[], considerations: [] as number[], questions: [] as number[] };
  const add = (list: number[], text: string) => list.push(texts.push(text) - 1);
  strengths.forEach((text, i) => { add(at.strengths, text); if (checks[i]) add(at.checks, checks[i]); });
  if (paired) considerations.forEach((text, i) => { add(at.considerations, text); add(at.questions, questions[i]); });
  else { considerations.forEach(text => add(at.considerations, text)); questions.forEach(text => add(at.questions, text)); }
  return { plan: summary ? revealPlan(texts) : [], at };
}

/** One card per point, up to three across; four points sit two by two. */
const columns = (count: number) => count >= 3 && count !== 4 ? "md:grid-cols-3" : count >= 2 ? "md:grid-cols-2" : "";

/** A point with its topic and icon; a point to explore also holds the question that checks it. */
function TopicCard({ title, icon: Icon, text, at, className, tone, ask }: {
  title: string; icon: LucideIcon; text: string; at?: RevealSlot; className: string; tone: string;
  ask?: { question: string; at?: RevealSlot; number: number };
}): ReactNode {
  return <RevealIn at={at} className={cn("flex min-w-0 flex-col rounded-2xl p-4 ring-1 ring-inset", className)}>
    <p className={cn("flex items-center gap-2 text-[13px] font-semibold", tone)}><Icon aria-hidden className="size-4 shrink-0" />{title}</p>
    <p className="mt-1.5 text-[13.5px] leading-6 text-slate-700 dark:text-slate-600"><TypedText text={text} slot={at} /></p>
    {ask && <RevealIn at={ask.at} className="group mt-3 flex flex-1 items-start gap-2 rounded-xl bg-[#f3effe] p-3 dark:bg-[#a594ff]/12">
      <p className="min-w-0 flex-1 select-text text-[13.5px] leading-6 text-slate-800 dark:text-slate-800">
        <span className="block text-[11px] font-bold text-[#4527b0] dark:text-[#c9bcff]">Ask</span><TypedText text={ask.question} slot={ask.at} /></p>
      <CopyButton text={ask.question} label={`Copy question ${ask.number}`} className="-mt-1 -mr-1" />
    </RevealIn>}
  </RevealIn>;
}
