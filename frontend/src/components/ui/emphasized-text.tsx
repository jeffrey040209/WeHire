import { Fragment } from "react";

/** A small safe subset: only **bold** markers become markup; React escapes all text. */
export function EmphasizedText({ text }: { text: string }) {
  return <>{text.split(/(\*\*[^*\n]+\*\*)/g).map((part, index) =>
    part.startsWith("**") && part.endsWith("**")
      ? <strong key={index} className="font-semibold text-slate-900 dark:text-slate-100">{part.slice(2, -2)}</strong>
      : <Fragment key={index}>{part}</Fragment>)}</>;
}
