"use client";

import { BriefcaseBusiness } from "lucide-react";
import { useEffect, useId, useState, type KeyboardEvent } from "react";
import { cn, inputClass } from "@/components/ui/styles";
import { adminRequest } from "@/lib/admin-api";
import { suggestJobTitles } from "@/lib/job-titles";

type JobTitleFieldProps = {
  label: string;
  value: string;
  onChange: (title: string) => void;
  source: "/staff/vacancies" | "/admin/vacancies";
  hint?: string;
  autoFocus?: boolean;
  disabled?: boolean;
};

const fold = (value: string) => value.trim().replace(/\s+/g, " ").toLowerCase();

/** Title with the typed words in bold, so it is clear why each suggestion matched. */
function Matched({ title, query }: { title: string; query: string }) {
  const terms = [...new Set(fold(query).split(" ").filter(Boolean))].sort((a, b) => b.length - a.length);
  if (!terms.length) return <>{title}</>;
  const pattern = new RegExp(`(${terms.map(term => term.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|")})`, "gi");
  return <>{title.split(pattern).map((part, index) => index % 2
    ? <strong key={index} className="font-semibold text-slate-950 dark:text-white">{part}</strong>
    : <span key={index}>{part}</span>)}</>;
}

export function JobTitleField({ label, value, onChange, source, hint, autoFocus, disabled }: JobTitleFieldProps) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [highlight, setHighlight] = useState<string | null>(null);
  const [recent, setRecent] = useState({ query: "", titles: [] as string[] });
  const query = value.trim().replace(/\s+/g, " ");
  const suggestions = suggestJobTitles(query, recent.query === query ? recent.titles : []);
  const expanded = open && !disabled && suggestions.length > 0;
  const activeIndex = suggestions.findIndex(title => title === highlight);
  const activeId = expanded && activeIndex !== -1 ? `${id}-option-${activeIndex}` : undefined;
  const existing = new Set((recent.query === query ? recent.titles : []).map(fold));

  useEffect(() => {
    if (!open || disabled || query.length < 2) return;
    let current = true;
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ q: query, limit: "25" });
      void adminRequest<{ items: { title: string }[] }>(`${source}?${params}`).then(({ items }) => {
        if (current) setRecent({ query, titles: items.map(item => item.title) });
      }).catch(() => { /* The local catalog is available if vacancy search fails. */ });
    }, 180);
    return () => { current = false; clearTimeout(timer); };
  }, [disabled, open, query, source]);

  useEffect(() => {
    if (activeId) document.getElementById(activeId)?.scrollIntoView({ block: "nearest" });
  }, [activeId]);

  function close() {
    setOpen(false);
    setHighlight(null);
  }

  function choose(title: string) {
    onChange(title);
    close();
  }

  function handleKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Escape" && expanded) {
      event.preventDefault();
      close();
    } else if (event.key === "Enter" && expanded && activeIndex !== -1) {
      event.preventDefault();
      choose(suggestions[activeIndex]);
    } else if ((event.key === "ArrowDown" || event.key === "ArrowUp") && suggestions.length) {
      event.preventDefault();
      const forward = event.key === "ArrowDown";
      const last = suggestions.length - 1;
      const next = expanded && activeIndex !== -1
        ? Math.max(0, Math.min(last, activeIndex + (forward ? 1 : -1)))
        : forward ? 0 : last;
      setOpen(true);
      setHighlight(suggestions[next]);
    }
  }

  return <div>
    <label htmlFor={id} className="mb-1.5 block text-sm font-medium text-slate-700">{label}</label>
    <div className="relative">
      <BriefcaseBusiness aria-hidden className="pointer-events-none absolute left-3.5 top-1/2 size-[18px] -translate-y-1/2 text-slate-400" />
      <input id={id} name="title" value={value} required maxLength={200} disabled={disabled} autoFocus={autoFocus}
        placeholder="e.g. Senior Backend Engineer" autoComplete="off" role="combobox" aria-autocomplete="list"
        aria-expanded={expanded} aria-controls={expanded ? `${id}-suggestions` : undefined}
        aria-activedescendant={activeId} aria-describedby={hint ? `${id}-hint` : undefined}
        onFocus={() => setOpen(true)} onBlur={close} onKeyDown={handleKey}
        onChange={event => { onChange(event.target.value); setHighlight(null); setOpen(true); }}
        className={cn(inputClass, "h-12 pl-11")} />
      {/* Same sheet as the styled <select> menu: solid surface, edge-to-edge rows, lavender highlight. */}
      {expanded && <ul id={`${id}-suggestions`} role="listbox" aria-label="Job title suggestions"
        className="title-suggest absolute inset-x-0 top-full z-20 mt-2 max-h-[17.5rem] overflow-y-auto overscroll-contain rounded-[1.1rem] border border-slate-200/60 bg-surface-solid py-1.5 shadow-[0_28px_56px_-18px_rgb(40_24_80/0.22),0_10px_24px_-12px_rgb(40_24_80/0.12)] backdrop-blur-xl [scrollbar-color:var(--color-brand-500)_transparent] [scrollbar-width:thin] dark:border-white/10">
        {suggestions.map((title, index) => <li key={title} id={`${id}-option-${index}`} role="option"
          aria-selected={index === activeIndex} onMouseDown={event => event.preventDefault()}
          onMouseMove={() => { if (highlight !== title) setHighlight(title); }} onClick={() => choose(title)}
          className={cn("flex min-h-11 cursor-pointer items-center gap-3 px-4 py-2 text-[0.93rem] text-slate-600 transition-colors duration-100 dark:text-slate-500",
            index === activeIndex && "bg-brand-500/[0.07] text-slate-800 dark:bg-white/[0.06] dark:text-slate-700")}>
          <span className="min-w-0 flex-1 break-words"><Matched title={title} query={query} /></span>
          {existing.has(fold(title)) && <span className="shrink-0 text-xs text-slate-400 dark:text-slate-400">Existing vacancy</span>}
        </li>)}
      </ul>}
    </div>
    {/* The open sheet covers the hint; hide it (keeping its space) so no letters peek past the corners. */}
    {hint && <p id={`${id}-hint`} className={cn("mt-1.5 text-xs text-slate-500", expanded && "invisible")}>{hint}</p>}
  </div>;
}
