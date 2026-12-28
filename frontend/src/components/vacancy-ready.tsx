"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { Check, ClipboardList, Eye, MessagesSquare, ShieldCheck, X } from "lucide-react";
import { Seal } from "@/components/submission-acknowledgement";
import { buttonClass } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import { RecordId } from "@/components/ui/record-id";

const serif = { fontFamily: 'Georgia, "Times New Roman", ui-serif, serif' } as const;
const ease = [0.22, 1, 0.36, 1] as const;

/** Step state for the readiness card. "locked" until the configuration is approved. */
export type StepState = "locked" | "loading" | "none" | "processing" | "review" | "failed" | "done" | "not_required";
export type Readiness = { ready: boolean; mandatory: number | null; interview: number; mandatoryState: StepState; interviewState: StepState };
type QuestionnaireOverview = { published_id: number | null; rules: unknown[]; questionnaires: { id: number; status: string; items: { kind: string }[] }[]; jobs: { status: string }[] };
type CompetenciesState = { competency_set: { status: string; competencies: unknown[] } };

const LOCKED: Readiness = { ready: false, mandatory: null, interview: 0, mandatoryState: "locked", interviewState: "locked" };
const LOADING: Readiness = { ...LOCKED, mandatoryState: "loading", interviewState: "loading" };
const active = (status: string) => status === "queued" || status === "running";

/** Per browser and approved version: the staff member has seen the all-approved acknowledgement. */
const acknowledgedKey = (vacancyId: number, versionId: number) => `wehire.vacancy-ready.${vacancyId}.${versionId}`;
/** Acknowledgements on screen in this tab: stay open after being recorded as seen, until closed. */
const showing = new Set<string>();

/**
 * An approved version is fully prepared once its mandatory-rule questionnaire is published (when the
 * role has mandatory rules) and its behavioural competencies are approved. Re-checked whenever a panel
 * reports a workflow change.
 */
export function useVacancyReadiness(vacancyId: number, approvedVersionId: number | null, isExternal = false) {
  const [state, setState] = useState<{ versionId: number; value: Readiness } | null>(null);
  const check = useCallback(async () => {
    if (approvedVersionId === null) return;
    const base = `/staff/vacancies/${vacancyId}/versions/${approvedVersionId}`;
    try {
      const [questions, interviews] = await Promise.all([
        isExternal ? Promise.resolve<QuestionnaireOverview>({ published_id: null, rules: [], questionnaires: [], jobs: [] }) : request<QuestionnaireOverview>(`${base}/questionnaires`),
        request<CompetenciesState>(`/staff/vacancies/${vacancyId}/interview-competencies`),
      ]);
      const published = questions.questionnaires.find(item => item.id === questions.published_id);
      const { competency_set: competencySet } = interviews;
      const mandatoryState: StepState = !questions.rules.length ? "not_required" : published ? "done"
        : questions.jobs.some(job => active(job.status)) ? "processing"
        : questions.questionnaires.some(item => item.status === "draft") ? "review"
        : questions.jobs.some(job => job.status === "failed") ? "failed" : "none";
      // The behavioural competencies: approved by staff, a draft to review, or not set up.
      const interviewState: StepState = competencySet.status === "approved" ? "done" : competencySet.status === "draft" ? "review" : "none";
      setState({ versionId: approvedVersionId, value: {
        ready: (mandatoryState === "done" || mandatoryState === "not_required") && interviewState === "done",
        mandatory: questions.rules.length ? published?.items.filter(item => item.kind === "question").length ?? 0 : null,
        interview: competencySet.competencies.length,
        mandatoryState, interviewState,
      } });
    } catch { /* Readiness is informational; panels surface their own errors. */ }
  }, [vacancyId, approvedVersionId, isExternal]);
  useEffect(() => {
    const timer = setTimeout(() => void check(), 0);
    const refresh = () => void check();
    window.addEventListener("wehire:workflow-updated", refresh);
    return () => { clearTimeout(timer); window.removeEventListener("wehire:workflow-updated", refresh); };
  }, [check]);
  if (approvedVersionId === null) return LOCKED;
  return state && state.versionId === approvedVersionId ? state.value : LOADING;
}

/** Shows the centred acknowledgement once per approved version, the first time everything is ready. */
export function VacancyReadyAcknowledgement({ vacancyId, versionId, version, title, readiness, onPreview }: {
  vacancyId: number; versionId: number | null; version?: number; title: string; readiness: Readiness; onPreview: () => void;
}) {
  const [dismissed, setDismissed] = useState<string | null>(null);
  const key = versionId === null ? null : acknowledgedKey(vacancyId, versionId);
  const open = Boolean(key && readiness.ready && dismissed !== key && typeof window !== "undefined"
    && (showing.has(key) || !window.localStorage.getItem(key)));
  // Recorded as seen the moment it appears, so leaving the page without pressing Done does not bring it back.
  useEffect(() => {
    if (!open || !key) return;
    showing.add(key);
    try { window.localStorage.setItem(key, new Date().toISOString()); } catch { /* Private mode: show again next visit. */ }
    return () => { showing.delete(key); };
  }, [open, key]);
  function close() {
    if (!key) return;
    showing.delete(key);
    setDismissed(key);
  }
  return <AnimatePresence>{open && <Surface vacancyId={vacancyId} version={version} title={title} readiness={readiness}
    onClose={close} onPreview={() => { close(); onPreview(); }} />}</AnimatePresence>;
}

function Surface({ vacancyId, version, title, readiness, onClose, onPreview }: {
  vacancyId: number; version?: number; title: string; readiness: Readiness; onClose: () => void; onPreview: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId(), bodyId = useId();
  const reduce = useReducedMotion();
  const completed = new Date().toLocaleString(undefined, { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
  const count = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
  const rows = [
    { label: "Role configuration", icon: ShieldCheck, status: version ? `Approved · v${version}` : "Approved" },
    { label: "Mandatory questions", icon: ClipboardList, status: readiness.mandatory === null ? "Not required" : `Published · ${count(readiness.mandatory, "question")}` },
    { label: "Behavioural competencies", icon: MessagesSquare, status: readiness.interview ? `Approved · ${count(readiness.interview, "competency").replace("competencys", "competencies")}` : "Approved" },
  ];

  useEffect(() => {
    const dialog = ref.current; if (!dialog) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!dialog.open) dialog.showModal();
    dialog.querySelector<HTMLElement>("[data-initial-focus]")?.focus();
    const root = document.documentElement, overflow = root.style.overflow;
    root.style.overflow = "hidden";
    return () => { if (dialog.open) dialog.close(); root.style.overflow = overflow; previous?.focus(); };
  }, []);

  const step = (delay: number) => ({ initial: { opacity: 0, y: reduce ? 0 : 10 }, animate: { opacity: 1, y: 0 }, transition: { duration: reduce ? 0 : 0.5, delay: reduce ? 0 : delay, ease } });

  return <dialog ref={ref} aria-labelledby={titleId} aria-describedby={bodyId} onCancel={e => { e.preventDefault(); onClose(); }}
    className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-y-auto bg-transparent p-0 text-slate-900">
    <motion.div aria-hidden onClick={onClose} className="fixed inset-0 bg-[rgb(12_8_14/0.5)] backdrop-blur-md"
      initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.25 }} />
    <div className="pointer-events-none relative grid min-h-full place-items-center p-4 sm:p-6">
      <motion.section
        initial={{ opacity: 0, y: 24, scale: 0.96 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 10, scale: 0.98, transition: { duration: 0.18 } }}
        transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 320, damping: 30 }}
        className="glass-solid pointer-events-auto relative w-full max-w-[31rem] overflow-hidden rounded-[2rem] text-center">
        <div aria-hidden className="absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-brand-500 via-brand-400 to-emerald-500" />
        <button type="button" onClick={onClose} aria-label="Close" className="absolute right-4 top-4 grid size-9 place-items-center rounded-xl text-slate-400 transition hover:bg-slate-100 hover:text-slate-700">
          <X aria-hidden className="size-5" />
        </button>

        <div className="relative px-7 pb-7 pt-10 sm:px-10 sm:pb-9 sm:pt-12">
          <Seal reduce={!!reduce} />

          <motion.p {...step(0.35)} className="mt-6 text-[12px] font-semibold uppercase tracking-[0.22em] text-emerald-700 dark:text-emerald-300">Vacancy ready</motion.p>
          <motion.h2 {...step(0.42)} id={titleId} tabIndex={-1} data-initial-focus style={serif} className="mt-2 text-[1.9rem] leading-tight tracking-tight text-slate-900 outline-none">Everything is approved</motion.h2>
          <motion.p {...step(0.5)} id={bodyId} className="mx-auto mt-3 max-w-sm text-sm leading-6 text-slate-600">
            <span className="font-semibold text-slate-800">{title}</span> is published to candidates, with its screening questions and interview guide in place.
          </motion.p>

          <motion.div {...step(0.6)} className="mt-7 rounded-2xl border border-slate-200/80 bg-white/60 text-left dark:bg-white/[0.03]">
            <ul className="divide-y divide-slate-200/70">
              {rows.map(({ label, icon: Icon, status }, i) => (
                <li key={label} className="flex items-center gap-3 px-4 py-3">
                  <Icon aria-hidden strokeWidth={1.6} className="size-4 shrink-0 text-slate-400" />
                  <span className="flex-1 text-sm font-medium text-slate-700">{label}</span>
                  <motion.span initial={{ opacity: 0, scale: reduce ? 1 : 0.6 }} animate={{ opacity: 1, scale: 1 }}
                    transition={reduce ? { duration: 0 } : { type: "spring", stiffness: 420, damping: 20, delay: 0.75 + i * 0.12 }}
                    className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-emerald-50 px-2 py-0.5 text-[12px] font-semibold text-emerald-700 ring-1 ring-inset ring-emerald-200/70 dark:bg-emerald-400/10 dark:text-emerald-300 dark:ring-emerald-400/20">
                    <Check aria-hidden strokeWidth={3} className="size-3" />{status}
                  </motion.span>
                </li>
              ))}
            </ul>
            <div className="flex items-center justify-between gap-3 border-t border-dashed border-slate-300/80 px-4 py-3 text-xs text-slate-500">
              <span className="inline-flex items-center gap-1.5">Vacancy <RecordId value={vacancyId} /></span>
              <span suppressHydrationWarning className="tabular-nums">{completed}</span>
            </div>
          </motion.div>

          <motion.div {...step(0.9)} className="mt-7 flex flex-col-reverse gap-2.5 sm:flex-row sm:justify-center">
            <button type="button" onClick={onClose} className={buttonClass({ variant: "secondary", className: "h-11 rounded-xl px-5" })}>Done</button>
            <button type="button" onClick={onPreview} className={buttonClass({ className: "h-11 rounded-xl px-5" })}><Eye aria-hidden />View candidate preview</button>
          </motion.div>
        </div>
      </motion.section>
    </div>
  </dialog>;
}
