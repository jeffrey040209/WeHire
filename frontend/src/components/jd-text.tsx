import type { ReactNode } from "react";
import { EmphasizedText, markEmphasis } from "@/components/ui/emphasized-text";
import { cn } from "@/components/ui/styles";

/** Section headings the vacancy draft writes into the job description, matched case-insensitively. */
const HEADINGS = new Set(["about the role", "key responsibilities", "responsibilities", "requirements", "nice to have",
  "tech stack", "employment details", "what you'll gain", "what you’ll gain", "company information"]);
const PROJECT = /^project stack:\s*/i;
const COMMON = /^common for this role:\s*/i;
const BULLET = /^\s*[•\-–*]\s+/;

const isHeading = (line: string) => HEADINGS.has(line.trim().replace(/:$/, "").toLowerCase());

/** Commas between items only, not inside "(e.g. A, B)". */
function items(line: string) {
  const out: string[] = [];
  let depth = 0, current = "";
  for (const char of line) {
    if (char === "(") depth += 1;
    if (char === ")") depth = Math.max(0, depth - 1);
    if (char === "," && depth === 0) { if (current.trim()) out.push(current.trim()); current = ""; }
    else current += char;
  }
  if (current.trim()) out.push(current.trim());
  return out;
}

/** Keeps the draft's emphasis when it is kept as plain text: highlight phrases become **bold** marks, line
 *  by line, while headings and tech stack lines stay untouched. */
export function emphasizeDraft(text: string, highlights: string[]) {
  if (!highlights.length) return text;
  return text.split("\n").map(line => !line.trim() || isHeading(line) || PROJECT.test(line) || COMMON.test(line)
    ? line : markEmphasis(line, highlights)).join("\n");
}

/** Same technology grouping in the preview, the saved description and clipboard output. */
export function commonTechnologies(project: string[], common: string[], legacy: string[]) {
  const seen = new Set(project.map(item => item.toLocaleLowerCase()));
  return [...common, ...legacy].filter(item => {
    const key = item.toLocaleLowerCase();
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/** Project technologies (named in selected documents) kept apart from typical role technologies.
 *  `candidate` drops the staff-only notes about sources. */
export function TechStack({ project, common, legacy = [], candidate = false, className }: { project: string[]; common: string[]; legacy?: string[]; candidate?: boolean; className?: string }) {
  common = commonTechnologies(project, common, legacy);
  if (!project.length && !common.length) return null;
  const group = (label: string, note: string, list: string[], sourced: boolean) => list.length ? <div>
    <div className="flex items-center gap-3">
      <p className="shrink-0 text-[12px] font-semibold uppercase tracking-[0.16em] text-slate-500">{label}</p>
      <span aria-hidden className="h-px flex-1 bg-gradient-to-r from-slate-200 to-transparent" />
      <span className="shrink-0 text-xs tabular-nums text-slate-400">{list.length}</span>
    </div>
    {!candidate && <p className="mt-1 text-xs text-slate-400">{note}</p>}
    <ul aria-label={label} className="mt-3 flex flex-wrap gap-2">{list.map(item => {
      // "Tool (e.g. A or B)": the term leads, the examples sit quieter beside it.
      const [, term, examples] = item.match(/^(.*?)\s*(\(e\.g\..*\))$/) ?? [, item, ""];
      return <li key={item} className={cn("inline-flex items-center gap-2 rounded-full py-1 pl-2.5 pr-3 text-[14px] font-medium leading-5 transition-colors", sourced
        ? "bg-brand-600 text-white shadow-[0_6px_14px_-6px_var(--color-accent-glow)] hover:bg-brand-700 dark:bg-brand-500 dark:text-[#1b1233] dark:shadow-none dark:hover:bg-brand-600"
        : "bg-brand-100 text-brand-700 hover:bg-brand-200 dark:bg-brand-500/[0.18] dark:text-brand-700 dark:ring-1 dark:ring-inset dark:ring-brand-500/25 dark:hover:bg-brand-500/[0.28]")}>
        <span aria-hidden className={cn("size-1.5 shrink-0 rounded-full", sourced ? "bg-white dark:bg-[#1b1233]" : "bg-brand-500 dark:bg-brand-400")} />
        <span>{term}{examples && <span className={cn("ml-1 font-normal", sourced ? "text-white/70 dark:text-[#1b1233]/70" : "text-brand-500 dark:text-slate-500")}>{examples}</span>}</span>
      </li>;
    })}</ul>
  </div> : null;
  return <section className={cn("rounded-2xl border border-slate-200/70 bg-white/60 p-5 dark:border-white/10 dark:bg-white/[0.03]", className)}>
    <h4 className="font-semibold tracking-tight">Tech Stack</h4>
    <div className="mt-4 space-y-6">
      {group(candidate ? "Used in this project" : "From project documents", "Named in your selected sources", project, true)}
      {group("Common for this role", "Typical expectations to confirm", common, false)}
    </div>
  </section>;
}

type Block = { kind: "heading"; text: string } | { kind: "list"; items: string[] } | { kind: "text"; text: string } | { kind: "tech"; project: string[]; common: string[] };

function blocks(text: string): Block[] {
  const out: Block[] = [];
  let section = "";
  for (const raw of text.split("\n")) {
    const line = raw.trimEnd();
    if (!line.trim()) continue;
    if (isHeading(line)) { section = line.trim().replace(/:$/, "").toLowerCase(); out.push({ kind: "heading", text: line.trim().replace(/:$/, "") }); continue; }
    const last = out.at(-1);
    if (section === "tech stack" && (PROJECT.test(line) || COMMON.test(line))) {
      const tech = last?.kind === "tech" ? last : (out.push({ kind: "tech", project: [], common: [] }), out.at(-1) as Extract<Block, { kind: "tech" }>);
      if (PROJECT.test(line)) tech.project.push(...items(line.replace(PROJECT, "")));
      else tech.common.push(...items(line.replace(COMMON, "")));
      continue;
    }
    if (BULLET.test(line)) {
      const item = line.replace(BULLET, "");
      if (last?.kind === "list") last.items.push(item); else out.push({ kind: "list", items: [item] });
      continue;
    }
    out.push({ kind: "text", text: line.trim() });
  }
  return out;
}

/** Formatted view of a job description or responsibilities text: headings, bullet lists, **bold** marks
 *  and the tech stack as chips. The text itself stays plain, so it remains editable everywhere. */
export function JdText({ text, candidate = false, className, empty }: { text: string; candidate?: boolean; className?: string; empty?: ReactNode }) {
  const parsed = blocks(text);
  if (!parsed.length) return <>{empty ?? null}</>;
  return <div className={cn("space-y-3 break-words text-sm leading-7 text-slate-700 dark:text-slate-600", className)}>{parsed.map((block, index) => {
    // The chip card carries its own "Tech Stack" title.
    if (block.kind === "heading" && parsed[index + 1]?.kind === "tech" && block.text.toLowerCase() === "tech stack") return null;
    if (block.kind === "heading") return <h4 key={index} className={cn("font-semibold text-slate-900 dark:text-white", index > 0 && "pt-2")}>{block.text}</h4>;
    if (block.kind === "list") return <ul key={index} className="list-disc space-y-1 pl-5 marker:text-brand-400">{block.items.map((item, n) => <li key={n}><EmphasizedText text={item} /></li>)}</ul>;
    if (block.kind === "tech") return <TechStack key={index} project={block.project} common={block.common} candidate={candidate} className="mt-1" />;
    return <p key={index}><EmphasizedText text={block.text} /></p>;
  })}</div>;
}

/** Plain text for one-line previews: no bold marks. */
export const plainText = (text: string) => text.replace(/\*\*([^*\n]+)\*\*/g, "$1");
