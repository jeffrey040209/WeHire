/**
 * Staff sidebar width preference ("full" | "rail"), stored in localStorage. The choice is written to
 * <html data-sidebar>, which `[[data-sidebar=rail]_&]:` classes read, so it applies before first paint.
 */
const KEY = "wehire-sidebar";
const listeners = new Set<() => void>();

/** Runs in <head> before first paint so a collapsed sidebar never flashes open. */
export const sidebarScript = `(function(){try{if(localStorage.getItem("${KEY}")==="rail")document.documentElement.setAttribute("data-sidebar","rail")}catch(e){}})()`;

export function isRail() {
  return document.documentElement.getAttribute("data-sidebar") === "rail";
}

export function setRail(rail: boolean) {
  const root = document.documentElement;
  if (rail) root.setAttribute("data-sidebar", "rail"); else root.removeAttribute("data-sidebar");
  try { localStorage.setItem(KEY, rail ? "rail" : "full"); } catch { /* storage unavailable: still applies to this page view */ }
  listeners.forEach(notify => notify());
}

export function subscribeRail(notify: () => void) {
  listeners.add(notify);
  return () => { listeners.delete(notify); };
}
