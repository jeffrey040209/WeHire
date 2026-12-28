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

/** How long the sky takes to change, in ms. */
const SKY_MS = 2200;

/**
 * The theme changes like the sky. Behind the outgoing page sits a sky gradient (sunset at dusk, sunrise at dawn) that
 * glows through as that page fades; the new theme closes in from the edges of the screen toward the centre through a
 * wide soft ring, so the middle keeps the last warm light and changes last. A stylesheet installed just for the view
 * transition, so the effect lives in one place.
 */
const SKIES = {
  dark: "radial-gradient(circle at 50% 50%, #ffb070 0%, #f2728f 32%, #8b5cf6 64%, #2d2459 100%)",
  light: "radial-gradient(circle at 50% 50%, #ffd29a 0%, #ff9fb4 34%, #b9a4fb 68%, #dfe4ff 100%)",
};

function skyStyle(next: ColorMode) {
  const dusk = next === "dark";
  const ease = `${SKY_MS}ms cubic-bezier(0.45, 0, 0.2, 1) both`;
  return `
/* The ring's radius, registered so it can be animated (100% reaches the screen's corners). */
@property --wehire-sky-ring { syntax: "<percentage>"; inherits: false; initial-value: 0%; }
html::view-transition-group(root) { background-image: ${SKIES[next]}; }
html::view-transition-old(root) { animation: wehire-sky-old ${ease}; }
html::view-transition-new(root) {
  /* Clear inside the ring, solid outside it, with a wide soft edge: the new theme shows from the edges inward. */
  mask-image: radial-gradient(circle farthest-corner at 50% 50%, transparent calc(var(--wehire-sky-ring) - 28%), #000 var(--wehire-sky-ring));
  animation: wehire-sky-new ${ease};
}
@keyframes wehire-sky-new { from { --wehire-sky-ring: 128%; opacity: 0.75; } to { --wehire-sky-ring: 0%; opacity: 1; } }
@keyframes wehire-sky-old {
  0% { opacity: 1; filter: brightness(1); }
  /* At dawn the dark page gives way sooner, so the centre glows with sunrise rather than staying murky. */
  55% { opacity: ${dusk ? 0.6 : 0.35}; filter: brightness(${dusk ? 0.92 : 1.3}); }
  100% { opacity: ${dusk ? 0.45 : 0.15}; filter: brightness(${dusk ? 0.78 : 1.5}); }
}`;
}

/** Changes the preference. When supported, the page changes over slowly like the sky at dusk or dawn. `origin` (where
 * the toggle was clicked) is accepted for existing callers but no longer shapes the change. */
export function setPreference(preference: ThemePreference, origin?: { x: number; y: number }) {
  void origin;
  try {
    localStorage.setItem(KEY, preference);
  } catch { /* storage unavailable: still apply for this page view */ }

  const next = resolve(preference);
  const current = document.documentElement.getAttribute("data-mode");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (next !== current && !reduceMotion && typeof document.startViewTransition === "function") {
    const style = document.createElement("style");
    style.textContent = skyStyle(next);
    document.head.appendChild(style);
    const transition = document.startViewTransition(() => apply(next));
    transition.finished.finally(() => style.remove()).catch(() => {});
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
