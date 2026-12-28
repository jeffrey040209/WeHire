"use client";

import { Moon, Sun } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useId, useSyncExternalStore, type ChangeEvent, type MouseEvent } from "react";
import { cn } from "@/components/ui/styles";
import { getPreference, resolve, setPreference, subscribe, type ColorMode, type ThemePreference } from "@/lib/theme";

const options = [
  { value: "light", label: "Light theme", Icon: Sun },
  { value: "dark", label: "Dark theme", Icon: Moon },
] as const satisfies readonly { value: ColorMode; label: string; Icon: typeof Sun }[];

/** Current preference; null during server render and hydration (storage is client-only). */
export function useThemePreference() {
  return useSyncExternalStore(subscribe, getPreference, () => null);
}

/** The mode in use ("system" resolved to light or dark); null during server render and hydration. */
function useColorMode() {
  return useSyncExternalStore(subscribe, () => resolve(getPreference()), () => null);
}

/** Keeps the theme in sync with other tabs on pages without a toggle. */
export function ThemeWatcher() {
  useEffect(() => subscribe(() => {}), []);
  return null;
}

/** One-click light/dark switch: shows the current mode's icon, which turns into the other's on click. */
export function ThemeButton({ className }: { className?: string }) {
  const preference = useColorMode();
  const reduce = useReducedMotion();
  const dark = preference === "dark";
  const label = dark ? "Switch to light theme" : "Switch to dark theme";

  function toggle(event: MouseEvent<HTMLButtonElement>) {
    const rect = event.currentTarget.getBoundingClientRect();
    setPreference(dark ? "light" : "dark", { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
  }

  return <button type="button" onClick={toggle} aria-label={label} title={label}
    className={cn("relative grid size-11 shrink-0 place-items-center overflow-hidden rounded-full bg-white/80 text-slate-600 ring-1 ring-inset ring-slate-200/70 transition hover:bg-white hover:text-slate-900 hover:shadow-lift active:scale-95 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-600 dark:bg-white/[0.05] dark:text-[#c9c6e3] dark:ring-white/10 dark:hover:bg-white/[0.08] dark:hover:text-white", className)}>
    <AnimatePresence initial={false} mode="popLayout">
      {preference !== null && <motion.span key={dark ? "moon" : "sun"} className="grid place-items-center"
        initial={reduce ? { opacity: 0 } : { opacity: 0, rotate: -90, scale: 0.4, y: 10 }}
        animate={{ opacity: 1, rotate: 0, scale: 1, y: 0 }}
        exit={reduce ? { opacity: 0 } : { opacity: 0, rotate: 90, scale: 0.4, y: -10 }}
        transition={{ type: "spring", stiffness: 420, damping: 24 }}>
        {dark ? <Moon aria-hidden className="size-[18px]" /> : <Sun aria-hidden className="size-[18px]" />}
      </motion.span>}
    </AnimatePresence>
  </button>;
}

/** Light / Dark segmented control (native radios, so arrow keys work). */
export function ThemeToggle({ className }: { className?: string }) {
  const preference = useColorMode();
  const name = useId();

  function choose(event: ChangeEvent<HTMLInputElement>, value: ThemePreference) {
    const rect = (event.currentTarget.parentElement ?? event.currentTarget).getBoundingClientRect();
    setPreference(value, { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 });
  }

  return <fieldset className={cn("glass inline-flex shrink-0 items-center gap-0.5 rounded-full p-1", className)}>
    <legend className="sr-only">Colour theme</legend>
    {options.map(({ value, label, Icon }) => <label key={value} title={label} className="relative grid size-7 cursor-pointer place-items-center rounded-full text-slate-500 transition-colors hover:text-slate-900 has-[:checked]:text-slate-900 has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-brand-600">
      <input type="radio" name={name} value={value} checked={preference === value} onChange={event => choose(event, value)} className="peer sr-only" />
      {preference === value && <motion.span aria-hidden layoutId={`${name}-pill`} transition={{ type: "spring", stiffness: 520, damping: 36 }} className="absolute inset-0 rounded-full bg-white shadow-sm ring-1 ring-black/5 dark:bg-white/15 dark:ring-white/10" />}
      <Icon aria-hidden className="relative size-3.5" />
      <span className="sr-only">{label}</span>
    </label>)}
  </fieldset>;
}
