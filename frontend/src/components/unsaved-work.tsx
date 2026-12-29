"use client";

import { createContext, useContext, useEffect, useRef } from "react";

/**
 * Work on a vacancy that leaving would lose or leave unfinished, reported by the panels that hold it so the vacancy
 * page can ask before it goes.
 * - "edit": changes only this page holds (lost on leaving). save writes them and says whether that worked; blocker
 *   says what to fix first when they can't be saved as they are.
 * - "pending": saved, but still waiting for a step such as applying or approving (nothing is lost on leaving).
 */
export type UnsavedWork = { kind: "edit" | "pending"; label: string; blocker?: string; save?: () => Promise<boolean> };
export type UnsavedRegistry = (key: string, work: UnsavedWork | null) => void;

export const UnsavedWorkContext = createContext<UnsavedRegistry | null>(null);

/** Reports this panel's work while it is mounted. A "pending" report outlives the panel (switching tabs doesn't
 * finish it); an "edit" goes with it. Outside a vacancy page it does nothing. */
export function useUnsavedWork(key: string, work: UnsavedWork | null) {
  const report = useContext(UnsavedWorkContext);
  const latest = useRef(work);
  useEffect(() => { latest.current = work; });
  const kind = work?.kind, label = work?.label, blocker = work?.blocker, saves = Boolean(work?.save);
  useEffect(() => {
    report?.(key, kind && label ? { kind, label, blocker, save: saves ? () => latest.current?.save?.() ?? Promise.resolve(false) : undefined } : null);
  }, [report, key, kind, label, blocker, saves]);
  useEffect(() => () => { if (latest.current?.kind !== "pending") report?.(key, null); }, [report, key]);
}
