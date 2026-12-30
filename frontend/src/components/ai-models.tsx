"use client";

import { useEffect, useState } from "react";
import { ArrowRight, Check, Cpu, RotateCw, Search, Server, SlidersHorizontal } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Alert, Badge, Skeleton, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { formatDateTime } from "@/lib/datetime";
import { modelsApi, type ModelOptions, type ModelsView } from "@/lib/ai-models";
import { modelBrand, modelPrecision, modelSize } from "@/lib/model-brands";

/** Pick value for "follow the server setting". */
const SERVER = "";
const COLUMNS = "grid grid-cols-[2rem_minmax(0,1fr)_6rem] items-center gap-3 sm:grid-cols-[2rem_minmax(0,1fr)_4.5rem_5.5rem_6rem_6.5rem_5.5rem_2.25rem]";
const muted = "text-slate-500";

/**
 * Tools → Models: the model every AI feature uses, from the models the AI endpoint lists, and each model's
 * temperature and longest reply. Everyone sees it; admins change it. Changes apply to new AI work; work already
 * queued or running keeps what it started with.
 */
export function AiModels() {
  const [view, setView] = useState<ModelsView | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState<"refresh" | "save" | null>(null);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState("");
  const [tuning, setTuning] = useState<string | null>(null);

  useEffect(() => { modelsApi.view().then(setView, (e: Error) => setError(e.message)); }, []);

  async function refresh() {
    setBusy("refresh"); setError("");
    try { setView(await modelsApi.view(true)); }
    catch (e) { setError(e instanceof Error ? e.message : "The list couldn't be refreshed. Try again."); }
    finally { setBusy(null); }
  }

  if (!view) return <div className="mt-8 space-y-4">
    {error ? <Alert>{error}</Alert> : <><Skeleton className="h-32 rounded-3xl" /><Skeleton className="h-80 rounded-3xl" /></>}
  </div>;

  const current = view.chosen ?? SERVER;
  const pick = picked ?? current;
  const changed = pick !== current;
  const models = view.models ?? [];
  const shown = query.trim() ? models.filter(m => m.toLowerCase().includes(query.trim().toLowerCase())) : models;
  // What LLM_MODEL asks for, and the model it actually means (auto, or a model the endpoint doesn't serve, becomes the
  // one it lists): "glm-5.4 → Cyber-Frost-35B-FP8".
  const serverLabel = view.default_model && view.default_model !== view.default ? `${view.default} → ${view.default_model}` : view.default;
  const label = (value: string) => value === SERVER ? "Server setting" : value;
  const settingsOf = (model: string | null) => ({ ...view.defaults, ...(model ? view.options[model] : {}) });

  async function save() {
    const model = pick === SERVER ? null : pick;
    setBusy("save"); setError(""); setSaved("");
    try {
      const next = await modelsApi.choose(model);
      setView(next); setPicked(null);
      setSaved(`New AI work now uses ${next.in_use ?? "the server setting"}.`);
    } catch (e) { setError(e instanceof Error ? e.message : "The model couldn't be changed. Try again."); }
    finally { setBusy(null); }
  }

  return <div className="mt-8 space-y-5">
    <section aria-labelledby="in-use" className={cn(cardClass, "flex items-start gap-4 p-5 sm:p-6")}>
      <span aria-hidden className="grid size-12 shrink-0 place-items-center rounded-2xl bg-[#ece6fb] text-[#4c2fb8] dark:bg-[#a594ff]/20 dark:text-[#e4dcff]"><Cpu className="size-6" /></span>
      <div className="min-w-0 flex-1">
        <p id="in-use" className="text-[13px] font-medium text-slate-500">In use</p>
        <p className="mt-0.5 break-all text-xl font-semibold tracking-tight text-slate-900">{view.in_use ?? "Unknown"}</p>
        <p className="mt-1 text-[13px] text-slate-500">
          {view.chosen
            ? <>Picked{view.changed_by ? ` by ${view.changed_by}` : ""}{view.changed_at ? ` on ${formatDateTime(view.changed_at)}` : ""}.</>
            : <>Following the server setting ({serverLabel}).</>}
        </p>
      </div>
    </section>

    {!view.configured && <Alert tone="warning" title="AI isn't set up on the server">Add the LLM settings to the server&apos;s .env, then restart the backend and worker.</Alert>}
    {view.configured && view.models === null && <Alert tone="warning" title="The model list couldn't be read">The AI endpoint didn&apos;t return its models. Check that it is running, then refresh the list.</Alert>}
    {view.chosen_missing && <Alert tone="danger" title={`${view.chosen} is no longer offered`}>The AI endpoint stopped listing this model, so new AI work will fail. {view.can_change ? "Pick another model below." : "Ask an admin to pick another model."}</Alert>}
    {error && <Alert>{error}</Alert>}
    {saved && !changed && <Alert tone="success">{saved}</Alert>}

    <section aria-labelledby="available" className={cn(cardClass, "overflow-hidden")}>
      <div className="flex flex-wrap items-center justify-between gap-3 px-5 pb-4 pt-5 sm:px-6">
        <div>
          <h2 id="available" className="text-[17px] font-semibold tracking-tight text-slate-900">Available models</h2>
          <p className={cn("mt-0.5 text-[13px]", muted)}>{view.models ? `${models.length} offered by the AI endpoint.` : "Not available right now."}</p>
        </div>
        <div className="flex items-center gap-2">
          {models.length > 8 && <label className="relative block">
            <span className="sr-only">Search models</span>
            <Search aria-hidden className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" />
            <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search models" className={cn(inputClass, "h-9 w-48 pl-9 text-sm")} />
          </label>}
          <button type="button" onClick={() => void refresh()} disabled={busy !== null} className={buttonClass({ variant: "secondary", size: "sm" })}>
            {busy === "refresh" ? <Spinner /> : <RotateCw data-button-icon aria-hidden />}Refresh list</button>
        </div>
      </div>

      <div aria-hidden className={cn(COLUMNS, "border-y border-[#efeaf7] bg-[#faf8fe] px-5 py-2.5 text-xs font-medium sm:px-6 dark:border-white/[0.07] dark:bg-white/[0.02]", muted)}>
        <span /><span>Model</span><span className="hidden sm:block">Size</span><span className="hidden sm:block">Precision</span>
        <span className="hidden sm:block">Temperature</span><span className="hidden sm:block">Longest reply</span><span>Status</span><span className="hidden sm:block" />
      </div>

      <div role="radiogroup" aria-labelledby="available">
        <Row on={pick === SERVER} disabled={!view.can_change} onPick={() => setPicked(SERVER)} inUse={!view.chosen}
          model={view.default_model} settings={settingsOf(view.default_model)} defaults={view.defaults}
          title="Server setting" detail={`LLM_MODEL in .env (${serverLabel})`} server />
        {shown.map(model => <Row key={model} on={pick === model} disabled={!view.can_change} onPick={() => setPicked(model)}
          inUse={view.chosen === model} model={model} settings={settingsOf(model)} defaults={view.defaults} title={model}
          onTune={view.can_change ? () => setTuning(model) : undefined} />)}
        {view.models && !shown.length && <p className={cn("px-6 py-5 text-sm", muted)}>No models match &ldquo;{query.trim()}&rdquo;.</p>}
      </div>

      {changed
        ? <div className="flex flex-col gap-3 bg-[#ece6fb] px-5 py-3.5 sm:flex-row sm:items-center sm:px-6 dark:bg-[#a594ff]/15">
          <p className="flex min-w-0 flex-1 flex-wrap items-center gap-2 text-sm text-slate-900">
            <span className="truncate">{label(current)}</span><ArrowRight aria-hidden className="size-4 shrink-0 text-[#6d4ee0] dark:text-[#c9bcff]" />
            <b className="truncate font-semibold">{label(pick)}</b>
            <span className={cn("basis-full text-xs", muted)}>New AI work for everyone switches. Work already queued or running keeps its model.</span>
          </p>
          <div className="flex gap-2">
            <button type="button" disabled={busy !== null} onClick={() => setPicked(null)} className={buttonClass({ variant: "ghost", size: "sm" })}>Cancel</button>
            <button type="button" disabled={busy !== null} onClick={() => void save()} className={buttonClass({ size: "sm" })}>{busy === "save" && <Spinner />}Switch model</button>
          </div>
        </div>
        : <p className={cn("px-5 py-3.5 text-[13px] sm:px-6", muted)}>
          {view.can_change ? "Pick a model to switch. The settings button on each row sets its temperature and longest reply." : "Only admins can change models and their settings."}</p>}
    </section>

    {tuning && <SettingsDialog key={tuning} model={tuning} saved={view.options[tuning]} defaults={view.defaults}
      onClose={() => setTuning(null)} onSaved={next => { setView(next); setTuning(null); }} />}
  </div>;
}

function Logo({ model, server }: { model: string | null; server?: boolean }) {
  // The server setting shows the logo of the model it resolves to; the server icon only when that model is unknown.
  const brand = model ? modelBrand(model) : null;
  // A white tile in both modes, so brand logos keep their own colours; anything drawn on it uses fixed dark colours.
  const tile = "grid size-8 shrink-0 place-items-center rounded-xl bg-white ring-1 ring-[#ebe6f4] dark:bg-white dark:ring-white/20";
  if (server && !brand) return <span aria-hidden className={cn(tile, "text-[#6d4ee0]")}><Server className="size-4" /></span>;
  if (!brand) return <span aria-hidden className={cn(tile, "text-[#6b6575]")}><Cpu className="size-4" /></span>;
  return <span aria-hidden className={tile}>
    {brand.mono
      ? <span className="size-[18px] bg-[#171717]" style={{ maskImage: `url(${brand.logo})`, WebkitMaskImage: `url(${brand.logo})`, maskSize: "contain", WebkitMaskSize: "contain", maskRepeat: "no-repeat", WebkitMaskRepeat: "no-repeat", maskPosition: "center" }} />
      // eslint-disable-next-line @next/next/no-img-element -- a tiny static SVG logo
      : <img src={brand.logo} alt="" className="size-[18px]" />}
  </span>;
}

function Row({ on, disabled, onPick, inUse, model, settings, defaults, title, detail, server, onTune }: {
  on: boolean; disabled: boolean; onPick: () => void; inUse: boolean; model: string | null; settings: ModelOptions; defaults: ModelOptions;
  title: string; detail?: string; server?: boolean; onTune?: () => void;
}) {
  const brand = model ? modelBrand(model) : null;
  const size = model ? modelSize(model) : null;
  const precision = model ? modelPrecision(model) : null;
  const own = (key: keyof ModelOptions) => settings[key] !== defaults[key];
  return <div className={cn(COLUMNS, "relative border-b border-[#f3eff9] px-5 py-3 transition sm:px-6 dark:border-white/[0.05]",
    on ? "bg-[#f6f3fd] dark:bg-[#a594ff]/10" : "hover:bg-[#fbfaff] dark:hover:bg-white/[0.02]")}>
    <span aria-hidden className="absolute inset-y-2.5 left-0 w-[3px] rounded-r-full" style={{ background: brand?.accent ?? (server ? "#6d4ee0" : "#a8a3b3") }} />
    <button type="button" role="radio" aria-checked={on} aria-label={title} disabled={disabled} onClick={onPick}
      className={cn("grid size-5 place-items-center rounded-full border-2 outline-none transition focus-visible:ring-2 focus-visible:ring-[#b9a6f5] disabled:cursor-default",
        on ? "border-[#6d4ee0] bg-[#6d4ee0] text-white dark:border-[#a594ff] dark:bg-[#a594ff] dark:text-[#1c1b21]" : "border-[#cfc6e3] dark:border-white/25")}>
      {on && <Check aria-hidden className="size-3" strokeWidth={3} />}</button>
    <button type="button" tabIndex={-1} disabled={disabled} onClick={onPick} className="flex min-w-0 items-center gap-3 text-left disabled:cursor-default">
      <Logo model={model} server={server} />
      <span className="min-w-0">
        <span className="block truncate text-sm font-semibold text-slate-900">{title}</span>
        <span className={cn("block truncate text-xs", muted)}>{detail ?? brand?.name ?? "Self-hosted model"}</span>
      </span>
    </button>
    <span className={cn("hidden text-sm sm:block", muted)}>{size ?? "—"}</span>
    <span className={cn("hidden text-sm sm:block", muted)}>{precision ?? "—"}</span>
    <Setting value={settings.temperature.toFixed(2).replace(/0$/, "")} own={own("temperature")} />
    <Setting value={settings.max_tokens.toLocaleString()} own={own("max_tokens")} />
    <span>{inUse && <Badge tone="success">In use</Badge>}</span>
    <span className="hidden sm:block">
      {onTune && <button type="button" onClick={onTune} aria-label={`Settings for ${title}`} title="Temperature and longest reply"
        className="grid size-8 place-items-center rounded-full text-slate-500 outline-none transition hover:bg-[#ece6fb] hover:text-[#4c2fb8] focus-visible:ring-2 focus-visible:ring-[#b9a6f5] dark:hover:bg-white/10 dark:hover:text-white">
        <SlidersHorizontal aria-hidden className="size-4" /></button>}
    </span>
  </div>;
}

function Setting({ value, own }: { value: string; own: boolean }) {
  return <span className="hidden min-w-0 sm:block">
    <span className={cn("block text-sm", own ? "font-semibold text-slate-900" : muted)}>{value}</span>
    <span className={cn("block text-[11px]", own ? "text-[#6d4ee0] dark:text-[#c9bcff]" : "text-slate-400")}>{own ? "Custom" : "Default"}</span>
  </span>;
}

function SettingsDialog({ model, saved, defaults, onClose, onSaved }: {
  model: string; saved?: Partial<ModelOptions>; defaults: ModelOptions; onClose: () => void; onSaved: (view: ModelsView) => void;
}) {
  const [temperature, setTemperature] = useState(saved?.temperature ?? defaults.temperature);
  const [tokens, setTokens] = useState(String(saved?.max_tokens ?? defaults.max_tokens));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const count = Number(tokens);
  const badTokens = !Number.isInteger(count) || count < 1 || count > 32768;

  async function send(body: { temperature: number | null; max_tokens: number | null }) {
    setBusy(true); setError("");
    try { onSaved(await modelsApi.tune(model, body)); }
    catch (e) { setError(e instanceof Error ? e.message : "The settings couldn't be saved. Try again."); setBusy(false); }
  }

  return <Dialog open onClose={onClose} dismissible={!busy} title={`${model} settings`} icon={<SlidersHorizontal />}
    description="Used for new AI work whenever this model is in use.">
    <div className="space-y-5">
      <label className="block">
        <span className="flex items-baseline justify-between text-sm font-medium text-slate-900">Temperature
          <span className="text-base font-semibold tabular-nums">{temperature.toFixed(2)}</span></span>
        <input type="range" min={0} max={1.95} step={0.05} value={temperature} onChange={e => setTemperature(Number(e.target.value))}
          className="mt-3 w-full accent-[#6d4ee0] dark:accent-[#a594ff]" />
        <span className={cn("mt-1 flex justify-between text-[11px]", muted)}><span>Steady</span><span>Varied</span></span>
        <span className={cn("mt-2 block text-xs leading-5", muted)}>Lower gives steadier, repeatable answers, which suits scoring and screening. Server default: {defaults.temperature}.</span>
      </label>
      <label className="block">
        <span className="text-sm font-medium text-slate-900">Longest reply (tokens)</span>
        <input type="number" inputMode="numeric" min={1} max={32768} step={500} value={tokens} onChange={e => setTokens(e.target.value)}
          aria-invalid={badTokens} className={cn(inputClass, "mt-2 h-10 text-sm tabular-nums")} />
        <span className={cn("mt-2 block text-xs leading-5", badTokens ? "text-red-700 dark:text-red-300" : muted)}>
          {badTokens ? "Enter a whole number from 1 to 32,768." : `The most one reply can be (a token is about ¾ of a word). Some features ask for less. Server default: ${defaults.max_tokens.toLocaleString()}.`}</span>
      </label>
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-col-reverse gap-2 pt-1 sm:flex-row sm:items-center">
        {saved && <button type="button" disabled={busy} onClick={() => void send({ temperature: null, max_tokens: null })}
          className={cn(buttonClass({ variant: "ghost", size: "sm" }), "sm:mr-auto")}>Use server defaults</button>}
        <div className="flex flex-col-reverse gap-2 sm:ml-auto sm:flex-row">
          <button type="button" disabled={busy} onClick={onClose} className={buttonClass({ variant: "ghost" })}>Cancel</button>
          <button type="button" disabled={busy || badTokens} className={buttonClass()}
            onClick={() => void send({ temperature: temperature === defaults.temperature ? null : temperature, max_tokens: count === defaults.max_tokens ? null : count })}>
            {busy && <Spinner />}Save settings</button>
        </div>
      </div>
    </div>
  </Dialog>;
}
