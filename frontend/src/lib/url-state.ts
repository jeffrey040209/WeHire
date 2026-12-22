/** Keep page choices in the address bar, so a reload or a shared link opens the same view.
 * replaceState adds no history entry, and Next keeps useSearchParams in step without a navigation. */
export function setSearchParams(values: Record<string, string | number | null>) {
  const url = new URL(window.location.href);
  for (const [key, value] of Object.entries(values)) {
    if (value === null) url.searchParams.delete(key);
    else url.searchParams.set(key, String(value));
  }
  if (url.href !== window.location.href) window.history.replaceState(null, "", url);
}
