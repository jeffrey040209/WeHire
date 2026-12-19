/**
 * Site worker pushing a cart of resumes from the running step toward the next one.
 * Decorative only: hidden from assistive tech, and from people who turn off motion (see globals.css).
 * Angles: a negative rotation swings a limb forward, toward the next step.
 */
function Leg({ far }: { far?: boolean }) {
  const pants = far ? "var(--sw-pants-far)" : "var(--sw-pants)";
  return <g className={far ? "sw-thigh sw-far" : "sw-thigh"}>
    <path d="M11 19 11 26" stroke={pants} strokeWidth="3.9" strokeLinecap="round" />
    <g className="sw-shin">
      <path d="M11 26 11 32.2" stroke={pants} strokeWidth="3.2" strokeLinecap="round" />
      <path d="M9.6 32.4c0-1.1.7-1.8 1.8-1.8h1.4c1.4 0 2.6.8 2.9 1.9l.1.5H9.6z" fill="var(--sw-shoe)" />
      <path d="M9.6 33h6.2" stroke="var(--sw-sole)" strokeWidth=".7" strokeLinecap="round" />
    </g>
  </g>;
}

/** Both arms reach forward to the cart handle. */
function Arm({ far }: { far?: boolean }) {
  const sleeve = far ? "var(--sw-vest-far)" : "var(--sw-vest)", skin = far ? "var(--sw-skin-far)" : "var(--sw-skin)";
  return <g transform={`rotate(${far ? -72 : -78} 13.4 11)`}>
    <path d="M13.4 11 13.4 16" stroke={sleeve} strokeWidth="2.9" strokeLinecap="round" />
    <g transform={`rotate(${far ? -16 : -10} 13.4 16)`}>
      <path d="M13.4 16 13.4 20" stroke={skin} strokeWidth="2.3" strokeLinecap="round" />
      <circle cx="13.4" cy="20.6" r="1.35" fill={skin} />
    </g>
  </g>;
}

function Worker() {
  return <svg viewBox="0 0 26 34" className="h-[34px] w-[26px] overflow-visible" fill="none">
    <ellipse cx="12" cy="33.4" rx="6" ry="1.1" fill="var(--sw-shadow)" className="sw-shadow" />
    <g className="sw-body">
      <g transform="rotate(14 11 20)">
        <Arm far />
        <Leg far />
        <path d="M11.2 18.6 13.2 11" stroke="var(--sw-vest)" strokeWidth="5.6" strokeLinecap="round" />
        <path d="M10.2 15.6l4.4 1.1" stroke="var(--sw-stripe)" strokeWidth="1" strokeLinecap="round" />
        <path d="M11 18.2 11.1 19.6" stroke="var(--sw-pants)" strokeWidth="5.4" strokeLinecap="round" />
        <Leg />
        <path d="M13.6 9.4 14 8" stroke="var(--sw-skin-far)" strokeWidth="1.8" strokeLinecap="round" />
        <circle cx="14.6" cy="5.3" r="3.25" fill="var(--sw-skin)" />
        <path d="M11.4 5.4c-.2-2.4 1.4-4.1 3.4-4.1 1.6 0 2.9.9 3.2 2.3-1.3-.2-2.5.1-3.4.9-.5-.6-1.3-.6-1.6.3l-.1 1.9c-.6-.1-1.1-.5-1.5-1.3z" fill="var(--sw-hair)" />
        <circle cx="16.9" cy="5.1" r=".42" fill="var(--sw-hair)" />
        <path d="M11 4.4c0-2.4 1.6-4 3.7-4s3.7 1.6 3.7 4z" fill="var(--sw-hat)" />
        <path d="M10.2 4.5h9.6" stroke="var(--sw-hat)" strokeWidth="1.1" strokeLinecap="round" />
        <Arm />
      </g>
    </g>
  </svg>;
}

function Cart() {
  const wheel = (cx: number) => <g className="sw-wheel" style={{ transformOrigin: `${cx}px 31.2px` }}>
    <circle cx={cx} cy="31.2" r="2.1" fill="var(--sw-pants)" />
    <path d={`M${cx - 1.3} 31.2h2.6M${cx} 29.9v2.6`} stroke="var(--sw-paper)" strokeWidth=".55" />
  </g>;
  return <svg viewBox="0 0 18 34" className="-ml-1 h-[34px] w-[18px] overflow-visible" fill="none">
    <ellipse cx="9" cy="33.4" rx="8" ry="1" fill="var(--sw-shadow)" />
    <path d="M0 20.6h2.2l1.4 7.2h11.6" stroke="var(--sw-cart)" strokeWidth="1.1" strokeLinecap="round" strokeLinejoin="round" />
    <rect x="4.4" y="16.6" width="3.6" height="4.6" rx=".4" fill="var(--sw-paper)" transform="rotate(-10 6 19)" />
    <rect x="7.6" y="15.6" width="3.6" height="5.4" rx=".4" fill="var(--sw-paper)" transform="rotate(6 9 18)" />
    <rect x="10.6" y="17" width="3.4" height="4.2" rx=".4" fill="var(--sw-line)" />
    <path d="M3 20.4h13l-1.6 7.4H4.6z" fill="var(--sw-cart)" opacity=".9" />
    <path d="M5 23h9M5.4 25.3h8.2" stroke="var(--sw-paper)" strokeOpacity=".5" strokeWidth=".6" />
    {wheel(6)}{wheel(13.4)}
  </svg>;
}

/** Placed inside the running step's list item; walks the connector to the next circle, feet on the line. */
export function ScreeningWorker() {
  return <span aria-hidden className="screening-worker pointer-events-none absolute left-[calc(50%+20px)] top-[-15px] hidden h-[34px] w-[calc(100%-40px)] @xl:block">
    <span className="sw-trip absolute bottom-0 flex items-end"><Worker /><Cart /></span>
  </span>;
}
