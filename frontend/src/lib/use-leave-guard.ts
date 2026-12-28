"use client";

import { useEffect, useRef } from "react";

/**
 * While `active`, keeps the user on the current page: in-app links and the browser Back
 * button call `onBlocked` instead of navigating, and closing or reloading the tab asks
 * the browser to confirm (browsers only allow a confirmation there, not a hard block).
 * `onBlocked` gets `proceed`, which turns the guard off for good and carries on where the
 * user was heading (the same link, or Back), for a page that asks first.
 */
export function useLeaveGuard(active: boolean, onBlocked: (proceed: () => void) => void) {
  const blocked = useRef(onBlocked);
  const released = useRef(false);
  const enabled = useRef(active);
  const release = () => { released.current = true; enabled.current = false; };
  // A duplicate history entry for this page absorbs one Back press while the guard is on.
  const armed = useRef(false);
  useEffect(() => { blocked.current = onBlocked; enabled.current = active && !released.current; });

  useEffect(() => {
    const pop = () => {
      if (!enabled.current) { armed.current = false; return; }
      history.pushState(history.state, "", location.href);
      // Back past this page and the entry that absorbed the first press.
      blocked.current(() => { release(); history.go(-2); });
    };
    addEventListener("popstate", pop);
    return () => removeEventListener("popstate", pop);
  }, []);

  useEffect(() => {
    if (!active) return;
    if (!armed.current) { history.pushState(history.state, "", location.href); armed.current = true; }
    const unload = (event: BeforeUnloadEvent) => { if (enabled.current) { event.preventDefault(); event.returnValue = ""; } };
    const click = (event: MouseEvent) => {
      if (!enabled.current || event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const link = event.target instanceof Element ? event.target.closest<HTMLAnchorElement>("a[href]") : null;
      if (!link || link.target === "_blank" || link.hasAttribute("download")) return;
      const url = new URL(link.href, location.href);
      if (url.origin === location.origin && url.pathname === location.pathname && url.search === location.search) return;
      // Capture phase on document runs before React's handlers, so Next.js links never navigate.
      event.preventDefault();
      event.stopPropagation();
      blocked.current(() => { release(); link.click(); });
    };
    addEventListener("beforeunload", unload);
    document.addEventListener("click", click, true);
    return () => { removeEventListener("beforeunload", unload); document.removeEventListener("click", click, true); };
  }, [active]);
}
