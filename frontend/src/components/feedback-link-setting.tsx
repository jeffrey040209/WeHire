"use client";

import { useCallback, useEffect, useId, useState } from "react";
import { Save } from "lucide-react";
import { Alert, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { linkSettingsApi, type LinkSettings } from "@/lib/interview-feedback";

const muted = "text-slate-500 dark:text-slate-500";
const PRESETS = [3, 7, 14, 30];
const plural = (days: number) => days === 1 ? "1 day" : `${days} days`;

/** Administration: how long a personal feedback link works after HR copies or emails it. */
export function FeedbackLinkSetting() {
  const id = useId();
  const [settings, setSettings] = useState<LinkSettings | null>(null);
  const [value, setValue] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [note, setNote] = useState("");
  const accept = useCallback((data: LinkSettings) => { setSettings(data); setValue(String(data.days)); setError(""); }, []);
  const load = useCallback(() => linkSettingsApi.get().then(accept,
    e => setError(e instanceof Error ? e.message : "The feedback link setting could not be loaded.")), [accept]);
  useEffect(() => { void load(); }, [load]);

  if (!settings) return <section className={cn(cardClass, "mt-6 p-5 sm:p-7")}>{error
    ? <Alert action={<button type="button" onClick={() => void load()} className={buttonClass({ variant: "secondary", size: "sm" })}>Try again</button>}>{error}</Alert>
    : <div className={cn("flex items-center gap-2 text-sm", muted)}><Spinner />Loading the feedback link setting…</div>}</section>;

  const days = /^\d+$/.test(value.trim()) ? Number(value.trim()) : NaN;
  const valid = Number.isInteger(days) && days >= settings.min && days <= settings.max;
  const dirty = valid && days !== settings.days;
  async function save() {
    if (!valid) { setError(`Enter a whole number of days from ${settings!.min} to ${settings!.max}.`); return; }
    setBusy(true); setError(""); setNote("");
    try { const saved = await linkSettingsApi.save(days); accept(saved); setNote(`Saved. New feedback links work for ${plural(saved.days)}.`); }
    catch (e) { setError(e instanceof Error ? e.message : "Not saved. Try again."); }
    finally { setBusy(false); }
  }

  return <section className={cn(cardClass, "mt-6 p-5 sm:p-7")} aria-labelledby={`${id}-title`}>
    <div className="flex flex-wrap items-start gap-3">
      <div className="mr-auto min-w-0">
        <h2 id={`${id}-title`} className="text-lg font-semibold tracking-tight">Feedback form links</h2>
        <p className={cn("mt-1 max-w-2xl text-sm leading-6", muted)}>
          How long a personal feedback link works after it is copied or emailed to an interviewer. Links already sent keep the date they were given.
        </p>
      </div>
      <button type="button" disabled={busy || !dirty} onClick={() => void save()} className={buttonClass({ size: "sm" })}>
        {busy ? <Spinner /> : <Save data-button-icon aria-hidden />}Save</button>
    </div>

    <form className="mt-5 flex flex-wrap items-center gap-3" onSubmit={event => { event.preventDefault(); if (dirty) void save(); }}>
      <label htmlFor={`${id}-days`} className="text-sm font-medium text-slate-700">Links work for</label>
      <div className="relative">
        <input id={`${id}-days`} type="number" inputMode="numeric" min={settings.min} max={settings.max} step={1} required
          value={value} disabled={busy} aria-invalid={!valid} aria-describedby={`${id}-hint`}
          onChange={event => { setValue(event.target.value); setNote(""); setError(""); }}
          className={cn(inputClass, "h-10 w-28 pr-12 tabular-nums")} />
        <span aria-hidden className={cn("pointer-events-none absolute inset-y-0 right-3 flex items-center text-sm", muted)}>days</span>
      </div>
      <div role="group" aria-label="Common lengths" className="flex flex-wrap gap-1.5">
        {PRESETS.map(preset => <button key={preset} type="button" disabled={busy} aria-pressed={days === preset}
          onClick={() => { setValue(String(preset)); setNote(""); setError(""); }}
          className={cn("h-8 rounded-full px-3.5 text-sm font-medium ring-1 ring-inset transition disabled:opacity-60",
            days === preset ? "bg-[#ede8fb] text-[#5b3fd0] ring-[#c9bcff] dark:bg-[#a594ff]/15 dark:text-[#c9bcff] dark:ring-[#a594ff]/40"
              : "text-slate-600 ring-slate-200 hover:bg-slate-50 hover:text-slate-900")}>
          {plural(preset)}</button>)}
      </div>
    </form>
    <p id={`${id}-hint`} className={cn("mt-2.5 text-xs leading-5", !valid ? "text-rose-600 dark:text-rose-400" : muted)}>
      {!valid ? `Enter a whole number of days from ${settings.min} to ${settings.max}.`
        : settings.built_in ? `Using the built-in ${plural(settings.default)}.`
        : `Changed${settings.changed_by ? ` by ${settings.changed_by}` : ""}${settings.changed_at ? ` on ${settings.changed_at}` : ""}.`}
    </p>
    {error && <Alert className="mt-4">{error}</Alert>}
    {note && !dirty && <Alert tone="success" className="mt-4">{note}</Alert>}
  </section>;
}
