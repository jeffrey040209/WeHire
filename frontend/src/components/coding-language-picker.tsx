"use client";

import Image from "next/image";
import { useEffect, useId, useRef, useState } from "react";
import { Check, ChevronDown, Code, Database } from "lucide-react";
import { buttonClass, cn } from "@/components/ui/styles";
import { CODING_LANGUAGE_GROUPS, CODING_LANGUAGES, findCodingLanguage, type CodingLanguageOption } from "@/lib/coding-languages";

const muted = "text-slate-500 dark:text-[#a9a3b5]";

/** The logo alone, in a fixed square. Each SVG's viewBox is cropped to its drawing, so every logo's longest side
 * fills the square and they all read the same size. Lucide icons carry their own padding, so they get a larger box. */
function Logo({ option, size = "md" }: { option: CodingLanguageOption | null; size?: "sm" | "md" }) {
  const px = size === "sm" ? 18 : 24;
  const icon = cn(size === "sm" ? "size-5" : "size-7", "text-[#4c2fb8] dark:text-[#c4b5fd]");
  return <span aria-hidden className={cn("grid shrink-0 place-items-center", size === "sm" ? "size-5" : "size-7")}>
    {option?.logo ? <Image src={option.logo} alt="" width={px} height={px} unoptimized draggable={false}
      className={cn(option.dimInDark && "dark:brightness-[1.8]")} />
      : option ? <Database className={icon} />
      : <Code className={icon} />}
  </span>;
}

/** Picks the language of a level's coding question from logo tiles; "Any language" (empty) lets the AI choose, and
 * Other keeps any typed name. */
export function CodingLanguagePicker({ value, onChange, disabled, label }: {
  value: string; onChange: (next: string) => void; disabled?: boolean; label: string;
}) {
  const [open, setOpen] = useState(false);
  const [other, setOther] = useState("");
  // Where the panel sits, from the button's left edge: right-aligned to the button, kept 16px inside the screen.
  const [place, setPlace] = useState({ left: 0, width: 496 });
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const panelId = useId();
  const chosen = findCodingLanguage(value);
  const typed = value.trim();

  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") { setOpen(false); button.current?.focus(); } };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", escape);
    // Start on the chosen tile, so keyboard users land where they are.
    panel.current?.querySelector<HTMLButtonElement>("[aria-pressed=true]")?.focus();
    return () => { document.removeEventListener("pointerdown", outside); document.removeEventListener("keydown", escape); };
  }, [open]);

  const pick = (next: string) => { onChange(next); setOpen(false); button.current?.focus(); };
  const tile = (on: boolean) => cn("flex w-full items-center gap-2.5 rounded-2xl border px-3 py-2 text-left text-[13px] font-semibold transition outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5]",
    on ? "border-[#6d4ae0] bg-[#f0ebff] text-[#4c2fb8] dark:border-[#a594ff] dark:bg-[#a594ff]/15 dark:text-[#e4ddff]"
      : "border-[#e7e1f3] bg-white text-slate-800 hover:border-[#b9a6f5] dark:border-white/10 dark:bg-white/[0.04] dark:text-[#ece8f3] dark:hover:border-[#a594ff]/50");

  return <div ref={root} className="relative">
    <button ref={button} type="button" disabled={disabled} onClick={() => {
      const box = button.current?.getBoundingClientRect();
      if (box && !open) {
        const width = Math.min(496, window.innerWidth - 32);
        const left = Math.min(Math.max(box.width - width, 16 - box.left), window.innerWidth - 16 - width - box.left);
        setPlace({ left, width });
      }
      setOther(chosen ? "" : typed); setOpen(o => !o);
    }}
      aria-haspopup="dialog" aria-expanded={open} aria-controls={open ? panelId : undefined} aria-label={`${label}: ${chosen?.name ?? (typed || "any language")}`}
      className="flex h-9 max-w-[13rem] items-center gap-2 rounded-full border border-[#e7e1f3] bg-white pr-2.5 pl-1.5 text-[13px] text-slate-500 outline-none focus-visible:ring-2 focus-visible:ring-[#b9a6f5] disabled:cursor-not-allowed disabled:opacity-60 dark:border-white/10 dark:bg-[#26232e] dark:text-[#a9a3b5]">
      <Logo option={chosen} size="sm" />
      <span className="shrink-0">in</span>
      <span className={cn("truncate font-semibold", typed ? "text-slate-900 dark:text-[#ece8f3]" : "font-normal")}>{chosen?.name ?? (typed || "any language")}</span>
      <ChevronDown aria-hidden className={cn("size-4 shrink-0 transition", open && "rotate-180")} />
    </button>

    {open && <div ref={panel} id={panelId} role="dialog" aria-label={label} style={{ left: place.left, width: place.width }}
      className="absolute top-full z-30 mt-2 max-h-[min(34rem,70vh)] overflow-y-auto rounded-3xl border border-[#e7e1f3] bg-white p-3 shadow-[0_24px_50px_-20px_rgb(40_10_90/0.35)] dark:border-white/10 dark:bg-[#26232e]">
      <button type="button" aria-pressed={!typed} onClick={() => pick("")} className={tile(!typed)}>
        <Logo option={null} />
        <span className="min-w-0 flex-1">Any language<span className={cn("block text-xs font-normal", muted)}>The AI picks one the role uses</span></span>
        {!typed && <Check aria-hidden className="size-4 shrink-0" />}
      </button>
      {CODING_LANGUAGE_GROUPS.map(group => <section key={group} className="mt-3">
        <h4 className={cn("px-1 pb-1.5 text-xs font-semibold", muted)}>{group}</h4>
        <div className="grid grid-cols-2 gap-1.5 sm:grid-cols-3">{CODING_LANGUAGES.filter(l => l.group === group).map(option => {
          const on = chosen?.name === option.name;
          return <button key={option.name} type="button" aria-pressed={on} onClick={() => pick(option.name)} className={tile(on)}>
            <span className="min-w-0 flex-1 truncate">{option.name}</span><Logo option={option} />
          </button>;
        })}</div>
      </section>)}
      <form className="mt-3 flex items-center gap-2 border-t border-[#e7e1f3] pt-3 dark:border-white/10"
        onSubmit={e => { e.preventDefault(); if (other.trim()) pick(other.trim().replace(/\s+/g, " ")); }}>
        <input value={other} onChange={e => setOther(e.target.value)} maxLength={100} placeholder="Other, e.g. Rust or VBA" aria-label="Other language"
          className="h-9 min-w-0 flex-1 rounded-full border border-[#e7e1f3] bg-white px-3.5 text-[13px] text-slate-900 outline-none placeholder:text-slate-400 focus-visible:ring-2 focus-visible:ring-[#b9a6f5] dark:border-white/10 dark:bg-[#1d1b22] dark:text-[#ece8f3] dark:placeholder:text-[#8c84a0]" />
        <button type="submit" disabled={!other.trim()} className={buttonClass({ variant: "lavender", size: "sm", className: "h-9" })}>Use</button>
      </form>
    </div>}
  </div>;
}
