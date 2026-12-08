"use client";

import {
  ArrowRight, Brain, BriefcaseBusiness, FileStack, FileText, Fingerprint, History, Library, ListChecks, MessageCircleQuestion,
  MessagesSquare, Route, Scale, ScanText, ShieldCheck, Target, TextQuote, UserRoundCheck, Wallet, BellOff,
} from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import type { CSSProperties, ReactNode } from "react";
import { Item, Stagger } from "@/components/ui/motion";
import { cardClass, cn } from "@/components/ui/styles";

type Feature = { name: string; body: string; icon: ReactNode; kind?: "rule" | "human" };
type Stage = { title: string; body: string; icon: ReactNode; tile: string; hex: string; line: string; features: Feature[] };

/** What WeHire's AI does today, in pipeline order. Keep in step with backend/app/agents. */
const stages: Stage[] = [
  {
    title: "Define the role", icon: <BriefcaseBusiness />,
    body: "Turn rough notes and company documents into a publish-ready vacancy, scorecard and pay range.",
    tile: "from-violet-500 to-indigo-600 shadow-violet-500/30", hex: "#8b5cf6", line: "from-violet-400/70 to-sky-400/70",
    features: [
      { name: "Vacancy drafting", body: "Role brief, responsibilities and requirements such as CGPA, experience, tech stack and field of study.", icon: <FileText /> },
      { name: "Scorecard drafting", body: "Weighted criteria and mandatory rules, kept within the thresholds your staff set.", icon: <ListChecks /> },
      { name: "Salary research", body: "Searches allowlisted public sources and proposes a market salary range with citations.", icon: <Wallet /> },
      { name: "Company knowledge search", body: "Retrieves relevant passages from your documents with local embeddings and reranking.", icon: <Library /> },
      { name: "Eligibility questions", body: "Splits mandatory rules into clear Yes / No questions candidates answer when applying.", icon: <MessageCircleQuestion /> },
      { name: "Interview questions", body: "Drafts interview question sets grounded in the role and its scorecard.", icon: <MessagesSquare /> },
    ],
  },
  {
    title: "Read every application", icon: <FileStack />,
    body: "Every upload is read and interpreted, with each fact traced to where it appears.",
    tile: "from-sky-400 to-blue-600 shadow-sky-500/30", hex: "#0ea5e9", line: "from-sky-400/70 to-amber-400/70",
    features: [
      { name: "Resume reading", body: "A vision model transcribes PDF and scanned resumes, recording which page each line came from.", icon: <ScanText /> },
      { name: "Evidence extraction", body: "Pulls exact quotes that support each scorecard criterion.", icon: <TextQuote /> },
      { name: "DISC interpretation", body: "Reads uploaded DISC reports and explains the results in plain language.", icon: <Fingerprint /> },
      { name: "IQ interpretation", body: "Reads uploaded IQ reports and summarises the scores they state.", icon: <Brain /> },
    ],
  },
  {
    title: "Match and recommend", icon: <Scale />,
    body: "Candidates are scored on evidence and routed for review. Mandatory rules are checked separately, so points never hide a missing requirement.",
    tile: "from-amber-400 to-orange-600 shadow-amber-500/30", hex: "#f59e0b", line: "from-amber-400/70 to-emerald-400/70",
    features: [
      { name: "Evidence matching", body: "Scores the evidence against each weighted criterion and reports coverage.", icon: <Target /> },
      { name: "Eligibility check", body: "Applies candidate answers to the mandatory rules. Rule-based, never guessed.", icon: <ShieldCheck />, kind: "rule" },
      { name: "Screening recommendation", body: "Routes each candidate into a review category with cited strengths and flagged gaps.", icon: <Route /> },
    ],
  },
  {
    title: "You make the call", icon: <UserRoundCheck />,
    body: "The AI recommends and your team decides. Nothing reaches a candidate without a person.",
    tile: "from-emerald-400 to-teal-600 shadow-emerald-500/30", hex: "#10b981", line: "",
    features: [
      { name: "Confirmed by a person", body: "Each outcome needs a reviewer to check the evidence and confirm it.", icon: <UserRoundCheck />, kind: "human" },
      { name: "Reasons on record", body: "Decisions and remarks are kept in a full, auditable history.", icon: <History />, kind: "human" },
      { name: "No automatic messages", body: "Candidates are never notified by the AI.", icon: <BellOff />, kind: "human" },
    ],
  },
];
const agentCount = stages.flatMap(stage => stage.features).filter(feature => !feature.kind).length;

export function AiCapabilities({ delay = 0 }: { delay?: number }) {
  const reduce = useReducedMotion();
  return <Stagger as="section" aria-labelledby="ai-heading" delay={delay} className={cn(cardClass, "relative mt-5 isolate overflow-hidden p-6 sm:p-8 lg:p-10")}>
    {/* Decorative wash: soft colour fields and a faint dot grid. */}
    <div aria-hidden className="pointer-events-none absolute inset-0 -z-10">
      <div className="absolute -right-24 -top-28 size-96 rounded-full bg-violet-400/20 blur-3xl" />
      <div className="absolute -bottom-32 -left-24 size-96 rounded-full bg-sky-400/15 blur-3xl" />
      <div className="absolute inset-0 bg-[radial-gradient(rgb(124_58_237/0.13)_1px,transparent_1px)] [background-size:20px_20px] [mask-image:radial-gradient(60%_70%_at_85%_0%,black,transparent)]" />
    </div>

    <Item className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
      <div className="max-w-2xl">
        <div className="flex flex-wrap items-center gap-2">
          <p className="inline-flex items-center gap-2 rounded-full border border-brand-200/70 bg-brand-50 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-brand-700"><span aria-hidden className="size-1.5 rounded-full bg-brand-500" />AI-assisted recruitment</p>
          <p className="rounded-full border border-slate-200/80 bg-white/60 px-3 py-1 text-[11px] font-semibold uppercase tracking-[0.18em] text-slate-500">{agentCount} AI capabilities</p>
        </div>
        <h2 id="ai-heading" className="mt-4 text-2xl font-semibold leading-tight tracking-tight text-slate-900 sm:text-[2rem]">
          From role brief to a <span className="bg-gradient-to-r from-violet-600 via-indigo-500 to-sky-500 bg-clip-text text-transparent dark:from-violet-300 dark:via-indigo-300 dark:to-sky-300">confident decision</span>
        </h2>
        <p className="mt-3 text-[15px] leading-7 text-slate-500">Each capability handles one focused job across the hiring flow: drafting, research, reading and first-pass analysis. Your team keeps every decision.</p>
      </div>
      <Link href="/staff/vacancies" className="group inline-flex h-11 shrink-0 items-center gap-2.5 self-start rounded-full bg-slate-900 pl-5 pr-1.5 text-sm font-semibold text-white shadow-lg shadow-slate-900/20 transition hover:-translate-y-px active:scale-[0.97] dark:bg-white dark:text-[#1c171d] lg:self-auto">
        Start with a vacancy<span aria-hidden className="grid size-8 place-items-center rounded-full bg-white/15 dark:bg-black/10"><ArrowRight className="size-4 transition-transform duration-300 group-hover:translate-x-0.5" /></span>
      </Link>
    </Item>

    <ol className="mt-10 space-y-4">
      {stages.map((stage, index) => <Item as="li" key={stage.title} className="relative sm:grid sm:grid-cols-[3.5rem_minmax(0,1fr)] sm:gap-5">
        {/* Timeline rail: stage icon plus a connector down to the next stage. */}
        <div aria-hidden className="relative hidden sm:block">
          <StageIcon stage={stage} />
          {stage.line && <span className={cn("absolute -bottom-4 left-[27px] top-[4.25rem] w-0.5 rounded-full bg-gradient-to-b", stage.line)} />}
        </div>
        <div className="grid gap-5 rounded-2xl border border-slate-200/70 bg-white/60 p-5 sm:p-6 lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-8">
          <div>
            <div aria-hidden className="mb-4 sm:hidden"><StageIcon stage={stage} /></div>
            <p className="font-mono text-[11px] font-medium tracking-[0.18em] text-slate-400">STEP {String(index + 1).padStart(2, "0")}</p>
            <h3 className="mt-1 text-lg font-semibold tracking-tight text-slate-900">{stage.title}</h3>
            <p className="mt-1.5 text-sm leading-6 text-slate-500">{stage.body}</p>
          </div>
          <ul className={cn("grid content-start gap-4 sm:grid-cols-2", stage.features.length % 3 === 0 && "xl:grid-cols-3")}>
            {stage.features.map((feature, n) => <motion.li key={feature.name} whileHover={reduce ? undefined : { y: -4 }} transition={{ type: "spring", stiffness: 380, damping: 24 }}
              className="group relative rounded-2xl p-px shadow-[0_1px_2px_rgb(15_23_42/0.04),0_10px_26px_-18px_rgb(15_23_42/0.22)] transition-shadow duration-300 hover:shadow-[0_22px_44px_-22px_rgb(15_23_42/0.38)]"
              style={{ backgroundImage: `linear-gradient(150deg, rgb(148 163 184 / 0.42), rgb(148 163 184 / 0.14) 38%, rgb(148 163 184 / 0.14) 70%, ${stage.hex}4d)` } as CSSProperties}>
              <div className="relative flex h-full flex-col overflow-hidden rounded-[15px] bg-[var(--color-surface-solid)] p-5">
                {/* Restrained warmth: a faint stage-coloured sheen that only appears on hover. */}
                <span aria-hidden className="pointer-events-none absolute -right-16 -top-20 size-48 rounded-full opacity-0 blur-3xl transition-opacity duration-500 group-hover:opacity-100" style={{ background: `radial-gradient(circle, ${stage.hex}24, transparent 70%)` }} />
                <div className="relative flex items-start justify-between">
                  {/* Ink tile: deep near-black with a fine top highlight; the icon carries a soft tint of the stage colour. */}
                  <span aria-hidden className="relative grid size-11 place-items-center rounded-xl bg-[linear-gradient(155deg,#2e2640_0%,#17121f_100%)] ring-1 ring-inset ring-white/10 transition-transform duration-300 motion-safe:group-hover:-translate-y-0.5 dark:bg-[linear-gradient(155deg,#3a3150_0%,#211b2c_100%)] [&_svg]:size-5 [&_svg]:stroke-[1.75]"
                    style={{ color: `color-mix(in oklab, ${stage.hex} 62%, white)`, boxShadow: "0 12px 22px -14px rgb(20 14 30 / 0.75), inset 0 1px 0 rgb(255 255 255 / 0.14)" }}>
                    {feature.icon}
                    <span className="absolute inset-x-2 top-0 h-px bg-gradient-to-r from-transparent via-white/40 to-transparent" />
                  </span>
                  <span aria-hidden className="font-serif text-sm italic tabular-nums text-slate-300 transition-colors group-hover:text-slate-500">{String(n + 1).padStart(2, "0")}</span>
                </div>
                <p className="relative mt-4 flex flex-wrap items-center gap-x-2 gap-y-1 text-[15px] font-semibold tracking-tight text-slate-900">{feature.name}{feature.kind === "rule" && <span className="rounded-full bg-slate-100 px-2 py-px text-[10px] font-semibold uppercase tracking-wider text-slate-500 ring-1 ring-inset ring-slate-200/80">Rule-based</span>}</p>
                <p className="relative mt-1.5 text-[13px] leading-[1.6] text-slate-500">{feature.body}</p>
                <span aria-hidden className="absolute inset-x-5 bottom-0 h-px origin-left scale-x-0 transition-transform duration-500 ease-out group-hover:scale-x-100" style={{ backgroundImage: `linear-gradient(90deg, ${stage.hex}, ${stage.hex}00)` }} />
              </div>
            </motion.li>)}
          </ul>
        </div>
      </Item>)}
    </ol>
  </Stagger>;
}

function StageIcon({ stage }: { stage: Stage }) {
  return <span className={cn("relative grid size-14 place-items-center rounded-2xl bg-gradient-to-br text-white shadow-lg [&_svg]:size-6", stage.tile)}>
    {stage.icon}
    <span className="absolute inset-x-2 top-0 h-px bg-gradient-to-r from-transparent via-white/70 to-transparent" />
  </span>;
}
