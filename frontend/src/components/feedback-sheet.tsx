"use client";

import { Fragment, useState, type ReactNode } from "react";
import { ChevronDown, CircleAlert, Flag, NotebookPen, ThumbsDown, ThumbsUp } from "lucide-react";
import { autoTextareaClass, cn } from "@/components/ui/styles";
import { COMPETENCY_LEVELS, RECOMMENDATIONS, emptyAnswer, type Answer, type FeedbackItem, type Recommendation } from "@/lib/interview-feedback";
import { ANSWER_LEVELS, QUESTION_TYPES, type QuestionType } from "@/lib/interview-questions";

export type SheetValue = { answers: Record<string, Answer>; recommendation: Recommendation | null; summary: string };

const muted = "text-slate-500 dark:text-slate-500";
const label = cn("mb-1.5 text-xs font-semibold", muted);
const body = "text-[13.5px] leading-6 text-slate-700 dark:text-slate-700";
const surface = "overflow-hidden rounded-[1.75rem] bg-white dark:bg-[#1d1b22]";
const card = cn(surface, "ring-1 ring-[#e7e1f3] dark:ring-white/10");
/** A card or control still needed to submit, after a submit that found it missing. */
const required = "ring-2 ring-[#ef8f9c] dark:ring-[#ff9aa8]/70";
const requiredText = "text-[#b42335] dark:text-[#ff9aa8]";
const SECTION_TITLES = { technical: "Technical questions", hr: "Behavioural" };

/** One tone per rating, weak to excellent: the pressed key, the score bar and the "sounds like" box. */
const TONES = [
  { key: "bg-[#d33f33] text-white", bar: "bg-[#d33f33]", soft: "bg-[#fdecea] dark:bg-[#d33f33]/15", text: "text-[#b3261e] dark:text-[#ffb4ab]" },
  { key: "bg-[#f0b44c] text-[#3b2300]", bar: "bg-[#f0b44c]", soft: "bg-[#fff4e0] dark:bg-[#f0b44c]/15", text: "text-[#8a5200] dark:text-[#ffd591]" },
  { key: "bg-[#1e9a63] text-white", bar: "bg-[#1e9a63]", soft: "bg-[#e7f7ef] dark:bg-[#1e9a63]/15", text: "text-[#0f7a55] dark:text-[#8fe3bd]" },
  { key: "bg-[#6d4ae0] text-white", bar: "bg-[#6d4ae0]", soft: "bg-[#efeafe] dark:bg-[#8d72f0]/18", text: "text-[#4527b0] dark:text-[#d6ceff]" },
];

const settled = (answer?: Answer) => Boolean(answer && (answer.rating || answer.skipped));

/** What still stops a submit: the rows not rated or marked Didn't ask, and a missing overall answer. The server checks
 * the same (and that at least one row is rated). */
export function missing(items: FeedbackItem[], value: SheetValue) {
  return { rows: items.filter(item => !settled(value.answers[item.key])).map(item => item.key), overall: !value.recommendation };
}

/** After a submit that found something missing: bring the first missing card or the overall answer into view. */
export function showMissing(scope: HTMLElement | null) {
  requestAnimationFrame(() => scope?.querySelector("[data-missing]")?.scrollIntoView({
    behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "center" }));
}
const names = (item: FeedbackItem) => item.section === "hr" ? COMPETENCY_LEVELS : ANSWER_LEVELS;
const kind = (item: FeedbackItem) => item.section === "hr" ? "Behavioural" : QUESTION_TYPES[item.type as QuestionType] ?? "Question";

/** The score sheet: one card per question or competency, with big 1–4 keys (or Didn't ask) in its header. An open card
 * adds a score bar, the question and model answer on the left, and what the rating means, red flags and notes on the right. */
export function ScoreSheet({ items, value, onChange, readOnly, footer, check = false }: {
  items: FeedbackItem[]; value: SheetValue; onChange?: (next: SheetValue) => void; readOnly: boolean; footer?: ReactNode;
  /** After a submit that found rows missing: outline them, and keep the first one open. */
  check?: boolean;
}) {
  // Open the first question still to rate, so the sheet starts where the work is.
  const [open, setOpen] = useState<Set<string>>(() => {
    const first = readOnly ? undefined : items.find(item => !settled(value.answers[item.key]));
    return new Set(first ? [first.key] : []);
  });
  const sections = new Set(items.map(item => item.section)).size > 1;
  const todo = check ? missing(items, value).rows : [];
  const answer = (key: string) => value.answers[key] ?? emptyAnswer();
  const set = (key: string, next: Partial<Answer>) => onChange?.({ ...value, answers: { ...value.answers, [key]: { ...answer(key), ...next } } });
  const toggle = (key: string) => setOpen(current => {
    const next = new Set(current);
    if (next.has(key)) next.delete(key); else next.add(key);
    return next;
  });

  return <div className="space-y-3">
    <ol className="space-y-3">
      {items.map((item, index) => {
        const a = answer(item.key);
        const flagged = todo.includes(item.key), first = todo[0] === item.key;
        const expanded = open.has(item.key) || first;
        const panelId = `sheet-${item.key}`;
        const name = item.title || `question ${index + 1}`;
        const newSection = sections && (index === 0 || items[index - 1].section !== item.section);
        return <Fragment key={item.key}>
          {newSection && <li aria-hidden className="px-1 pt-3 text-[17px] font-semibold tracking-tight text-slate-900 first:pt-0 dark:text-slate-900">{SECTION_TITLES[item.section]}</li>}
          <li className={cn(surface, flagged ? required : "ring-1 ring-[#e7e1f3] dark:ring-white/10")} data-missing={first || undefined}>
            <div className={cn("grid grid-cols-[auto_minmax(0,1fr)_auto] items-center gap-x-4 gap-y-3 bg-gradient-to-r from-[#f7f4ff] to-white px-4 py-4 md:grid-cols-[auto_minmax(0,1fr)_auto_auto] md:px-6 dark:from-[#a594ff]/10 dark:to-transparent",
              expanded && "border-b border-[#efeaf7] dark:border-white/10")}>
              <span aria-hidden className={cn("grid size-8 place-items-center rounded-full text-sm font-bold",
                settled(a) ? "bg-[#5b3bd0] text-white dark:bg-[#8d72f0]" : "bg-[#f0ebff] text-[#4c2fb8] dark:bg-[#a594ff]/15 dark:text-[#d6ceff]")}>{index + 1}</span>
              <button type="button" onClick={() => toggle(item.key)} aria-expanded={expanded} aria-controls={panelId} className="min-w-0 rounded-xl text-left outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]">
                <span className="block text-[16px] font-semibold text-slate-900 dark:text-slate-900">{item.title || (item.section === "hr" ? "Competency" : "Question")}</span>
                {flagged ? <span className={cn("flex items-center gap-1.5 text-[12.5px] leading-5 font-semibold", requiredText)}>
                    <CircleAlert aria-hidden className="size-3.5 shrink-0" />Rate it, or mark Didn&apos;t ask</span>
                  : <span className={cn("flex min-w-0 items-center gap-1.5 text-[12.5px] leading-5", muted)}>
                    <span className="shrink-0">{kind(item)}</span>
                    {!expanded && (item.question || item.description) && <span className="truncate">· {item.question || item.description}</span>}
                    {a.note && <NotebookPen aria-label="Has notes" className="size-3.5 shrink-0" />}
                  </span>}
              </button>
              <div className="col-span-full row-start-2 md:col-span-1 md:row-start-auto">
                <Keys value={a} labels={names(item)} readOnly={readOnly} name={name}
                  onRate={rating => set(item.key, { rating: a.rating === rating ? null : rating, skipped: false })}
                  onSkip={() => set(item.key, { rating: null, skipped: !a.skipped })} />
              </div>
              <button type="button" onClick={() => toggle(item.key)} aria-expanded={expanded} aria-controls={panelId} aria-label={expanded ? "Hide details" : "Show details"}
                className={cn("col-start-3 row-start-1 grid size-9 place-items-center rounded-full outline-none hover:bg-white focus-visible:ring-2 focus-visible:ring-[#b9a6f5] md:col-start-auto md:row-start-auto dark:hover:bg-white/[0.06]", muted)}>
                <ChevronDown aria-hidden className={cn("size-4 transition-transform", expanded && "rotate-180")} />
              </button>
            </div>
            {expanded && <div id={panelId}>
              <ScoreBar value={a} labels={names(item)} />
              <div className="grid grid-cols-[minmax(0,1fr)] gap-6 px-4 pt-5 pb-5 md:px-6 md:pb-6 lg:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
                <Question item={item} />
                <div className="min-w-0 space-y-4">
                  <Guide item={item} answer={a} />
                  {item.section === "technical" && item.red_flags.length > 0 && <div className="rounded-2xl bg-[#fdf3f2] p-4 dark:bg-[#d33f33]/12">
                    <p className="flex items-center gap-1.5 text-[12px] font-bold text-[#a32020] dark:text-[#ff9aa8]"><Flag aria-hidden className="size-3.5" />Red flags</p>
                    <ul className="mt-1.5 space-y-1">{item.red_flags.map(flag => <li key={flag} className="text-[13px] leading-5 text-[#a32020] dark:text-[#ffb4bd]">{flag}</li>)}</ul>
                  </div>}
                  {readOnly
                    ? a.note && <p className="rounded-2xl bg-[#f6f3fd] px-4 py-3 text-[13.5px] leading-6 whitespace-pre-wrap text-slate-800 dark:bg-white/[0.04] dark:text-slate-800">{a.note}</p>
                    : <textarea value={a.note} onChange={e => set(item.key, { note: e.target.value })} maxLength={2000} rows={2} aria-label={`Notes on ${name}`}
                        placeholder="Notes, with what they said" className={cn(autoTextareaClass, "min-h-11 text-[13.5px]")} />}
                </div>
              </div>
            </div>}
          </li>
        </Fragment>;
      })}
    </ol>
    {footer && <div className={card}>{footer}</div>}
  </div>;
}

/** The big 1–4 keys, each in its rating's tone when pressed, then Didn't ask. */
function Keys({ value, labels, readOnly, onRate, onSkip, name }: {
  value: Answer; labels: string[]; readOnly: boolean; onRate: (rating: number) => void; onSkip: () => void; name: string;
}) {
  const base = "h-10 rounded-xl text-[15px] font-bold tabular-nums ring-1 ring-inset transition outline-none focus-visible:ring-2 focus-visible:ring-[#8d72f0]";
  const idle = cn("bg-white text-slate-600 ring-[#e7e1f3] dark:bg-white/[0.04] dark:text-slate-600 dark:ring-white/10", !readOnly && "hover:ring-[#cfc6e4] hover:text-slate-900 dark:hover:ring-white/25 dark:hover:text-white");
  return <div role="group" aria-label={`Rating for ${name}`} className="flex items-center gap-1.5">
    {[1, 2, 3, 4].map(n => {
      const on = value.rating === n;
      return <button key={n} type="button" disabled={readOnly} aria-pressed={on} title={`${n} · ${labels[n - 1]}`} aria-label={`${n}, ${labels[n - 1]}`} onClick={() => onRate(n)}
        className={cn(base, "w-11 md:w-12", on ? cn(TONES[n - 1].key, "shadow-md ring-transparent") : idle, readOnly && "cursor-default")}>{n}</button>;
    })}
    <button type="button" disabled={readOnly} aria-pressed={value.skipped} onClick={onSkip}
      className={cn(base, "ml-1 px-3 text-[13px] font-semibold", value.skipped ? "bg-[#17122b] text-white ring-transparent dark:bg-[#ece8f3] dark:text-[#17122b]" : idle, readOnly && "cursor-default")}>Didn&apos;t ask</button>
  </div>;
}

/** Four segments filled up to the rating, in its tone, with the rating names under them. */
function ScoreBar({ value, labels }: { value: Answer; labels: string[] }) {
  const rating = value.rating ?? 0;
  return <div aria-hidden className="grid grid-cols-4 gap-1 px-4 pt-3 md:px-6">
    {labels.map((text, i) => <div key={text} className="min-w-0">
      <div className={cn("h-1.5 rounded-full", i < rating ? TONES[rating - 1].bar : "bg-slate-100 dark:bg-white/10")} />
      <p className={cn("mt-1 truncate text-[11px]", i === rating - 1 ? "font-semibold text-slate-800 dark:text-slate-800" : "text-slate-400 dark:text-slate-400")}>{text}</p>
    </div>)}
  </div>;
}

/** The left column: what to ask, the model solution and answer, and follow-ups. */
function Question({ item }: { item: FeedbackItem }) {
  if (item.section === "hr") return <div className="min-w-0">
    {item.question && <p className="text-[14.5px] leading-6 text-slate-800 dark:text-slate-800">{item.question}</p>}
    <p className={cn(label, item.question && "mt-4")}>What it means</p>
    <p className={body}>{item.description || "No description."}</p>
  </div>;
  return <div className="min-w-0">
    <p className="text-[14.5px] leading-6 text-slate-800 dark:text-slate-800">{item.question || item.description}</p>
    {item.solution && <pre className="mt-4 overflow-x-auto rounded-2xl bg-[#1d1a26] px-4 py-3 [color-scheme:dark] text-[13px] leading-6 text-[#e9e4f5] dark:bg-[#141218] dark:ring-1 dark:ring-white/10"><code>{item.solution}</code></pre>}
    {item.answer ? <p className={cn(body, "mt-3 text-slate-600")}>{item.answer}</p>
      : !item.solution && <p className={cn("mt-3 text-[13px]", muted)}>No model answer for this question.</p>}
    {item.follow_ups.length > 0 && <div className="mt-4">
      <p className={label}>Follow-ups</p>
      <ul className="list-disc space-y-1 pl-4 text-[13px] leading-5 text-slate-700 dark:text-slate-700">{item.follow_ups.map(f => <li key={f}>{f}</li>)}</ul>
    </div>}
  </div>;
}

/** What the picked rating sounds like; before a rating, all four answer levels to choose from. */
function Guide({ item, answer }: { item: FeedbackItem; answer: Answer }) {
  if (item.levels.length !== 4) return null;
  const rating = answer.rating;
  if (rating) return <div className={cn("rounded-2xl p-4", TONES[rating - 1].soft)}>
    <p className={cn("text-[12px] font-bold", TONES[rating - 1].text)}>{rating} · {ANSWER_LEVELS[rating - 1]} sounds like</p>
    <p className="mt-1 text-[13.5px] leading-5 text-slate-800 dark:text-slate-800">{item.levels[rating - 1]}</p>
  </div>;
  return <div className="rounded-2xl p-4 ring-1 ring-inset ring-[#e7e1f3] dark:ring-white/10">
    <p className="text-[12px] font-bold text-slate-900 dark:text-slate-900">Answer levels</p>
    <ol className="mt-2 space-y-1.5">{item.levels.map((text, i) => <li key={i} className={cn("flex gap-2 text-[13px] leading-5", muted)}>
      <b className={cn("shrink-0 font-semibold", TONES[i].text)}>{i + 1} · {ANSWER_LEVELS[i]}</b><span>{text}</span></li>)}</ol>
  </div>;
}

/** Each overall answer's tone, thumbs and what it means, from a firm no to a firm yes. */
const CALLS: Record<Recommendation, { on: string; text: string; hint: string; up: boolean; strong: boolean }> = {
  strong_no: { on: TONES[0].key, text: TONES[0].text, hint: "Don't hire: clear concerns", up: false, strong: true },
  no: { on: TONES[1].key, text: TONES[1].text, hint: "Lean no: not enough shown", up: false, strong: false },
  yes: { on: TONES[2].key, text: TONES[2].text, hint: "Lean yes: would hire", up: true, strong: false },
  strong_yes: { on: TONES[3].key, text: TONES[3].text, hint: "Hire: I'd push for them", up: true, strong: true },
};

/** The overall call and the summary for the debrief, under the rows. */
export function OverallBar({ value, onChange, readOnly, actions, check = false }: {
  value: SheetValue; onChange?: (next: SheetValue) => void; readOnly: boolean; actions?: ReactNode;
  /** After a submit without an overall answer: outline the choices and say it is needed. */
  check?: boolean;
}) {
  const pick = value.recommendation;
  const flagged = check && !pick && !readOnly;
  return <div className="grid grid-cols-[minmax(0,1fr)] gap-4 bg-[#fcfbfe] px-4 py-4 md:grid-cols-[auto_minmax(0,1fr)] md:items-end md:px-6 dark:bg-white/[0.02]">
    <div data-missing={flagged || undefined}>
      <p className="mb-2 flex flex-wrap items-baseline gap-x-2 text-xs">
        <span id="overall-label" className="text-[15px] font-semibold text-slate-900 dark:text-slate-900">Overall</span>
        {flagged ? <span role="alert" className={cn("inline-flex items-center gap-1 self-center font-semibold", requiredText)}><CircleAlert aria-hidden className="size-3.5" />Choose one to submit your feedback</span>
          : <span className={pick ? CALLS[pick].text : muted} aria-live="polite">{pick ? CALLS[pick].hint : readOnly ? "No overall answer." : "Required to submit"}</span>}
      </p>
      <div role="radiogroup" aria-labelledby="overall-label" className={cn("grid grid-cols-2 gap-1 rounded-[1.4rem] p-1 transition sm:inline-grid sm:grid-cols-4 sm:rounded-full",
        flagged ? cn(required, "bg-[#fdf1f2] dark:bg-[#ff9aa8]/10") : "bg-[#f3f0f9] dark:bg-white/[0.06]")}>
        {RECOMMENDATIONS.map(r => {
          const on = pick === r.value;
          const call = CALLS[r.value];
          const Icon = call.up ? ThumbsUp : ThumbsDown;
          return <button key={r.value} type="button" role="radio" aria-checked={on} disabled={readOnly} onClick={() => onChange?.({ ...value, recommendation: on ? null : r.value })}
            className={cn("inline-flex h-10 items-center justify-center gap-2 rounded-full px-4 text-[13px] font-semibold whitespace-nowrap transition outline-none focus-visible:ring-2 focus-visible:ring-[#8d72f0]",
              on ? cn(call.on, "shadow-[0_2px_8px_-2px_rgb(40_10_90/0.35)]") : "text-slate-600 dark:text-slate-600",
              readOnly ? "cursor-default" : !on && "hover:bg-white hover:text-slate-900 dark:hover:bg-white/[0.08] dark:hover:text-white")}>
            <span aria-hidden className={cn("flex", !on && call.text)}>
              <Icon className="size-3.5" strokeWidth={2.4} />{call.strong && <Icon className="-ml-1 size-3.5" strokeWidth={2.4} />}
            </span>{r.label}</button>;
        })}
      </div>
    </div>
    {readOnly
      ? <div className="min-w-0"><p className={label}>Summary</p><p className="text-[13.5px] leading-6 whitespace-pre-wrap text-slate-800 dark:text-slate-800">{value.summary || <span className={muted}>No summary.</span>}</p></div>
      : <textarea value={value.summary} onChange={e => onChange?.({ ...value, summary: e.target.value })} maxLength={4000} rows={1} aria-label="Summary for the debrief"
          placeholder="Summary for the debrief" className={cn(autoTextareaClass, "min-h-10 py-2 text-[13.5px]")} />}
    {actions && <div className="flex flex-wrap items-center gap-2 md:col-span-2 md:justify-end">{actions}</div>}
  </div>;
}

/** Rated or skipped rows out of all rows, for progress text. */
export function progress(items: FeedbackItem[], answers: Record<string, Answer>) {
  return { done: items.filter(item => settled(answers[item.key])).length, total: items.length };
}
