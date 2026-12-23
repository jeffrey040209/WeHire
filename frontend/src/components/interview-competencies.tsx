"use client";

import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { CircleCheck, Plus, Save, Trash2 } from "lucide-react";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { autoTextareaClass, buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { levelLabel } from "@/lib/vacancies";
import { QuestionBankPanel } from "@/components/interview-questions";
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

/** The vacancy's Interview tab: the technical interview questions per level, and the HR / culture competencies. */
export function InterviewPanel({ vacancyId }: { vacancyId: number }) {
  const [view, setView] = useState<CompetenciesView | null>(null);
  const [edit, setEdit] = useState<CompetenciesEdit | null>(null);
  const [tab, setTab] = useState<"technical" | "culture">("technical");
  const [picked, setPicked] = useState("");
  const [busy, setBusy] = useState<"" | "save" | "approve">("");
  const [error, setError] = useState("");

  const accept = useCallback((next: CompetenciesView) => { setView(next); setEdit(fromView(next)); setError(""); }, []);
  const load = useCallback(() => competencyApi.get(vacancyId).then(accept,
    e => setError(e instanceof Error ? e.message : "The interview setup could not be loaded.")), [vacancyId, accept]);
  useEffect(() => { void load(); }, [load]);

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

  async function run(kind: "save" | "approve", work: () => Promise<CompetenciesView>) {
    setBusy(kind); setError("");
    try { accept(await work()); window.dispatchEvent(new Event("wehire:workflow-updated")); }
    catch (e) { setError(e instanceof Error ? e.message : "That did not work. Try again."); }
    finally { setBusy(""); }
  }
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
  const lead = <>
    {named.length > 0 && <div role="tablist" aria-label="Level" className="inline-flex rounded-full bg-[#f1eef6] p-1 dark:bg-white/5">
      {named.map(l => <button key={l} type="button" role="tab" aria-selected={l === level} onClick={() => setPicked(l)} className={segment(l === level)}>{levelLabel(l)}</button>)}
    </div>}
  </>;

  return <section className={cn(cardClass, "p-5 sm:p-7")} aria-label="Interview">
    <div className="flex flex-wrap items-start gap-4">
      <div className="mr-auto min-w-0">
        <h2 className="text-[22px] font-semibold tracking-tight">Interview</h2>
        <p className={cn("mt-1 max-w-xl text-[13.5px] leading-5", muted)}>{tab === "technical"
          ? "Technical rounds use these questions. The AI writes them for each level from the job and the role's approved scorecard criteria."
          : "HR and culture rounds rate these competencies. They are separate from the resume scorecard."}</p>
      </div>
      <div role="tablist" aria-label="Interview type" className="inline-flex rounded-full bg-[#f1eef6] p-1 dark:bg-white/5">
        {([["technical", "Technical", null], ["culture", "HR & culture", edit.competencies.length]] as const).map(([value, text, count]) =>
          <button key={value} type="button" role="tab" aria-selected={tab === value} onClick={() => setTab(value)} className={segment(tab === value)}>
            {text}{count !== null && <span className="rounded-full bg-[#f0ebff] px-1.5 text-[11px] text-[#4c2fb8] dark:bg-[#a594ff]/15 dark:text-[#d6ceff]">{count}</span>}</button>)}
      </div>
    </div>
    {!view.can_edit && <Alert tone="info" className="mt-4">This vacancy is archived, so its interview set-up is read-only.</Alert>}
    {error && <Alert className="mt-4">{error}</Alert>}

    {tab === "technical" && <QuestionBankPanel key={level} vacancyId={vacancyId} level={level} lead={lead} />}
    {tab === "culture" && <div className="mt-6 border-t border-[#e7e1f3] pt-6 dark:border-white/10" aria-label="HR and culture competencies">
      <div className="flex flex-wrap items-start gap-3">
        <div className="mr-auto min-w-0">
          <h3 className="flex flex-wrap items-center gap-2.5 text-base font-semibold tracking-tight">HR & culture competencies {statusBadge}</h3>
          <p className={cn("mt-1 max-w-2xl text-[13px] leading-5", muted)}>Started from your company&apos;s default list in Administration. Changes here apply to this vacancy only. Each has what it means and a suggested question asking for a real past example. When you add one, start typing to pick from suggestions or write your own.</p>
          {competencySet.status === "approved" && <p className={cn("mt-1 text-xs", muted)}>Approved{competencySet.approved_by ? ` by ${competencySet.approved_by}` : ""}{competencySet.approved_at ? ` · ${competencySet.approved_at}` : ""}</p>}
        </div>
        {view.can_edit && <div className="flex flex-wrap gap-2">
          {(dirty || competencySet.status === "new") && saveButton()}
          {competencySet.status === "draft" && !dirty && <button type="button" disabled={locked} onClick={() => void run("approve", () => competencyApi.approve(vacancyId, competencySet.revision))} className={buttonClass({ size: "sm" })}>
            {busy === "approve" ? <Spinner /> : <CircleCheck data-button-icon aria-hidden />}Approve competencies</button>}
        </div>}
      </div>
      {competencySet.status === "draft" && !dirty && view.can_edit && <p className={cn("mt-3 text-xs", muted)}>Review the list, then approve. HR and culture interviews use it once it is approved; editing it later sets it back to draft.</p>}
      {competenciesDirty && <p className="mt-3 text-xs font-medium text-amber-700 dark:text-[#f5c96a]" role="status">Unsaved changes. Save them before approving{competencySet.status === "approved" ? "; saving sets the list back to draft until it is approved again" : ""}.</p>}
      <CompetencyEditor items={edit.competencies} library={view.library} disabled={locked} editable={view.can_edit}
        onChange={competencies => change({ competencies })} />
    </div>}
  </section>;
}

/** Editable list of HR / culture competencies; also used for the company defaults in Administration. Typing a
 * name suggests competencies from the library, which fill in the meaning and question. */
export function CompetencyEditor({ items, library, disabled, editable = true, onChange, footer }: {
  items: Competency[]; library: LibraryCompetency[]; disabled: boolean; editable?: boolean; onChange: (next: Competency[]) => void; footer?: ReactNode;
}) {
  const [fresh, setFresh] = useState<string | null>(null);
  const set = (index: number, next: Competency) => onChange(items.map((c, i) => i === index ? next : c));
  return <>
    <ol className="mt-5 space-y-3">{items.map((item, index) => <li key={item.key ?? index}
      className="rounded-2xl border border-slate-200/80 p-4 dark:border-white/10">
      <div className="flex items-start gap-3">
        <div className="min-w-0 flex-1 space-y-2">
          <NameField value={item.name} disabled={disabled} index={index} autoFocus={item.key === fresh}
            options={library.filter(c => !items.some((other, i) => i !== index && other.name.trim().toLowerCase() === c.name.toLowerCase()))}
            onChange={name => set(index, { ...item, name })}
            onPick={picked => set(index, { ...item, name: picked.name, description: picked.description, question: picked.question })} />
          <input aria-label={`Competency ${index + 1} meaning`} value={item.description} disabled={disabled} maxLength={600}
            placeholder="What it means, in one line" onChange={e => set(index, { ...item, description: e.target.value })} className={field} />
        </div>
        {editable && <button type="button" disabled={disabled} onClick={() => onChange(items.filter((_, i) => i !== index))} aria-label={`Remove competency ${index + 1}`}
          className={buttonClass({ variant: "ghost", size: "sm", className: "mt-1 size-9 px-0" })}><Trash2 aria-hidden /></button>}
      </div>
      <label className={cn(label, "mt-3")} htmlFor={`question-${item.key ?? index}`}>Suggested question</label>
      <textarea id={`question-${item.key ?? index}`} value={item.question} disabled={disabled} maxLength={400} rows={1}
        placeholder="Ask for a real past example: Tell me about a time…" onChange={e => set(index, { ...item, question: e.target.value })} className={autoTextareaClass} />
    </li>)}</ol>
    {editable && <div className="mt-3 flex flex-wrap items-center gap-2">
      {items.length < MAX_COMPETENCIES && <button type="button" disabled={disabled}
        onClick={() => { const key = newKey(); setFresh(key); onChange([...items, { key, name: "", description: "", question: "" }]); }}
        className={buttonClass({ variant: "ghost", size: "sm" })}><Plus data-button-icon aria-hidden />Add a competency</button>}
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

/** Administration: the company's default HR / culture competencies, copied into each new vacancy's interview competencies. */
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
  return <section className={cn(cardClass, "mt-6 p-5 sm:p-7")} aria-label="Default interview competencies">
    <div className="flex flex-wrap items-start gap-3">
      <div className="mr-auto min-w-0">
        <h2 className="text-lg font-semibold tracking-tight">Default HR & culture competencies</h2>
        <p className={cn("mt-1 max-w-2xl text-sm leading-6", muted)}>{builtIn ? "WeHire's starting list. Edit it to match your company's values; " : ""}Each vacancy copies this list into its interview competencies, where it can still be changed for that role.</p>
      </div>
      <button type="button" disabled={busy || !dirty} onClick={() => void save()} className={buttonClass({ size: "sm" })}>
        {busy ? <Spinner /> : <Save data-button-icon aria-hidden />}Save defaults</button>
    </div>
    {error && <Alert className="mt-4">{error}</Alert>}
    {note && !dirty && <Alert tone="success" className="mt-4">{note}</Alert>}
    <CompetencyEditor items={items} library={library} disabled={busy} onChange={next => { setItems(next); setNote(""); }} />
  </section>;
}
