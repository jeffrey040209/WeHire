"use client";
import { useState } from "react";

export function ExternalVacancySwitch({ checked, onChange, disabled = false }: { checked?: boolean; onChange?: (value: boolean) => void; disabled?: boolean }) {
  const [local, setLocal] = useState(false);
  const value = checked ?? local;
  return <label className="flex cursor-pointer items-center justify-between gap-5 rounded-2xl border border-brand-200 bg-brand-50/50 p-4 dark:bg-white/5">
    <span><span className="block text-sm font-semibold">External vacancy</span><span className="mt-1 block text-xs leading-5 text-slate-500">Staff upload resumes for screening. Hidden from the candidate portal; no mandatory questions. Vacancy type is fixed after creation.</span></span>
    <span className="relative shrink-0"><input type="checkbox" role="switch" name="is_external" checked={value} disabled={disabled} onChange={event => { setLocal(event.target.checked); onChange?.(event.target.checked); }} className="peer sr-only" />
      <span className="block h-7 w-12 rounded-full bg-slate-300 transition-colors peer-checked:bg-brand-600 peer-focus-visible:ring-4 peer-focus-visible:ring-brand-200 peer-disabled:opacity-50" />
      <span className="pointer-events-none absolute left-1 top-1 size-5 rounded-full bg-white shadow-sm transition-transform peer-checked:translate-x-5 motion-reduce:transition-none" />
    </span>
  </label>;
}
