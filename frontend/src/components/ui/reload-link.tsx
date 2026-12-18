"use client";
import type { AnchorHTMLAttributes, MouseEvent } from "react";

/**
 * Navigation tab that always loads the page fresh, including the tab already open. The app keeps
 * visited pages mounted (cacheComponents), so a client-side link would show the old state and data.
 * Ctrl/Cmd/Shift/middle-click keep the browser's normal behaviour (new tab or window).
 */
export function ReloadLink({ href, onClick, ...rest }: AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) {
  function reload(event: MouseEvent<HTMLAnchorElement>) {
    onClick?.(event);
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    window.location.assign(href);
  }
  return <a href={href} onClick={reload} {...rest} />;
}
