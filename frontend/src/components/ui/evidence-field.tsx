"use client";

import { motion } from "motion/react";
import { cn } from "@/components/ui/styles";

/** Timing of the scan of light that sweeps the field: first pass after `delay`, then every `every` seconds. */
export const SCAN = { delay: 0.35, duration: 2.1, every: 8 };

const ROWS = 26;

/** Deterministic pseudo-random numbers so server and client render the same résumé lines. */
function seeded(seed: number) {
  let value = seed;
  return () => { value = (value * 16807) % 2147483647; return (value - 1) / 2147483646; };
}

type Bar = { width: number; match: boolean };
/** Each row reads like a line of a résumé: a few segments of varying length; some are "evidence" the scan picks out. */
const LINES: Bar[][] = (() => {
  const random = seeded(20261210);
  return Array.from({ length: ROWS }, () => {
    const count = 2 + Math.floor(random() * 4);
    return Array.from({ length: count }, () => ({ width: 6 + random() * 22, match: random() > 0.84 }));
  });
})();

/**
 * A receding plane of résumé lines that drifts slowly. A band of light sweeps it on a loop and the
 * "evidence" lines flare as it passes, then settle to a soft glow. Static when `still` (reduced motion).
 */
export function EvidenceField({ still, className }: { still: boolean; className?: string }) {
  // Rows are drawn twice so the slow upward drift loops without a seam.
  const rows = [...LINES, ...LINES];
  const repeat = { repeat: Infinity, repeatDelay: SCAN.every - SCAN.duration };
  return <div aria-hidden className={cn("pointer-events-none absolute inset-x-0 bottom-0 [perspective:900px] [mask-image:linear-gradient(180deg,transparent,black_38%,black_70%,transparent),radial-gradient(ellipse_75%_100%_at_50%_45%,black_40%,transparent_80%)] [mask-composite:intersect]", className)}>
    <div className="absolute inset-x-[-25%] top-0 h-[220%] origin-top [transform:rotateX(58deg)]">
      <motion.div className="absolute inset-x-0 top-0 space-y-[22px]"
        animate={still ? undefined : { y: ["0%", "-50%"] }}
        transition={{ duration: 90, ease: "linear", repeat: Infinity }}>
        {rows.map((bars, row) => {
          const position = (row % ROWS) / ROWS;
          // The scan travels from the far edge toward the viewer; lines flare as it passes.
          const lit = SCAN.delay + (1 - position) * SCAN.duration * 0.9;
          return <div key={row} className="flex justify-center gap-3">
            {bars.map((bar, index) => <span key={index} className="relative h-[7px] rounded-full bg-[#C4B5FD]/[0.09]" style={{ width: `${bar.width}%` }}>
              {bar.match && <motion.span className="absolute inset-0 rounded-full bg-[#C4B5FD] shadow-[0_0_18px_2px_rgb(196_181_253/0.55)]"
                initial={{ opacity: still ? 0.5 : 0.12 }}
                animate={still ? undefined : { opacity: [0.12, 1, 0.45] }}
                transition={{ delay: lit, duration: SCAN.duration, times: [0, 0.12, 1], ease: "easeOut", ...repeat }} />}
            </span>)}
          </div>;
        })}
      </motion.div>
      {/* The scan: a band of light that sweeps the field, then waits for the next pass. */}
      {!still && <motion.div className="absolute inset-x-0 h-[28%] bg-[linear-gradient(180deg,transparent,rgb(196_181_253/0.22)_45%,rgb(255_255_255/0.32)_50%,rgb(196_181_253/0.22)_55%,transparent)] mix-blend-screen"
        initial={{ top: "50%", opacity: 0 }} animate={{ top: ["50%", "-30%"], opacity: [0, 1, 1, 0] }}
        transition={{ delay: SCAN.delay, duration: SCAN.duration, ease: [0.45, 0, 0.25, 1], times: [0, 0.1, 0.85, 1], ...repeat }} />}
    </div>
  </div>;
}
