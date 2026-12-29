"use client";

import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { Check, CircleCheck, Pencil, Plus, Save, Trash2 } from "lucide-react";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { levelLabel } from "@/lib/vacancies";
import Link from "next/link";
import { QUESTIONS_CHANGED, QuestionBankPanel } from "@/components/interview-questions";
import { CopyButton } from "@/components/ui/copy-button";
import { useUnsavedWork } from "@/components/unsaved-work";
import { competencyApi, type Competency, type CompetencyDefaultsView, type LibraryCompetency, type CompetenciesEdit, type CompetenciesView } from "@/lib/interview-competencies";

const muted = "text-slate-500 dark:text-[#a9a3b5]";
const label = "mb-1.5 block text-xs font-semibold text-slate-700 dark:text-[#d9d3e6]";
const field = cn(inputClass, "h-11");
const MAX_COMPETENCIES = 8;

/** A new item's key, in the server's format, so React and the server keep the same identity. */
const newKey = () => Array.from(crypto.getRandomValues(new Uint8Array(4)), b => b.toString(16).padStart(2, "0")).join("");

function fromView(view: CompetenciesView): CompetenciesEdit {
  const { competency_set: s } = view;
  return { revision: s.revision, competencies: s.competencies.map(c => ({ ...c })) };
}

/** Trimmed, with empty rows left out: what Save sends and what decides whether anything changed. */
function clean(edit: CompetenciesEdit): CompetenciesEdit {
  const t = (v: string) => v.trim().replace(/\s+/g, " ");
  return { revision: edit.revision,
    competencies: edit.competencies.map(c => ({ key: c.key, name: t(c.name), description: t(c.description), question: t(c.question) })).filter(c => c.name) };
}

function problem(edit: CompetenciesEdit) {
  if (edit.competencies.some(c => c.name.length < 2)) return "Each competency needs a name of at least 2 characters.";
  const names = edit.competencies.map(c => c.name.toLowerCase());
  if (new Set(names).size !== names.length) return "Two competencies have the same name. Give each one a different name.";
  return "";
}

/** The technical interview questions per level, and the behavioural competencies: the vacancy's Interview tab and the
 * Question Bank page. Both edit the same questions. */
export function InterviewPanel({ vacancyId, title = "Interview", bankLink = false }: {
  vacancyId: number; title?: string;
  /** Show a link to this vacancy on the Question Bank page (the vacancy's own Interview tab). */ bankLink?: boolean;
}) {
  const [view, setView] = useState<CompetenciesView | null>(null);
  const [edit, setEdit] = useState<CompetenciesEdit | null>(null);
  const [tab, setTab] = useState<"technical" | "behavioural">("technical");
  const [picked, setPicked] = useState("");
  const [busy, setBusy] = useState<"" | "save" | "approve">("");
  const [error, setError] = useState("");

  const accept = useCallback((next: CompetenciesView) => { setView(next); setEdit(fromView(next)); setError(""); }, []);
  const load = useCallback(() => competencyApi.get(vacancyId).then(accept,
    e => setError(e instanceof Error ? e.message : "The interview setup could not be loaded.")), [vacancyId, accept]);
  useEffect(() => { void load(); }, [load]);
  async function run(kind: "save" | "approve", work: () => Promise<CompetenciesView>) {
    setBusy(kind); setError("");
    try { accept(await work()); window.dispatchEvent(new Event("wehire:workflow-updated")); window.dispatchEvent(new Event(QUESTIONS_CHANGED)); return true; }
    catch (e) { setError(e instanceof Error ? e.message : "That did not work. Try again."); return false; }
    finally { setBusy(""); }
  }
  // Leaving the vacancy loses unsaved competencies; the starting list still needs saving, and a saved one approving.
  const unsaved = Boolean(view?.can_edit && edit && JSON.stringify(clean(edit)) !== JSON.stringify(clean(fromView(view))));
  useUnsavedWork("competencies-edit", unsaved && edit ? { kind: "edit", label: "the behavioural competencies", blocker: problem(clean(edit)) || undefined,
    save: () => run("save", () => competencyApi.save(vacancyId, clean(edit))) } : null);
  const setStatus = view?.can_edit && !unsaved ? view.competency_set.status : null;
  useUnsavedWork("competencies-approval", setStatus === "draft" ? { kind: "pending", label: "the behavioural competencies are saved but not approved" }
    : setStatus === "new" ? { kind: "pending", label: "the behavioural competencies are not saved or approved yet" } : null);

  if (!view || !edit) return error
    ? <Alert action={<button type="button" onClick={() => void load()} className={buttonClass({ variant: "secondary", size: "sm" })}>Try again</button>}>{error}</Alert>
    : <div className={cn("flex items-center gap-2 text-sm", muted)}><Spinner />Loading the interview setup…</div>;

  const { competency_set: competencySet } = view;
  const cleaned = clean(edit);
  const saved = clean(fromView(view));
  const dirty = JSON.stringify(cleaned) !== JSON.stringify(saved);
  const competenciesDirty = JSON.stringify(cleaned.competencies) !== JSON.stringify(saved.competencies);
  const locked = !view.can_edit || Boolean(busy);
  const levels = view.role.levels;
  const level = levels.includes(picked) ? picked : levels[0] ?? "";

  function save() {
    const issue = problem(cleaned);
    if (issue) { setError(issue); return; }
    void run("save", () => competencyApi.save(vacancyId, cleaned));
  }
  const change = (next: Partial<CompetenciesEdit>) => setEdit(current => current && { ...current, ...next });

  const statusBadge = competencySet.status === "approved" ? <Badge tone="success" dot>Approved</Badge>
    : competencySet.status === "draft" ? <Badge tone="warning" dot>Draft</Badge> : <Badge>Not set up</Badge>;
  const saveButton = (className?: string) => <button type="button" disabled={locked} onClick={save} className={buttonClass({ variant: "secondary", size: "sm", className })}>
    {busy === "save" ? <Spinner /> : <Save data-button-icon aria-hidden />}Save changes</button>;

  const segment = (on: boolean) => cn("flex items-center gap-2 rounded-full px-4 py-1.5 text-[13px] font-semibold transition",
    on ? "bg-white text-slate-900 shadow-sm dark:bg-[#3a3546] dark:text-white" : cn(muted, "hover:text-slate-800 dark:hover:text-white"));
  const named = levels.filter(Boolean);
  // The level switch; none on a one-level role, so the toolbar can hide when it has nothing else either.
  const lead = named.length > 0 ? <div role="tablist" aria-label="Level" className="inline-flex rounded-full bg-[#f1eef6] p-1 dark:bg-white/5">
    {named.map(l => <button key={l} type="button" role="tab" aria-selected={l === level} onClick={() => setPicked(l)} className={segment(l === level)}>{levelLabel(l)}</button>)}
  </div> : null;

  return <section className={cn(cardClass, "p-5 sm:p-7")} aria-label="Interview">
    <div className="flex flex-wrap items-start gap-4">
      <div className="mr-auto min-w-0">
        <h2 className="text-[22px] font-semibold tracking-tight">{title}</h2>
        <p className={cn("mt-1 max-w-xl text-[13.5px] leading-5", muted)}>{tab === "technical"
          ? "Technical rounds use these questions. The AI writes them for each level from the job and the role's approved scorecard criteria."
          : "Behavioural rounds rate these competencies. They are separate from the resume scorecard."}</p>
        {bankLink && <Link href={`/staff/question-bank?vacancy=${vacancyId}`} className="mt-1.5 inline-block text-[13px] font-semibold text-[#5b3bd0] underline-offset-4 hover:underline dark:text-[#c9bcff]">Open in Question Bank</Link>}
      </div>
      <div role="tablist" aria-label="Interview type" className="inline-flex rounded-full bg-[#f1eef6] p-1 dark:bg-white/5">
        {([["technical", "Technical", null], ["behavioural", "Behavioural", edit.competencies.length]] as const).map(([value, text, count]) =>
          <button key={value} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)} className={segment(tab === value)}>
            {text}{count !== null && <span className="rounded-full bg-[#f0ebff] px-1.5 text-[11px] text-[#4c2fb8] dark:bg-[#a594ff]/15 dark:text-[#d6ceff]">{count}</span>}</button>)}
      </div>
    </div>
    {!view.can_edit && <Alert tone="info" className="mt-4">This vacancy is archived, so its interview set-up is read-only.</Alert>}
    {error && <Alert className="mt-4">{error}</Alert>}

    {tab === "technical" && <QuestionBankPanel key={level} vacancyId={vacancyId} level={level} lead={lead} />}
    {tab === "behavioural" && <div className="mt-6 border-t border-[#e7e1f3] pt-6 dark:border-white/10" aria-label="Behavioural competencies">
      <div className="flex flex-wrap items-start gap-3">
        <div className="mr-auto min-w-0">
          <h3 className="flex flex-wrap items-center gap-2.5 text-base font-semibold tracking-tight">Behavioural competencies {statusBadge}</h3>
          <p className={cn("mt-1 max-w-2xl text-[13px] leading-5", muted)}>Started from your company&apos;s default list in Administration. Changes here apply to this vacancy only. Each has what it means and a suggested question asking for a real past example. When you add one, start typing to pick from suggestions or write your own.</p>
          {competencySet.status === "approved" && <p className={cn("mt-1 text-xs", muted)}>Approved{competencySet.approved_by ? ` by ${competencySet.approved_by}` : ""}{competencySet.approved_at ? ` · ${competencySet.approved_at}` : ""}</p>}
        </div>
        {(view.can_edit || cleaned.competencies.some(c => c.question)) && <div className="flex flex-wrap items-center gap-2">
          {!competenciesDirty && cleaned.competencies.filter(c => c.question).length > 1 && <CopyButton label="Copy all questions" caption="Copy all"
            text={cleaned.competencies.filter(c => c.question).map((c, i) => `${i + 1}. ${c.name}\n${c.question}`).join("\n\n")} />}
          {view.can_edit && (dirty || competencySet.status === "new") && saveButton()}
          {view.can_edit && competencySet.status === "draft" && !dirty && <button type="button" disabled={locked} onClick={() => void run("approve", () => competencyApi.approve(vacancyId, competencySet.revision))} className={buttonClass({ size: "sm" })}>
            {busy === "approve" ? <Spinner /> : <CircleCheck data-button-icon aria-hidden />}Approve competencies</button>}
        </div>}
      </div>
      {competencySet.status === "draft" && !dirty && view.can_edit && <p className={cn("mt-3 text-xs", muted)}>Review the list, then approve. Behavioural interviews use it once it is approved; editing it later sets it back to draft.</p>}
      {competenciesDirty && <p className="mt-3 text-xs font-medium text-amber-700 dark:text-[#f5c96a]" role="status">Unsaved changes. Save them before approving{competencySet.status === "approved" ? "; saving sets the list back to draft until it is approved again" : ""}.</p>}
      <CompetencyEditor items={edit.competencies} library={view.library} disabled={locked} editable={view.can_edit} copyable
        onChange={competencies => change({ competencies })} />
    </div>}
  </section>;
}

const ink = "text-[#17122b] dark:text-[#f4f1fa]";
const iconButton = "grid size-9 place-items-center rounded-full text-[#5d5772] outline-none hover:bg-[#f3effe] hover:text-[#17122b] focus-visible:ring-2 focus-visible:ring-[#b9a6f5] disabled:opacity-50 dark:text-[#b9b2c8] dark:hover:bg-white/[0.06] dark:hover:text-white";

/** Behavioural competencies as cards: name, what it means and the question to ask, read first and edited one card at a
 * time. Also used for the company defaults in Administration. Typing a name suggests competencies from the library,
 * and the suggestion chips add one in a tap. Edits change the list straight away; Done closes the card, Cancel puts it back. */
export function CompetencyEditor({ items, library, disabled, editable = true, copyable = false, onChange, footer }: {
  items: Competency[]; library: LibraryCompetency[]; disabled: boolean; editable?: boolean;
  /** A copy button on each suggested question. */ copyable?: boolean; onChange: (next: Competency[]) => void; footer?: ReactNode;
}) {
  // Cards open for editing, with what each held when opened (null: added just now, so Cancel removes it).
  const [open, setOpen] = useState<Record<string, Competency | null>>({});
  const [fresh, setFresh] = useState<string | null>(null);
  const keyOf = (item: Competency, index: number) => item.key ?? `i${index}`;
  const set = (index: number, next: Competency) => onChange(items.map((c, i) => i === index ? next : c));
  const close = (key: string) => setOpen(current => { const next = { ...current }; delete next[key]; return next; });
  const used = new Set(items.map(c => c.name.trim().toLowerCase()));
  const suggestions = library.filter(c => !used.has(c.name.toLowerCase())).slice(0, 6);
  const room = editable && items.length < MAX_COMPETENCIES;

  function add(from?: LibraryCompetency) {
    const key = newKey();
    onChange([...items, { key, name: from?.name ?? "", description: from?.description ?? "", question: from?.question ?? "" }]);
    if (!from) { setOpen(current => ({ ...current, [key]: null })); setFresh(key); }
  }
  function cancel(index: number, key: string) {
    const before = open[key];
    onChange(before ? items.map((c, i) => i === index ? before : c) : items.filter((_, i) => i !== index));
    close(key);
  }

  return <>
    <ol className="mt-5 grid gap-3.5 md:grid-cols-2">{items.map((item, index) => {
      const key = keyOf(item, index);
      // A card without a name stays open: there is nothing to show yet.
      const editing = editable && (key in open || !item.name.trim());
      return <li key={key} className={cn("min-w-0 rounded-[1.4rem] bg-white p-5 dark:bg-[#1d1b22]",
        editing ? "shadow-[inset_0_0_0_2px_#5b3bd0] dark:shadow-[inset_0_0_0_2px_#a594ff]" : "ring-1 ring-inset ring-[#e7e1f3] dark:ring-white/10")}>
        <div className="flex items-start gap-3">
          <span aria-hidden className="grid size-[30px] shrink-0 place-items-center rounded-full bg-[#5b3bd0] text-[13px] font-bold text-white dark:bg-[#7b5cf0]">{index + 1}</span>
          {editing
            ? <div className="min-w-0 flex-1 space-y-3">
                <div><span className={label}>Name</span>
                  <NameField value={item.name} disabled={disabled} index={index} autoFocus={key === fresh}
                    options={library.filter(c => !items.some((other, i) => i !== index && other.name.trim().toLowerCase() === c.name.toLowerCase()))}
                    onChange={name => set(index, { ...item, name })}
                    onPick={picked => set(index, { ...item, name: picked.name, description: picked.description, question: picked.question })} /></div>
                <label className="block"><span className={label}>What it means</span>
                  <textarea value={item.description} disabled={disabled} maxLength={600} rows={1} placeholder="What it means, in one line"
                    onChange={e => set(index, { ...item, description: e.target.value })} className={autoTextareaClass} /></label>
                <label className="block"><span className={label}>Suggested question</span>
                  <textarea value={item.question} disabled={disabled} maxLength={400} rows={1} placeholder="Ask for a real past example: Tell me about a time…"
                    onChange={e => set(index, { ...item, question: e.target.value })} className={autoTextareaClass} /></label>
                <div className="flex flex-wrap gap-2 pt-1">
                  <button type="button" disabled={disabled || item.name.trim().length < 2} onClick={() => close(key)} className={buttonClass({ size: "sm" })}>
                    <Check data-button-icon aria-hidden />Done</button>
                  <button type="button" disabled={disabled} onClick={() => cancel(index, key)} className={buttonClass({ variant: "ghost", size: "sm" })}>Cancel</button>
                </div>
              </div>
            : <div className="min-w-0 flex-1">
                <p className={cn("text-[17px] font-semibold tracking-tight", ink)}>{item.name}</p>
                {item.description && <p className="mt-1 text-[14.5px] leading-6 text-[#2b2540] dark:text-[#ddd7e8]">{item.description}</p>}
              </div>}
          {editable && !editing && <div className="-mt-1 -mr-1 flex shrink-0">
            <button type="button" disabled={disabled} onClick={() => setOpen(current => ({ ...current, [key]: { ...item } }))}
              aria-label={`Edit ${item.name}`} title="Edit" className={iconButton}><Pencil aria-hidden className="size-4" /></button>
            <button type="button" disabled={disabled} onClick={() => onChange(items.filter((_, i) => i !== index))}
              aria-label={`Remove ${item.name}`} title="Remove" className={iconButton}><Trash2 aria-hidden className="size-4" /></button>
          </div>}
        </div>
        {!editing && (item.question
          ? <div className="group mt-3.5 rounded-[1rem_1rem_1rem_0.35rem] bg-[#f3effe] px-4 py-3 text-[14.5px] leading-6 text-[#17122b] dark:bg-[#a594ff]/12 dark:text-[#ece8f3]">
              <span className="flex items-center justify-between gap-2 text-[12px] font-bold text-[#4527b0] dark:text-[#c9bcff]">Ask
                {copyable && <CopyButton text={item.question} label={`Copy the ${item.name} question`} className="-my-1.5 -mr-2" />}</span>
              <p>{item.question}</p></div>
          : <p className={cn("mt-3 text-[13.5px]", muted)}>No suggested question yet.</p>)}
      </li>;
    })}
      {room && <li><button type="button" disabled={disabled} onClick={() => add()}
        className="flex size-full min-h-32 items-center justify-center gap-2 rounded-[1.4rem] border-[1.5px] border-dashed border-[#cfc4ee] text-[14.5px] font-semibold text-[#4527b0] outline-none hover:bg-white/60 focus-visible:ring-2 focus-visible:ring-[#b9a6f5] disabled:opacity-50 dark:border-[#a594ff]/35 dark:text-[#c9bcff] dark:hover:bg-white/[0.03]">
        <Plus aria-hidden className="size-4" />Add a competency</button></li>}
    </ol>
    {(room && suggestions.length > 0 || footer) && <div className="mt-4 flex flex-wrap items-center gap-2">
      {room && suggestions.length > 0 && <>
        <span className={cn("mr-1 text-[13px] font-semibold", muted)}>Suggestions</span>
        {suggestions.map(c => <button key={c.name} type="button" disabled={disabled} onClick={() => add(c)} title={c.description}
          className="rounded-full border border-dashed border-[#cfc4ee] bg-white px-3 py-1.5 text-[13px] font-medium text-[#4527b0] outline-none hover:border-[#5b3bd0] focus-visible:ring-2 focus-visible:ring-[#b9a6f5] disabled:opacity-50 dark:border-[#a594ff]/35 dark:bg-white/[0.03] dark:text-[#c9bcff]">+ {c.name}</button>)}
        <button type="button" disabled={disabled} onClick={() => add()} className={cn("px-2 py-1.5 text-[13px] font-semibold text-[#4527b0] hover:underline disabled:opacity-50 dark:text-[#c9bcff]")}>More…</button>
      </>}
      {footer}
    </div>}
  </>;
}

/** The competency name, with suggestions from the library while typing; "Other" keeps what was typed. */
function NameField({ value, options, disabled, index, autoFocus, onChange, onPick }: {
  value: string; options: LibraryCompetency[]; disabled: boolean; index: number; autoFocus: boolean;
  onChange: (name: string) => void; onPick: (picked: LibraryCompetency) => void;
}) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => { if (autoFocus) input.current?.focus(); }, [autoFocus]);
  const query = value.trim().toLowerCase();
  const matches = (query
    ? [...options.filter(c => c.name.toLowerCase().startsWith(query)), ...options.filter(c => !c.name.toLowerCase().startsWith(query)
      && (c.name.toLowerCase().includes(query) || c.description.toLowerCase().includes(query)))]
    : options).slice(0, 8);
  const exact = matches.some(c => c.name.toLowerCase() === query);
  const rows: (LibraryCompetency | null)[] = [...matches, ...(query && !exact ? [null] : [])];
  const shown = open && !disabled && rows.length > 0;
  const choose = (row: LibraryCompetency | null) => { if (row) onPick(row); setOpen(false); };
  return <div className="relative">
    <input ref={input} aria-label={`Competency ${index + 1} name`} value={value} disabled={disabled} maxLength={120} placeholder="Start typing, e.g. Problem solving"
      role="combobox" aria-expanded={shown} aria-controls={listId} aria-autocomplete="list"
      aria-activedescendant={shown ? `${listId}-${Math.min(active, rows.length - 1)}` : undefined}
      onFocus={() => { if (!value.trim()) { setOpen(true); setActive(0); } }} onBlur={() => setOpen(false)}
      onChange={e => { onChange(e.target.value); setOpen(true); setActive(0); }}
      onKeyDown={e => {
        if (!shown) { if (e.key === "ArrowDown") { setOpen(true); e.preventDefault(); } return; }
        if (e.key === "ArrowDown") { setActive(a => (a + 1) % rows.length); e.preventDefault(); }
        else if (e.key === "ArrowUp") { setActive(a => (a - 1 + rows.length) % rows.length); e.preventDefault(); }
        else if (e.key === "Enter") { choose(rows[Math.min(active, rows.length - 1)]); e.preventDefault(); }
        else if (e.key === "Escape") { setOpen(false); e.preventDefault(); }
      }}
      className={cn(field, "font-semibold")} />
    {shown && <ul id={listId} role="listbox" aria-label="Suggested competencies"
      className="absolute inset-x-0 top-full z-30 mt-1.5 max-h-80 overflow-auto rounded-2xl border border-slate-200 bg-white p-1.5 shadow-[0_18px_40px_-16px_rgb(40_10_90/0.35)] dark:border-white/10 dark:bg-[#26232e]">
      {rows.map((row, i) => <li key={row?.name ?? "other"} id={`${listId}-${i}`} role="option" aria-selected={i === active}
        onMouseDown={e => { e.preventDefault(); choose(row); }} onMouseEnter={() => setActive(i)}
        className={cn("cursor-pointer rounded-xl px-3 py-2", i === active && "bg-[#f0ebff] dark:bg-[#a594ff]/15")}>
        {row ? <>
          <p className="text-[13.5px] font-semibold text-slate-900 dark:text-white">{row.name}</p>
          <p className={cn("text-xs leading-5", muted)}>{row.description}</p>
        </> : <>
          <p className="text-[13.5px] font-semibold text-slate-900 dark:text-white">Other: &ldquo;{value.trim()}&rdquo;</p>
          <p className={cn("text-xs leading-5", muted)}>Use your own competency and write its meaning and question yourself.</p>
        </>}
      </li>)}
    </ul>}
  </div>;
}

/** Administration: the company's default behavioural competencies, copied into each new vacancy's behavioural competencies. */
export function CompetencyDefaults() {
  const [items, setItems] = useState<Competency[] | null>(null);
  const [library, setLibrary] = useState<LibraryCompetency[]>([]);
  const [saved, setSaved] = useState<Competency[]>([]);
  const [builtIn, setBuiltIn] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const accept = useCallback((data: CompetencyDefaultsView) => {
    setItems(data.competencies); setSaved(data.competencies); setBuiltIn(data.built_in); setLibrary(data.library); setError("");
  }, []);
  const load = useCallback(() => competencyApi.defaults().then(accept,
    e => setError(e instanceof Error ? e.message : "The default competencies could not be loaded.")), [accept]);
  useEffect(() => { void load(); }, [load]);

  if (!items) return <section className={cn(cardClass, "mt-6 p-5 sm:p-7")}>{error
    ? <Alert action={<button type="button" onClick={() => void load()} className={buttonClass({ variant: "secondary", size: "sm" })}>Try again</button>}>{error}</Alert>
    : <div className={cn("flex items-center gap-2 text-sm", muted)}><Spinner />Loading the default competencies…</div>}</section>;

  const edit: CompetenciesEdit = { revision: 0, competencies: items };
  const cleaned = clean(edit).competencies;
  const dirty = JSON.stringify(cleaned) !== JSON.stringify(clean({ ...edit, competencies: saved }).competencies);
  async function save() {
    const issue = problem({ ...edit, competencies: cleaned });
    if (!cleaned.length) { setError("Keep at least one competency."); return; }
    if (issue) { setError(issue); return; }
    setBusy(true); setError(""); setNote("");
    try { accept(await competencyApi.saveDefaults(cleaned)); setNote("Saved. New vacancies start from this list."); }
    catch (e) { setError(e instanceof Error ? e.message : "Not saved. Try again."); }
    finally { setBusy(false); }
  }
  return <section className={cn(cardClass, "mt-6 p-5 sm:p-7")} aria-label="Default behavioural competencies">
    <div className="flex flex-wrap items-start gap-3">
      <div className="mr-auto min-w-0">
        <h2 className="text-lg font-semibold tracking-tight">Default behavioural competencies</h2>
        <p className={cn("mt-1 max-w-2xl text-sm leading-6", muted)}>{builtIn ? "Your company's core values. " : ""}Each new vacancy starts from this list and can still change it for that role.</p>
      </div>
      <button type="button" disabled={busy || !dirty} onClick={() => void save()} className={buttonClass({ size: "sm" })}>
        {busy ? <Spinner /> : <Save data-button-icon aria-hidden />}Save defaults</button>
    </div>
    {error && <Alert className="mt-4">{error}</Alert>}
    {note && !dirty && <Alert tone="success" className="mt-4">{note}</Alert>}
    <CompetencyEditor items={items} library={library} disabled={busy} onChange={next => { setItems(next); setNote(""); }} />
  </section>;
}
