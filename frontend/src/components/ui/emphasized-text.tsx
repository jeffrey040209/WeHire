import { Fragment, type ReactNode } from "react";

const boldClass = "font-bold text-slate-900"; // slate is inverted in dark mode, so this stays high-contrast there too

/** Safe emphasis only: source text is never interpreted as HTML. */
export function EmphasizedText({ text, highlights = [] }: { text: string; highlights?: string[] }) {
  // Honour explicit model emphasis; use context-backed matches only for older plain text.
  if (/\*\*[^*\n]+\*\*/.test(text)) {
    return <>{text.split(/(\*\*[^*\n]+\*\*)/g).map((part, index) =>
      part.startsWith("**") && part.endsWith("**")
        ? <strong key={index} className={boldClass}>{part.slice(2, -2)}</strong>
        : <Fragment key={index}>{part}</Fragment>)}</>;
  }
  const phrases = [...new Set([...highlights, ...(text.match(/\b\d+(?:\.\d+)?\s*%/g) ?? [])])]
    .map(value => value.trim()).filter(value => value.length >= 2 && value.length <= 160)
    .sort((a, b) => b.length - a.length);
  const folded = text.toLocaleLowerCase();
  const pieces: ReactNode[] = [];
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
    pieces.push(text.slice(offset, start));
    pieces.push(<strong key={start} className={boldClass}>{text.slice(start, start + length)}</strong>);
    offset = start + length;
    count += 1;
  }
  pieces.push(text.slice(offset));
  return <>{pieces}</>;
}
