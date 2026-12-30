/** Shared class recipes. Plain functions so server and client components can both use them. */

export function cn(...classes: (string | false | null | undefined)[]) {
  return classes.filter(Boolean).join(" ");
}

type Variant = "primary" | "secondary" | "ghost" | "danger" | "soft" | "lavender";
type Size = "sm" | "md" | "lg";

// Text buttons hide icons by default. Spinners, back arrows and icons marked data-button-icon stay visible.
const base =
  "relative inline-flex select-none items-center justify-center gap-2 whitespace-nowrap rounded-full font-semibold transition-[background-color,border-color,color,box-shadow,transform] duration-200 ease-out active:scale-[0.97] disabled:pointer-events-none disabled:opacity-50 [&_svg]:size-4 [&_svg]:shrink-0 [&:not([aria-label])_svg:not([data-spinner]):not([data-button-icon]):not(.lucide-arrow-left):not(.lucide-chevron-left)]:hidden";

const variants: Record<Variant, string> = {
  primary: "btn-accent text-white shadow-brand ring-1 ring-inset ring-white/15 hover:-translate-y-px hover:shadow-[0_14px_30px_-10px_var(--color-accent-glow)]",
  secondary: "glass text-slate-700 hover:-translate-y-px hover:text-slate-900 hover:shadow-lift",
  ghost: "text-slate-600 hover:bg-slate-100 hover:text-slate-900",
  danger: "bg-[linear-gradient(135deg,#dc2626,#991b1b)] text-white shadow-sm ring-1 ring-inset ring-white/15 hover:-translate-y-px hover:shadow-lg",
  soft: "bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-100 hover:bg-brand-100",
  // Tinted pill with no ring, for a secondary action beside a white button. Dark mode: solid white like the primary
  // button there (hex: slate is inverted in dark mode).
  lavender: "bg-[#f0ebff] text-[#4c2fb8] hover:bg-[#e4dbff] dark:bg-[#ececec] dark:text-[#171717] dark:hover:bg-white",
};

const sizes: Record<Size, string> = {
  sm: "h-8 px-3.5 text-xs",
  md: "h-10 px-4.5 text-sm",
  lg: "h-12 px-6 text-[1rem]",
};

export function buttonClass({ variant = "primary", size = "md", className }: { variant?: Variant; size?: Size; className?: string } = {}) {
  return cn(base, variants[variant], sizes[size], className);
}

/** Field look shared by inputs and text boxes; the corner radius is added by each recipe below. */
const fieldClass =
  "block w-full border border-slate-200 bg-field px-4 text-[1rem] text-slate-900 shadow-[inset_0_1px_2px_rgb(0_0_0/0.04)] outline-none transition placeholder:text-slate-400 hover:border-slate-300 focus:border-brand-400 focus:ring-4 focus:ring-brand-100 focus-visible:outline-none disabled:cursor-not-allowed disabled:bg-slate-50 disabled:text-slate-500 aria-[invalid=true]:border-red-400 aria-[invalid=true]:focus:ring-red-100";

/** Single-line inputs and selects: one pill shape across the app. */
export const inputClass = cn(fieldClass, "rounded-full");

/** Multi-line text boxes: softly rounded, since a pill shape distorts tall boxes. */
export const textareaClass = cn(fieldClass, "rounded-2xl");

/** Short free-text box: starts one line tall (placeholder vertically centred) and grows with its content. */
export const autoTextareaClass = cn(textareaClass, "field-sizing-content min-h-12 max-h-64 resize-none py-3 leading-6");

/** Frosted glass card. */
export const cardClass = "glass rounded-3xl";

/** Interactive glass card: cursor spotlight + lift on hover. */
export const interactiveCardClass = "glass spotlight rounded-3xl transition duration-300 hover:-translate-y-1 hover:shadow-lift";
