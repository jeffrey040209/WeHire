"use client";

import { Fragment, useState, type ReactNode } from "react";
import { Check, ChevronDown, Flag, NotebookPen } from "lucide-react";
import { autoTextareaClass, cn } from "@/components/ui/styles";
import { COMPETENCY_LEVELS, RECOMMENDATIONS, emptyAnswer, type Answer, type FeedbackItem, type Recommendation } from "@/lib/interview-feedback";

export type SheetValue = { answers: Record<string, Answer>; recommendation: Recommendation | null; summary: string };

const muted = "text-slate-500 dark:text-[#a9a3b5]";
const label = cn("mb-1.5 text-xs font-semibold", muted);
const SECTION_TITLES = { technical: "Technical questions", hr: "Behavioural" };

const settled = (answer?: Answer) => Boolean(answer && (answer.rating || answer.skipped));

/** The score sheet: one row per question or competency with the key points heard and a 1–4 rating (or Didn't ask);
 * a row opens to show the model answer, the key points to tick, what each rating means, and notes. */
export function ScoreSheet({ items, value, onChange, readOnly, footer }: {
  items: FeedbackItem[]; value: SheetValue; onChange?: (next: SheetValue) => void; readOnly: boolean; footer?: ReactNode;
}) {
  // Open the first question still to rate, so the sheet starts where the work is.
  const [open, setOpen] = useState<Set<string>>(() => {
    const first = readOnly ? undefined : items.find(item => !settled(value.answers[item.key]));
    return new Set(first ? [first.key] : []);
  });
  const sections = new Set(items.map(item => item.section)).size > 1;
  const answer = (key: string) => value.answers[key] ?? emptyAnswer();
  const set = (key: string, next: Partial<Answer>) => onChange?.({ ...value, answers: { ...value.answers, [key]: { ...answer(key), ...next } } });
  const toggle = (key: string) => setOpen(current => {
    const next = new Set(current);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });

  return <div className="overflow-hidden rounded-3xl border border-[#e7e1f3] bg-white dark:border-white/10 dark:bg-[#1d1b22]">
    <div className={cn("hidden grid-cols-[2.5rem_minmax(0,1fr)_8.5rem_auto_2.25rem] items-center gap-x-4 border-b border-[#e7e1f3] px-5 py-2.5 text-xs font-semibold md:grid dark:border-white/10", muted)}>
      <span>#</span><span>Question</span><span>Key points heard</span><span>Rating</span><span />
    </div>
    <ol>
      {items.map((item, index) => {
        const a = answer(item.key);
        const expanded = open.has(item.key);
        const panelId = `sheet-${item.key}`;
        const newSection = sections && (index === 0 || items[index - 1].section !== item.section);
        return <Fragment key={item.key}>
          {newSection && <li aria-hidden className={cn("border-b border-[#e7e1f3] bg-[#faf8fd] px-5 py-2 text-xs font-semibold dark:border-white/10 dark:bg-white/[0.03]", muted)}>{SECTION_TITLES[item.section]}</li>}
          <li className={cn("border-b border-[#e7e1f3] last:border-b-0 dark:border-white/10", expanded && "bg-[#fbf9ff] dark:bg-white/[0.03]")}>
            <div className="grid grid-cols-[2rem_minmax(0,1fr)_2.25rem] items-center gap-x-3 gap-y-2.5 px-4 py-3 md:grid-cols-[2.5rem_minmax(0,1fr)_8.5rem_auto_2.25rem] md:gap-x-4 md:px-5">
              <span aria-hidden className={cn("grid size-7 place-items-center rounded-full text-[12.5px] font-bold",
                settled(a) ? "bg-[#5b3bd0] text-white dark:bg-[#8d72f0]" : "bg-[#f0ebff] text-[#4c2fb8] dark:bg-[#a594ff]/15 dark:text-[#d6ceff]")}>{index + 1}</span>
              <button type="button" onClick={() => toggle(item.key)} aria-expanded={expanded} aria-controls={panelId} className="min-w-0 rounded-xl text-left outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]">
                <span className="block text-[14px] font-semibold text-slate-900 dark:text-[#f4f1fa]">{item.title || (item.section === "hr" ? "Competency" : "Question")}</span>
                <span className={cn("block text-[12.5px] leading-5", muted, !expanded && "truncate")}>{item.question || item.description}</span>
              </button>
              <div className="col-start-2 col-end-4 flex flex-wrap items-center gap-x-4 gap-y-2 md:contents">
                <PointsHeard item={item} heard={a.heard} note={Boolean(a.note)} />
                <Rating value={a} readOnly={readOnly} onRate={rating => set(item.key, { rating: a.rating === rating ? null : rating, skipped: false })}
                  onSkip={() => set(item.key, { rating: null, skipped: !a.skipped })} name={item.title || `question ${index + 1}`} />
              </div>
              <button type="button" onClick={() => toggle(item.key)} aria-expanded={expanded} aria-controls={panelId} aria-label={expanded ? "Hide details" : "Show details"}
                className={cn("col-start-3 row-start-1 grid size-8 place-items-center justify-self-end rounded-full outline-none hover:bg-[#f3f0f9] focus-visible:ring-2 focus-visible:ring-[#b9a6f5] md:col-start-auto md:row-start-auto dark:hover:bg-white/[0.06]", muted)}>
                <ChevronDown aria-hidden className={cn("size-4 transition-transform", expanded && "rotate-180")} />
              </button>
            </div>
            {expanded && <div id={panelId} className="px-4 pb-4 md:pl-[4.25rem] md:pr-5">
              <Details item={item} answer={a} readOnly={readOnly} onHeard={heard => set(item.key, { heard })} />
              {readOnly
                ? a.note && <p className="mt-3 rounded-2xl bg-[#f6f3fd] px-4 py-3 text-[13.5px] leading-6 whitespace-pre-wrap text-slate-800 dark:bg-white/[0.04] dark:text-[#ece8f3]">{a.note}</p>
                : <textarea value={a.note} onChange={e => set(item.key, { note: e.target.value })} maxLength={2000} rows={2} aria-label={`Notes on ${item.title || `question ${index + 1}`}`}
                    placeholder="Notes, with what they said" className={cn(autoTextareaClass, "mt-3 min-h-11 text-[13.5px]")} />}
            </div>}
          </li>
        </Fragment>;
      })}
    </ol>
    {footer}
  </div>;
}

function PointsHeard({ item, heard, note }: { item: FeedbackItem; heard: number[]; note: boolean }) {
  return <span className={cn("inline-flex items-center gap-2 text-[12.5px]", muted)}>
    {item.points.length > 0 && <>
      <span aria-hidden className="inline-flex gap-[3px]">{item.points.map((_, i) => <i key={i} className={cn("size-[7px] rounded-full", heard.includes(i) ? "bg-[#5b3bd0] dark:bg-[#a594ff]" : "bg-[#e3dcf2] dark:bg-white/15")} />)}</span>
      <span className="tabular-nums"><span className="sr-only">Key points heard: </span>{heard.length}/{item.points.length}</span>
    </>}
    {note && <NotebookPen aria-label="Has notes" className="size-3.5" />}
  </span>;
}

function Rating({ value, readOnly, onRate, onSkip, name }: { value: Answer; readOnly: boolean; onRate: (rating: number) => void; onSkip: () => void; name: string }) {
  const pill = (on: boolean) => cn("h-8 rounded-full px-3 text-[13px] font-bold tabular-nums transition outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]",
    on ? "bg-white text-[#4c2fb8] shadow-[0_1px_3px_rgb(40_10_90/0.16)] dark:bg-[#3a3446] dark:text-[#e4dcff]" : "text-slate-500 dark:text-[#a9a3b5]",
    !readOnly && !on && "hover:text-slate-900 dark:hover:text-white");
  return <div role="group" aria-label={`Rating for ${name}`} className="inline-flex w-fit items-center gap-0.5 rounded-full bg-[#f3f0f9] p-1 dark:bg-white/[0.06]">
    {[1, 2, 3, 4].map(n => <button key={n} type="button" disabled={readOnly} aria-pressed={value.rating === n} onClick={() => onRate(n)} className={cn(pill(value.rating === n), "min-w-9", readOnly && "cursor-default")}>{n}</button>)}
    <button type="button" disabled={readOnly} aria-pressed={value.skipped} onClick={onSkip} className={cn(pill(value.skipped), "text-xs font-semibold", readOnly && "cursor-default")}>Didn&apos;t ask</button>
  </div>;
}

function Details({ item, answer, readOnly, onHeard }: { item: FeedbackItem; answer: Answer; readOnly: boolean; onHeard: (heard: number[]) => void }) {
  const levels = item.levels.length === 4 ? item.levels : COMPETENCY_LEVELS;
  return <div className="grid grid-cols-[minmax(0,1fr)] gap-5 md:grid-cols-[1.25fr_1fr_1fr]">
    <div className="min-w-0">
      {item.section === "technical" ? <>
        <p className={label}>Model answer</p>
        {item.answer && <p className="text-[13px] leading-5 text-slate-700 dark:text-[#d9d3e6]">{item.answer}</p>}
        {!item.answer && !item.solution && <p className={cn("text-[13px]", muted)}>No model answer for this question.</p>}
        {!item.answer && item.solution && <p className={cn("text-[13px]", muted)}>See the model solution below.</p>}
        {item.red_flags.length > 0 && <ul className="mt-3 space-y-1">{item.red_flags.map(flag => <li key={flag} className="flex gap-2 text-[12.5px] leading-5 text-[#b42335] dark:text-[#ff9aa8]"><Flag aria-hidden className="mt-0.5 size-3.5 shrink-0" /><span><b>Red flag:</b> {flag}</span></li>)}</ul>}
      </> : <>
        <p className={label}>What it means</p>
        <p className="text-[13px] leading-5 text-slate-700 dark:text-[#d9d3e6]">{item.description || "No description."}</p>
        {item.question && <><p className={cn(label, "mt-3")}>Suggested question</p><p className="text-[13px] leading-5 text-slate-700 dark:text-[#d9d3e6]">{item.question}</p></>}
      </>}
    </div>
    <div className="min-w-0">
      {item.points.length > 0 ? <>
        <p className={label}>Key points heard</p>
        <ul className="space-y-1">{item.points.map((point, i) => {
          const on = answer.heard.includes(i);
          return <li key={i}><label className={cn("flex items-start gap-2.5 py-0.5 text-[13.5px] leading-5 text-slate-800 dark:text-[#ece8f3]", !readOnly && "cursor-pointer")}>
            <input type="checkbox" checked={on} disabled={readOnly} onChange={() => onHeard(on ? answer.heard.filter(x => x !== i) : [...answer.heard, i].sort((x, y) => x - y))} className="peer sr-only" />
            <span aria-hidden className={cn("mt-px grid size-[17px] shrink-0 place-items-center rounded-md border-[1.5px] peer-focus-visible:ring-2 peer-focus-visible:ring-[#b9a6f5]", on ? "border-[#5b3bd0] bg-[#5b3bd0] text-white dark:border-[#8d72f0] dark:bg-[#8d72f0]" : "border-[#cfc6e4] dark:border-white/25")}>{on && <Check className="size-3" strokeWidth={3} />}</span>
            {point}</label></li>;
        })}</ul>
      </> : item.follow_ups.length > 0 ? <>
        <p className={label}>Follow-ups</p>
        <ul className="list-disc space-y-1 pl-4 text-[13px] leading-5 text-slate-700 dark:text-[#d9d3e6]">{item.follow_ups.map(f => <li key={f}>{f}</li>)}</ul>
      </> : null}
    </div>
    <div className="min-w-0">
      <p className={label}>{item.levels.length === 4 ? "Answer levels" : "Rating guide"}</p>
      <ol className="space-y-1">{levels.map((text, i) => <li key={i} className={cn("flex gap-2 text-[12.5px] leading-5",
        answer.rating === i + 1 ? "font-semibold text-[#4c2fb8] dark:text-[#d6ceff]" : muted)}><b className="w-3 shrink-0 tabular-nums">{i + 1}</b><span>{text}</span></li>)}</ol>
    </div>
    {item.solution && <div className="min-w-0 md:col-span-3">
      <p className={label}>Model solution</p>
      <pre className="overflow-x-auto rounded-2xl bg-[#1d1a26] px-4 py-3 [color-scheme:dark] text-[12.5px] leading-5 text-[#e9e4f5] dark:bg-[#141218] dark:ring-1 dark:ring-white/10"><code>{item.solution}</code></pre>
    </div>}
  </div>;
}

/** The overall call and the summary for the debrief, under the rows. */
export function OverallBar({ value, onChange, readOnly, actions }: { value: SheetValue; onChange?: (next: SheetValue) => void; readOnly: boolean; actions?: ReactNode }) {
  return <div className="grid grid-cols-[minmax(0,1fr)] gap-4 border-t border-[#e7e1f3] bg-[#fcfbfe] px-4 py-4 md:grid-cols-[auto_minmax(0,1fr)] md:items-end md:px-5 dark:border-white/10 dark:bg-white/[0.02]">
    <div>
      <p className={label} id="overall-label">Overall</p>
      <div role="radiogroup" aria-labelledby="overall-label" className="grid grid-cols-2 gap-1.5 sm:grid-cols-4">
        {RECOMMENDATIONS.map(r => {
          const on = value.recommendation === r.value;
          return <button key={r.value} type="button" role="radio" aria-checked={on} disabled={readOnly} onClick={() => onChange?.({ ...value, recommendation: on ? null : r.value })}
            className={cn("h-10 rounded-2xl border px-3 text-[12.5px] font-semibold whitespace-nowrap transition outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]",
              on ? "border-[#5b3bd0] bg-[#f0ebff] text-[#4c2fb8] shadow-[inset_0_0_0_1px_#5b3bd0] dark:border-[#a594ff] dark:bg-[#a594ff]/15 dark:text-[#e4dcff] dark:shadow-[inset_0_0_0_1px_#a594ff]"
                : "border-[#e7e1f3] bg-white text-slate-700 dark:border-white/10 dark:bg-white/[0.04] dark:text-[#d9d3e6]",
              readOnly ? "cursor-default" : !on && "hover:border-[#cfc6e4] dark:hover:border-white/25")}>{r.label}</button>;
        })}
      </div>
    </div>
    {readOnly
      ? <div className="min-w-0"><p className={label}>Summary</p><p className="text-[13.5px] leading-6 whitespace-pre-wrap text-slate-800 dark:text-[#ece8f3]">{value.summary || <span className={muted}>No summary.</span>}</p></div>
      : <textarea value={value.summary} onChange={e => onChange?.({ ...value, summary: e.target.value })} maxLength={4000} rows={1} aria-label="Summary for the debrief"
          placeholder="Summary for the debrief" className={cn(autoTextareaClass, "min-h-10 py-2 text-[13.5px]")} />}
    {actions && <div className="flex flex-wrap items-center gap-2 md:col-span-2 md:justify-end">{actions}</div>}
  </div>;
}

/** Rated or skipped rows out of all rows, for progress text. */
export function progress(items: FeedbackItem[], answers: Record<string, Answer>) {
  return { done: items.filter(item => settled(answers[item.key])).length, total: items.length };
}
