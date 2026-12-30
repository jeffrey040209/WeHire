"use client";

import { useCallback, useEffect, useEffectEvent, useState } from "react";
import Link from "next/link";
import { FilePlus2, FileText, Info } from "lucide-react";
import { Alert, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";

type State = "reading" | "ready" | "failed" | "needs_ocr" | "unavailable";
type Item = { id: number; title: string; state: State; file_type?: string; size_bytes?: number };
type Listing = { items: Item[]; editable: boolean };
type Unread = { id: number; title: string };
/** Per part (null when never drafted by AI): ready files the saved AI draft did not read, and the id of an unsaved
 * newer draft of this version that read them all. */
type Part = { unread: Unread[]; waiting: number | null; running: boolean;
  /** Description only: the short brief it was drafted from, and whether its new draft regenerates the scorecard. */
  short_brief?: string; then_scorecard?: boolean };
type Unused = { description: Part | null; scorecard: Part | null };
export type DraftTarget = "description" | "scorecard";

function names(files: Unread[]) {
  const titles = files.map(file => file.title);
  return titles.length < 2 ? titles.join("") : `${titles.slice(0, -1).join(", ")} and ${titles[titles.length - 1]}`;
}

const size = (bytes?: number) => !bytes ? "" : bytes < 1048576 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
const why: Record<Exclude<State, "ready" | "reading">, string> = {
  failed: "Couldn't be read", needs_ocr: "No readable text", unavailable: "Removed by its owner",
};

/** The vacancy's Knowledge Base files that AI drafting reads. Every ready file is used; staff add or remove
 * files in the Knowledge Base, so this card only shows what the draft will use and waits for files still reading.
 * When files were added after the saved AI description or scorecard was drafted, it reminds staff to draft again. */
export function ProjectContext({ vacancyId, versionId, revision, locked, onReady, onGo, onUpdate, newDraft }: {
  vacancyId: number; versionId: number;
  /** The version's revision: saving a draft changes it, so the reminder is checked again. */ revision: number;
  /** Approved or archived: drafting again needs a new draft version. */ locked: boolean;
  onReady?: (ready: boolean) => void;
  /** Take staff to the description drafting step or the scorecard tab. */ onGo: (target: DraftTarget) => void;
  /** Redraft the description with the new files, then regenerate the scorecard once staff save it.
   * Gets the short brief the saved description was drafted from, for when this version has none yet. */
  onUpdate: (shortBrief: string) => void;
  /** How to get a draft version when this one is locked; null when none can be made (archived). */
  newDraft: { label: string; onClick: () => void } | null;
}) {
  const [items, setItems] = useState<Item[] | null>(null);
  // Archived vacancies aren't listed in the Knowledge Base, so their files are only shown here.
  const [editable, setEditable] = useState(true);
  const [error, setError] = useState("");
  const [unused, setUnused] = useState<Unused | null>(null);

  const load = useCallback(() => request<Listing>(`/staff/knowledge/${vacancyId}`).then(
    data => { setItems(data.items); setEditable(data.editable); setError(""); },
    (e: Error) => setError(e.message || "The Knowledge Base could not be loaded."),
  ), [vacancyId]);

  const reading = items?.some(item => item.state === "reading") ?? false;
  useEffect(() => { void load(); }, [load]);
  // Drafting waits for files still being read, so a draft never misses a document staff just added.
  const ready = items !== null ? !reading : Boolean(error);
  const report = useEffectEvent((value: boolean) => onReady?.(value));
  useEffect(() => { report(ready); }, [ready]);
  useEffect(() => {
    if (!reading) return;
    const timer = window.setInterval(() => void load(), 4000);
    return () => window.clearInterval(timer);
  }, [reading, load]);

  const used = items?.filter(item => item.state === "ready").length ?? 0;
  const check = useCallback(() => request<Unused>(`/staff/knowledge/${vacancyId}/versions/${versionId}/unused`)
    .then(setUnused, () => setUnused(null)), [vacancyId, versionId]);
  // Checked again when a file finishes reading, the version changes, a draft is saved or a draft starts.
  useEffect(() => { void check(); }, [check, revision, used]);
  useEffect(() => {
    const refresh = () => { void check(); };
    window.addEventListener("wehire:workflow-updated", refresh);
    return () => window.removeEventListener("wehire:workflow-updated", refresh);
  }, [check]);
  const running = Boolean(unused?.description?.running || unused?.scorecard?.running);
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void check(), 4000);
    return () => window.clearInterval(timer);
  }, [running, check]);

  const description = unused?.description?.unread ?? [], scorecard = unused?.scorecard?.unread ?? [];
  // What each part needs while the version is a draft: a new draft is being written, an unsaved draft that read
  // the files is waiting for review, or it still has to be drafted ("todo").
  const stateOf = (part: Part | null | undefined, unread: Unread[]) => locked || !part || !unread.length ? null
    : part.running ? "running" as const : part.waiting != null ? "waiting" as const : "todo" as const;
  const descState = stateOf(unused?.description, description), cardState = stateOf(unused?.scorecard, scorecard);
  // A description draft from "Update description and scorecard" regenerates the scorecard once saved.
  const chained = Boolean(unused?.description?.then_scorecard) && (descState === "running" || descState === "waiting");
  const scorecardLine = scorecard.length > 0 && !chained && descState !== "todo";
  const same = descState === "todo" && cardState === "todo" && description.map(f => f.id).join() === scorecard.map(f => f.id).join();
  const count = new Set([...description, ...scorecard].map(f => f.id)).size;
  const them = count === 1 ? "it" : "them";
  const writing = descState === "running" || (scorecardLine && cardState === "running");
  const href = `/staff/knowledge?vacancy=${vacancyId}`;
  return <section aria-labelledby="project-context-heading" className={cn(cardClass, "min-w-0 space-y-4 p-5 sm:p-7")}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0 flex-1 basis-72">
        <h2 id="project-context-heading" className="text-lg font-semibold">Project documents</h2>
        <p className="mt-1 text-sm leading-6 text-slate-500">From this vacancy&apos;s Knowledge Base. AI reads every ready file when it drafts the description and the scorecard.</p>
      </div>
      {editable && <Link href={href} className={buttonClass({ variant: "secondary", size: "sm" })}>{items?.length ? "Manage in Knowledge Base" : "Add in Knowledge Base"}</Link>}
    </div>

    {error && <Alert action={<button type="button" onClick={() => void load()} className="underline">Retry</button>}>{error}</Alert>}
    {items === null && !error && <p role="status" className="flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading project documents…</p>}

    {items && (items.length === 0
      ? <p className="flex items-start gap-2.5 rounded-2xl bg-brand-50/50 px-4 py-3.5 text-sm leading-6 text-slate-600 dark:bg-[#1f1c33]/60 dark:text-slate-500">
          <FileText aria-hidden className="mt-0.5 size-4 shrink-0 text-brand-500 dark:text-[#a78bfa]" />
          No documents yet, so AI drafts from the role details alone. Add the project overview or tech stack in the Knowledge Base to make the draft specific to the real work.
        </p>
      : <ul className="flex flex-wrap gap-2">
          {items.map(item => <li key={item.id} title={item.state === "ready" ? "Used when drafting" : item.state === "reading" ? "Still being read" : `${why[item.state]}, so it isn't used`}
            className={cn("inline-flex max-w-full items-center gap-2 rounded-full py-1.5 pl-2.5 pr-3.5 text-sm ring-1 ring-inset",
              item.state === "ready" ? "bg-white/70 text-slate-800 ring-slate-200/80 dark:bg-[#17152b] dark:text-[#e4e2f3] dark:ring-[#2d2a48]"
                : item.state === "reading" ? "bg-brand-50/70 text-brand-800 ring-brand-200/70 dark:bg-[#211c3a] dark:text-[#ddd6fe] dark:ring-[#3b3166]"
                : "bg-slate-50 text-slate-400 ring-slate-200/70 dark:bg-[#151327] dark:text-slate-400 dark:ring-[#2a2645]")}>
            <span aria-hidden className={cn("size-2 shrink-0 rounded-full",
              item.state === "ready" ? "bg-emerald-500 dark:bg-[#34d399]" : item.state === "reading" ? "animate-pulse bg-brand-500 motion-reduce:animate-none dark:bg-[#a78bfa]" : "bg-slate-300 dark:bg-[#4b4a63]")} />
            <span className={cn("truncate font-medium", item.state !== "ready" && item.state !== "reading" && "line-through decoration-slate-300 dark:decoration-[#4b4a63]")}>{item.title}</span>
            <span className="shrink-0 text-xs text-slate-500 dark:text-slate-400">{item.state === "ready" ? size(item.size_bytes) : item.state === "reading" ? "Reading…" : why[item.state]}</span>
            <span className="sr-only">{item.state === "ready" ? ", used when drafting" : item.state === "reading" ? ", still being read" : ", not used"}</span>
          </li>)}
        </ul>)}

    {count > 0 && <div role="status" className="flex flex-wrap items-start gap-3 rounded-2xl bg-brand-50/70 p-4 ring-1 ring-inset ring-brand-200/70 dark:bg-[#211c3a] dark:ring-[#3b3166]">
      {writing ? <Spinner className="mt-0.5 size-5 shrink-0 text-brand-600 dark:text-[#c4b5fd]" />
        : <FilePlus2 aria-hidden className="mt-0.5 size-5 shrink-0 text-brand-600 dark:text-[#c4b5fd]" />}
      <div className="min-w-0 flex-1 basis-64 text-sm leading-6 text-brand-950 dark:text-[#ddd6fe]">
        {same ? <p><span className="font-semibold">{names(description)}</span> {description.length === 1 ? "was" : "were"} added after the description and scorecard were drafted, so they don&apos;t use {them} yet.</p>
          : <>
            {description.length > 0 && (descState === "running"
              ? <p>Drafting a new description with <span className="font-semibold">{names(description)}</span>…{chained && " The scorecard follows once you save it."}</p>
              : descState === "waiting"
              ? <p>A new description draft that uses <span className="font-semibold">{names(description)}</span> is waiting for review. Keep it, then save the role brief{chained ? "; the scorecard regenerates after that." : "."}</p>
              : <p>The description doesn&apos;t use <span className="font-semibold">{names(description)}</span> yet.</p>)}
            {scorecardLine && (cardState === "running"
              ? <p>Regenerating the scorecard with <span className="font-semibold">{names(scorecard)}</span>…</p>
              : cardState === "waiting"
              ? <p>A new scorecard that uses <span className="font-semibold">{names(scorecard)}</span> is waiting for review. Apply it on the Scorecard tab.</p>
              : <p>The scorecard doesn&apos;t use <span className="font-semibold">{names(scorecard)}</span> yet.</p>)}
          </>}
        <p className="text-slate-600 dark:text-slate-500">{locked ? `This version is approved, so draft again in a new version to use ${them}.`
          : descState === "todo" ? `Update both in one go: AI redrafts the description, and once you save it the scorecard regenerates. You review each before anything is saved.`
          : scorecardLine && cardState === "todo" ? `Regenerate the scorecard to include ${them}; you review the result before anything is saved.`
          : writing ? "You can keep working; this updates when it's ready."
          : "Until it is saved, this version and its approval keep the older wording."}</p>
      </div>
      <div className="flex flex-wrap gap-2">
        {locked ? newDraft && <button type="button" onClick={newDraft.onClick} className={buttonClass({ size: "sm" })}>{newDraft.label}</button>
          : <>
            {descState === "todo" && <button type="button" onClick={() => onUpdate(unused?.description?.short_brief ?? "")} className={buttonClass({ size: "sm" })}>Update description and scorecard</button>}
            {descState === "waiting" && <button type="button" onClick={() => onGo("description")} className={buttonClass({ size: "sm" })}>Review description draft</button>}
            {scorecardLine && cardState === "todo" && <button type="button" onClick={() => onGo("scorecard")} className={buttonClass({ variant: descState === "waiting" ? "secondary" : "primary", size: "sm" })}>Regenerate scorecard</button>}
            {scorecardLine && cardState === "waiting" && <button type="button" onClick={() => onGo("scorecard")} className={buttonClass({ variant: descState === "waiting" ? "secondary" : "primary", size: "sm" })}>Review scorecard</button>}
          </>}
      </div>
    </div>}

    {items && items.length > 0 && <p className="flex items-start gap-2 text-xs leading-5 text-slate-500">
      <Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />
      {reading ? "Drafting waits until every file has finished reading, which usually takes under a minute."
        : used ? `${used} ${used === 1 ? "file is" : "files are"} used when drafting. Files that couldn't be read are left out.`
        : "None of these files could be read, so AI drafts from the role details alone."}
    </p>}
  </section>;
}
