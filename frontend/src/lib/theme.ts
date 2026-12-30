/**
 * Colour-mode preference ("light" | "dark" | "system"), stored in localStorage. Light is the default; "system"
 * follows the device's light or dark setting and changes with it.
 * The resolved mode is written to <html data-mode>, which globals.css reads.
 * Safe to import from client components only (touches window/document at call time).
 */

export type ColorMode = "light" | "dark";
export type ThemePreference = ColorMode | "system";

const KEY = "wehire-theme";
const listeners = new Set<() => void>();

/** Runs in <head> before first paint so the stored mode never flashes. Keep in sync with resolve(). */
export const themeScript = `(function(){try{var p=localStorage.getItem("${KEY}");var d=p==="dark"||(p==="system"&&matchMedia("(prefers-color-scheme: dark)").matches);var r=document.documentElement;r.setAttribute("data-mode",d?"dark":"light");r.style.colorScheme=d?"dark":"light"}catch(e){}})()`;

export function getPreference(): ThemePreference {
  try {
    const value = localStorage.getItem(KEY);
    return value === "dark" || value === "system" ? value : "light";
  } catch { return "light"; }
}

const DARK_QUERY = "(prefers-color-scheme: dark)";

export function resolve(preference: ThemePreference): ColorMode {
  if (preference === "system") return window.matchMedia(DARK_QUERY).matches ? "dark" : "light";
  return preference === "dark" ? "dark" : "light";
}

function apply(mode: ColorMode) {
  const root = document.documentElement;
  root.setAttribute("data-mode", mode);
  root.style.colorScheme = mode;
}

/**
 * Changes the preference. When supported, the new theme grows out as a circle from `origin` (where the toggle was
 * clicked) until it covers the whole screen; without an origin it grows from the centre.
 */
export function setPreference(preference: ThemePreference, origin?: { x: number; y: number }) {
  try {
    localStorage.setItem(KEY, preference);
  } catch { /* storage unavailable: still apply for this page view */ }

  const next = resolve(preference);
  const current = document.documentElement.getAttribute("data-mode");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (next !== current && !reduceMotion && typeof document.startViewTransition === "function") {
    const { x, y } = origin ?? { x: window.innerWidth / 2, y: window.innerHeight / 2 };
    const transition = document.startViewTransition(() => apply(next));
    transition.ready.then(() => {
      // Far enough to reach the screen's furthest corner.
      const radius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
      document.documentElement.animate(
        { clipPath: [`circle(0px at ${x}px ${y}px)`, `circle(${radius}px at ${x}px ${y}px)`] },
        { duration: 650, easing: "cubic-bezier(0.22, 1, 0.36, 1)", pseudoElement: "::view-transition-new(root)" },
      );
    }).catch(() => {});
  } else {
    apply(next);
  }
  listeners.forEach(listener => listener());
}

/** Subscribes to preference changes from this tab and other tabs, and to the device's mode while on "system". */
export function subscribe(listener: () => void) {
  listeners.add(listener);
  const sync = () => { apply(resolve(getPreference())); listener(); };
  const storage = (event: StorageEvent) => { if (event.key === KEY || event.key === null) sync(); };
  const media = window.matchMedia(DARK_QUERY);
  const device = () => { if (getPreference() === "system") sync(); };
  window.addEventListener("storage", storage);
  media.addEventListener("change", device);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", storage);
    media.removeEventListener("change", device);
  };
}
