import { cn } from "@/components/ui/styles";

/**
 * WeHire's feedback-form mark: a page with a folded corner and three answer rows (a dot and a pill), in the brand
 * purples so it reads as WeHire's own form. Drawn on a 48×66 grid; it centres inside a square icon box.
 */
export function FormMark({ className }: { className?: string }) {
  return <svg aria-hidden data-button-icon viewBox="0 0 48 66" className={cn("size-4 shrink-0", className)}>
    <path fill="#5b3bd0" d="M5 0h26l17 17v44a5 5 0 0 1-5 5H5a5 5 0 0 1-5-5V5a5 5 0 0 1 5-5z" />
    <path fill="#3f2896" d="M31 0l17 17H35a4 4 0 0 1-4-4z" />
    <g fill="#fff">
      <circle cx="12.7" cy="27.4" r="2.5" /><rect x="18.7" y="25" width="18.8" height="4.8" rx="2.4" />
      <circle cx="12.7" cy="36.4" r="2.5" /><rect x="18.7" y="34" width="18.8" height="4.8" rx="2.4" />
      <circle cx="12.7" cy="45.4" r="2.5" /><rect x="18.7" y="43" width="18.8" height="4.8" rx="2.4" />
    </g>
  </svg>;
}

/**
 * WeHire's prep-sheet mark: the same folded page in green with a small table (topic | questions), for the interview
 * prep sheet. Same 48×66 grid as FormMark so the two sit side by side evenly.
 */
export function SheetMark({ className }: { className?: string }) {
  return <svg aria-hidden data-button-icon viewBox="0 0 48 66" className={cn("size-4 shrink-0", className)}>
    <path fill="#13a06b" d="M5 0h26l17 17v44a5 5 0 0 1-5 5H5a5 5 0 0 1-5-5V5a5 5 0 0 1 5-5z" />
    <path fill="#0b7a50" d="M31 0l17 17H35a4 4 0 0 1-4-4z" />
    <rect x="10" y="28" width="28" height="22" rx="1.6" fill="#f2fbf6" />
    <g fill="#13a06b">
      <rect x="11.6" y="29.6" width="7.4" height="5.2" rx=".8" /><rect x="20.6" y="29.6" width="15.8" height="5.2" rx=".8" />
      <rect x="11.6" y="36.4" width="7.4" height="5.2" rx=".8" /><rect x="20.6" y="36.4" width="15.8" height="5.2" rx=".8" />
      <rect x="11.6" y="43.2" width="7.4" height="5.2" rx=".8" /><rect x="20.6" y="43.2" width="15.8" height="5.2" rx=".8" />
    </g>
  </svg>;
}
