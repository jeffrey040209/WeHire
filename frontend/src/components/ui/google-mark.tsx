import { cn } from "@/components/ui/styles";

// The "G" outline (Google's sign-in mark, 48×48 grid), used as a mask so the colours can blend into each other.
const G_SHAPE = encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">
<path d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"/>
<path d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"/>
<path d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"/>
<path d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"/>
</svg>`);
const mask = `url("data:image/svg+xml,${G_SHAPE}")`;

/** Google's "G" with its colours blending around the ring (red, blue, green, yellow), for "connected with Google" spots. */
export function GoogleMark({ className }: { className?: string }) {
  return <span aria-hidden className={cn("inline-block size-4 shrink-0", className)} style={{
    maskImage: mask, WebkitMaskImage: mask, maskSize: "contain", WebkitMaskSize: "contain", maskRepeat: "no-repeat", WebkitMaskRepeat: "no-repeat", maskPosition: "center",
    background: "conic-gradient(from 0deg, #ff4131 0deg, #ff4131 52deg, #3186ff 84deg, #3186ff 128deg, #00a94f 168deg, #00a94f 205deg, #ffcc00 240deg, #ffcc00 285deg, #ff4131 330deg)",
  }} />;
}

/** Google Meet's camera mark (its own colours), for "Join Meet" buttons on meet.google.com links. */
export function GoogleMeetMark({ className }: { className?: string }) {
  return <svg aria-hidden data-button-icon viewBox="0 0 87.5 72" className={cn("size-4 shrink-0", className)}>
    <path fill="#00832d" d="M49.5 36l8.53 9.75 11.47 7.33 2-17.02-2-16.64-11.69 6.44z" />
    <path fill="#0066da" d="M0 51.5V66c0 3.315 2.685 6 6 6h14.5l3-10.96-3-9.54-9.95-3z" />
    <path fill="#e94235" d="M20.5 0L0 20.5l10.55 3 9.95-3 2.95-9.41z" />
    <path fill="#2684fc" d="M20.5 20.5H0v31h20.5z" />
    <path fill="#00ac47" d="M82.6 8.68L69.5 19.42v33.66l13.16 10.79c1.97 1.54 4.85.135 4.85-2.37V11c0-2.535-2.945-3.925-4.91-2.32zM49.5 36v15.5h-29V72h43c3.315 0 6-2.685 6-6V53.08z" />
    <path fill="#ffba00" d="M63.5 0h-43v20.5h29V36l20-16.57V6c0-3.315-2.685-6-6-6z" />
  </svg>;
}

/**
 * Gmail's "M" on a small white disc, so it stays readable on the purple Send buttons.
 * 24×24 like other button icons; the M sits centred at 14 units wide.
 */
export function GmailMark({ className, bare = false }: { className?: string; bare?: boolean }) {
  // bare: the M alone at full size, for light or neutral backgrounds (no white disc).
  return <svg aria-hidden data-button-icon viewBox={bare ? "52 42 88 66" : "0 0 24 24"} className={cn("size-4 shrink-0", className)}>
    {!bare && <circle cx="12" cy="12" r="12" fill="#fff" />}
    <g transform={bare ? undefined : "translate(5 6.75) scale(0.1591) translate(-52 -42)"}>
      <path fill="#4285f4" d="M58 108h14V74L52 59v43c0 3.32 2.69 6 6 6" />
      <path fill="#34a853" d="M120 108h14c3.32 0 6-2.69 6-6V59l-20 15" />
      <path fill="#fbbc04" d="M120 48v26l20-15v-8c0-7.42-8.47-11.65-14.4-7.2" />
      <path fill="#ea4335" d="M72 74V48l24 18 24-18v26L96 92" />
      <path fill="#c5221f" d="M52 51v8l20 15V48l-5.6-4.2c-5.94-4.45-14.4-.22-14.4 7.2" />
    </g>
  </svg>;
}

/** Google Calendar's "31" tile (its own colours), for calendar permissions and events. */
export function GoogleCalendarMark({ className }: { className?: string }) {
  // eslint-disable-next-line @next/next/no-img-element
  return <img aria-hidden data-button-icon src="/brand/google-calendar.png" alt="" width={16} height={16} className={cn("size-4 shrink-0", className)} />;
}
