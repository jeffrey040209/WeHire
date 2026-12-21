import { Fragment } from "react";

const boldClass = "font-bold text-slate-900"; // slate is inverted in dark mode, so this stays high-contrast there too
const MARKUP = /(\*\*[^*\n]+\*\*)/g;

/** Text with **bold** marks around highlight phrases (and percentages). Text that already carries marks is
 *  returned unchanged: explicit emphasis wins. At most eight phrases per text, matched as whole words. */
export function markEmphasis(text: string, highlights: string[] = []) {
  if (/\*\*[^*\n]+\*\*/.test(text)) return text;
  const phrases = [...new Set([...highlights, ...(text.match(/\b\d+(?:\.\d+)?\s*%/g) ?? [])])]
    .map(value => value.trim()).filter(value => value.length >= 2 && value.length <= 160 && !/[*\n]/.test(value))
    .sort((a, b) => b.length - a.length);
  if (!phrases.length) return text;
  const folded = text.toLocaleLowerCase();
  let marked = "";
  let offset = 0;
  let count = 0;
  while (offset < text.length && count < 8) {
    let start = -1;
    let length = 0;
    for (const phrase of phrases) {
      let found = folded.indexOf(phrase.toLocaleLowerCase(), offset);
      // Match complete words (e.g. SQL must not highlight part of MySQL).
      while (found !== -1 && (/[\p{L}\p{N}_]/u.test(text[found - 1] ?? "") ||
             /[\p{L}\p{N}_]/u.test(text[found + phrase.length] ?? ""))) {
        found = folded.indexOf(phrase.toLocaleLowerCase(), found + 1);
      }
      if (found !== -1 && (start === -1 || found < start)) {
        start = found;
        length = phrase.length;
      }
    }
    if (start === -1) break;
    marked += `${text.slice(offset, start)}**${text.slice(start, start + length)}**`;
    offset = start + length;
    count += 1;
  }
  return marked + text.slice(offset);
}

/** Safe emphasis only: source text is never interpreted as HTML. */
export function EmphasizedText({ text, highlights = [] }: { text: string; highlights?: string[] }) {
  return <>{markEmphasis(text, highlights).split(MARKUP).map((part, index) => /^\*\*[^*\n]+\*\*$/.test(part)
    ? <strong key={index} className={boldClass}>{part.slice(2, -2)}</strong>
    : <Fragment key={index}>{part}</Fragment>)}</>;
}
