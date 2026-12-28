"use client";

import { useCallback, useEffect, useRef, useState, type DragEvent } from "react";
import { Download, FileUp, LockKeyhole, RotateCw, Trash2 } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { Dialog } from "@/components/ui/dialog";
import { Alert, Skeleton } from "@/components/ui/feedback";
import { ActionMenu, type MenuAction } from "@/components/ui/menu";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import { API_URL } from "@/lib/api";
import { setSearchParams } from "@/lib/url-state";

type VacancyRow = { id: number; title: string; status: string; count: number };
type Overview = { vacancies: VacancyRow[]; max_bytes: number };
type State = "reading" | "ready" | "failed" | "needs_ocr" | "unavailable";
type Item = {
  id: number; kind: "file"; title: string; added_by: string; added_at: string | null;
  state: State; file_type?: string; size_bytes?: number; sections?: number;
  /** While reading: waiting for the worker, or how many seconds it has been reading. */
  reading?: { stage: "queued" | "running"; elapsed: number };
};
type Listing = { vacancy: { id: number; title: string; status: string }; editable: boolean; items: Item[]; size_bytes: number;
  /** After an upload: the name it was saved under, numbered when the vacancy already had a file of that name. */
  saved_as?: string;
  /** After an upload of a file identical to one already here: that file; nothing was added. */
  duplicate_of?: { id: number; title: string } };
type Sending = { key: string; name: string; size: number; percent: number };

const ACCEPT = ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const POLL_MS = 3000;
const DOTS: Record<string, string> = { approved: "bg-emerald-500", draft: "bg-amber-400", archived: "bg-slate-300 dark:bg-[#4b4a63]" };

function size(bytes?: number) {
  if (!bytes) return "0 KB";
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  const mb = bytes / 1024 / 1024;
  return `${Number.isInteger(mb) ? mb : mb.toFixed(1)} MB`;
}

/** "23 Dec 2026, 6:26 PM" → "23 Dec", which is all a row needs. */
const day = (stamp: string | null) => stamp?.split(",")[0].replace(/ \d{4}$/, "") ?? "";

function key() {
  return typeof crypto.randomUUID === "function" ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(36).slice(2, 12)}`;
}

/** Coloured file tile: what kind of thing a row is, readable before its name. */
function Tile({ item, name }: { item?: Item; name?: string }) {
  const type = (item?.file_type ?? name?.split(".").pop() ?? "").toLowerCase();
  const tone = type === "pdf" ? "from-[#f0705c] to-[#d9473a]" : type === "docx" ? "from-[#5c9df5] to-[#3a6fd9]" : "from-[#8a8aa3] to-[#5f5f78]";
  return <span aria-hidden className={cn("relative grid size-10 shrink-0 place-items-end justify-center rounded-xl bg-linear-to-br pb-1 text-[0.6rem] font-bold tracking-wide text-white shadow-sm", tone)}>
    <span className="absolute right-0 top-0 size-3 rounded-bl-md rounded-tr-xl bg-white/35" />
    {type === "docx" ? "DOC" : type.toUpperCase().slice(0, 4) || "FILE"}
  </span>;
}

/** One bar from 0 to 100: the upload fills the first quarter, reading the rest. */
const UPLOADED = 25;

/** Reading progress for the bar. The worker reads a file in one pass and only reports when it is done, so the
 * bar is paced by how long it has been reading against how long a file this size usually takes (local reading
 * runs about 5–15 s for a short document), slowing as it nears the end and never passing 96% until it is ready. */
function readingPercent(item: Item, extra: number) {
  const t = (item.reading?.elapsed ?? 0) + extra;
  if (item.reading?.stage !== "running") return UPLOADED + Math.min(10, t * 2);
  const expected = 10 + 6 * (item.size_bytes ?? 0) / 1048576;
  return Math.min(96, UPLOADED + 10 + 61 * (1 - Math.exp(-2.3 * t / expected)));
}

/** Live progress: the fill glides to each new value with a light sweeping across it, led by a glowing tip. */
function Progress({ label, percent, done = false }: { label: string; percent: number; done?: boolean }) {
  const reduce = useReducedMotion();
  const value = Math.max(3, Math.min(100, percent));
  const glide = reduce ? { duration: 0 } : { type: "spring" as const, stiffness: 60, damping: 18 };
  return <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value)} className="w-full max-w-[13.5rem]">
    <div className="flex items-baseline justify-between gap-3 text-xs font-medium">
      <span className={cn("transition-colors duration-300", done ? "text-emerald-700 dark:text-[#6ee7b7]" : "text-brand-700 dark:text-[#c4b5fd]")}>{label}</span>
      <span className="tabular-nums text-slate-500">{Math.round(value)}%</span>
    </div>
    <div className="relative mt-1.5 h-1.5 rounded-full bg-brand-100/80 dark:bg-[#2a2645]">
      <motion.div initial={false} animate={{ width: `${value}%` }} transition={glide}
        className={cn("relative h-full overflow-hidden rounded-full transition-[background] duration-500",
          done ? "bg-[linear-gradient(90deg,#6ee7b7,#10b981_60%,#059669)]" : "bg-[linear-gradient(90deg,#c4b5fd,#8b5cf6_55%,#6d28d9)]")}>
        {!done && !reduce && <motion.span aria-hidden animate={{ x: ["-100%", "300%"] }} transition={{ duration: 1.4, repeat: Infinity, ease: "easeInOut", repeatDelay: 0.2 }}
          className="absolute inset-y-0 left-0 w-1/3 bg-[linear-gradient(90deg,transparent,rgb(255_255_255/0.75),transparent)]" />}
      </motion.div>
      <motion.span aria-hidden initial={false} animate={{ left: `${value}%`, scale: reduce || done ? 1 : [1, 1.25, 1] }}
        transition={{ left: glide, scale: { duration: 1.4, repeat: Infinity, ease: "easeInOut" } }}
        className={cn("absolute top-1/2 size-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white transition-shadow duration-500",
          done ? "shadow-[0_0_0_2px_#10b981,0_0_10px_2px_rgb(16_185_129/0.55)]" : "shadow-[0_0_0_2px_#8b5cf6,0_0_10px_2px_rgb(139_92_246/0.6)]")} />
    </div>
  </div>;
}

function Status({ item, editable, busy, onRetry, percent, finishing, fresh }: {
  item: Item; editable: boolean; busy: boolean; onRetry: () => void;
  /** Reading progress, from readingPercent. */ percent: number;
  /** Just finished: the bar fills to 100% before the Ready pill takes its place. */ finishing: boolean;
  /** Finished while on screen, so the Ready pill pops in. */ fresh: boolean;
}) {
  const reduce = useReducedMotion();
  if (finishing && item.state === "ready") return <Progress label="Done" percent={100} done />;
  const pill = "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2.5 py-1 text-xs font-medium ring-1 ring-inset";
  switch (item.state) {
    case "ready":
      return <motion.span initial={fresh && !reduce ? { opacity: 0, y: 4 } : false} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.35, ease: "easeOut" }}
        className="inline-flex items-center gap-2.5 whitespace-nowrap">
        <span aria-hidden className="relative grid size-2.5 shrink-0 place-items-center">
          {fresh && !reduce && <motion.span initial={{ scale: 1, opacity: 0.6 }} animate={{ scale: 2.6, opacity: 0 }}
            transition={{ duration: 1.1, ease: "easeOut", repeat: 1, repeatDelay: 0.25 }}
            className="absolute inset-0 rounded-full bg-emerald-400 dark:bg-[#10b981]" />}
          <span className="size-2.5 rounded-full bg-emerald-500 shadow-[0_0_0_3px_rgb(16_185_129/0.18)] dark:bg-[#34d399]" />
        </span>
        <span className="leading-tight">
          <span className="block text-[0.8rem] font-semibold text-slate-800 dark:text-[#ecebf7]">Ready</span>
          {item.sections ? <span className="block text-[0.7rem] text-slate-500 dark:text-[#8f8ca8]">
            Read into {item.sections} {item.sections === 1 ? "section" : "sections"}
          </span> : null}
        </span>
      </motion.span>;
    case "reading":
      return <Progress label={item.reading?.stage === "running" ? "Reading" : "Waiting to read"} percent={percent} />;
    case "unavailable":
      return <span className={cn(pill, "bg-slate-100 text-slate-600 ring-slate-200/70")}>Removed by its owner</span>;
    default:
      return <span className="inline-flex items-center gap-1">
        <span className={cn(pill, "bg-red-50 text-red-700 ring-red-200/70 dark:bg-[#3a1518] dark:text-[#fca5a5] dark:ring-[#5c2328]")}>
          {item.state === "needs_ocr" ? "No readable text" : "Couldn't read"}
        </span>
        {editable && item.state === "failed" && <button type="button" onClick={onRetry} disabled={busy}
          className="inline-flex items-center gap-1 rounded-full px-2 py-1 text-xs font-medium text-brand-700 hover:bg-brand-50 disabled:opacity-50 dark:text-[#c4b5fd] dark:hover:bg-[#272044]">
          <RotateCw className={cn("size-3.5", busy && "animate-spin motion-reduce:animate-none")} />Retry
        </button>}
      </span>;
  }
}

export function KnowledgeBase({ initialVacancy }: { initialVacancy?: number }) {
  const [overview, setOverview] = useState<Overview | null>(null);
  const [selected, setSelected] = useState<number | null>(initialVacancy ?? null);
  const [listing, setListing] = useState<Listing | null>(null);
  const [sending, setSending] = useState<Sending[]>([]);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  // Uploads saved under a numbered name because the vacancy already had a file called that.
  const [renamed, setRenamed] = useState<{ from: string; to: string }[]>([]);
  // Uploads identical to a file already here: not added or read again; the matching rows are highlighted.
  const [duplicates, setDuplicates] = useState<{ file: string; id: number; title: string }[]>([]);
  const [loadError, setLoadError] = useState("");
  const [dragging, setDragging] = useState(false);
  const [removing, setRemoving] = useState<Item | null>(null);
  const [arrived, setArrived] = useState(0);
  const [now, setNow] = useState(0);
  const [finishing, setFinishing] = useState<number[]>([]);
  const [fresh, setFresh] = useState<number[]>([]);
  const last = useRef<Listing | null>(null);
  const picker = useRef<HTMLInputElement>(null);
  const current = useRef<number | null>(selected);
  useEffect(() => { current.current = selected; }, [selected]);

  useEffect(() => {
    request<Overview>("/staff/knowledge").then(data => {
      setOverview(data);
      setSelected(id => (id && data.vacancies.some(v => v.id === id)) ? id : data.vacancies[0]?.id ?? null);
    }, (e: Error) => setLoadError(e.message));
  }, []);

  /** Show a listing only if it is still for the vacancy on screen, and keep the side counts in step. */
  const show = useCallback((data: Listing) => {
    if (data.vacancy.id !== current.current) return;
    // Files that were reading and are now ready finish their bar before showing Ready.
    const was = new Set(last.current?.vacancy.id === data.vacancy.id ? last.current.items.filter(i => i.state === "reading").map(i => i.id) : []);
    const done = data.items.filter(i => was.has(i.id) && i.state === "ready").map(i => i.id);
    if (done.length) {
      setFinishing(ids => [...ids, ...done]); setFresh(ids => [...ids, ...done]);
      window.setTimeout(() => setFinishing(ids => ids.filter(id => !done.includes(id))), 1100);
    }
    last.current = data;
    setListing(data); setArrived(Date.now()); setNow(Date.now());
    setOverview(o => o && { ...o, vacancies: o.vacancies.map(v => v.id === data.vacancy.id ? { ...v, count: data.items.length } : v) });
  }, []);
  const load = useCallback((id: number) => {
    request<Listing>(`/staff/knowledge/${id}`).then(show, (e: Error) => setError(e.message));
  }, [show]);

  useEffect(() => {
    if (selected === null) return;
    setSearchParams({ vacancy: selected });
    load(selected);
  }, [selected, load]);

  // Live reading status: while the worker reads a file, check back every few seconds.
  const reading = !!listing?.items.some(i => i.state === "reading");
  useEffect(() => {
    if (!reading || selected === null) return;
    const timer = window.setTimeout(() => load(selected), POLL_MS);
    return () => window.clearTimeout(timer);
  }, [reading, listing, selected, load]);
  // Between checks the bars keep moving on their own.
  useEffect(() => {
    if (!reading) return;
    const tick = window.setInterval(() => setNow(Date.now()), 250);
    return () => window.clearInterval(tick);
  }, [reading]);
  const extra = Math.max(0, (now - arrived) / 1000);

  async function act(name: string, call: () => Promise<Listing>) {
    setBusy(name); setError("");
    try { show(await call()); return true; } catch (e) { setError((e as Error).message); return false; } finally { setBusy(null); }
  }

  async function send(file: File, vacancy: number) {
    const id = key();
    setSending(list => [{ key: id, name: file.name, size: file.size, percent: 0 }, ...list]);
    const progress = (percent: number) => setSending(list => list.map(s => s.key === id ? { ...s, percent } : s));
    try {
      const csrf = await fetch(`${API_URL}/auth/csrf`, { credentials: "include", cache: "no-store" });
      if (!csrf.ok) throw new Error("Please sign in again before uploading.");
      const token = (await csrf.json()).csrf_token;
      const body = new FormData(); body.append("file", file);
      const data = await new Promise<Listing>((resolve, reject) => {
        const call = new XMLHttpRequest();
        call.open("POST", `${API_URL}/staff/knowledge/${vacancy}/files`); call.withCredentials = true;
        call.setRequestHeader("X-CSRF-Token", token); call.setRequestHeader("Idempotency-Key", id);
        call.upload.onprogress = e => { if (e.lengthComputable) progress(Math.round(100 * e.loaded / e.total)); };
        call.onload = () => {
          if (call.status >= 200 && call.status < 300) return resolve(JSON.parse(call.responseText));
          let detail = `${file.name} could not be uploaded.`;
          try { const p = JSON.parse(call.responseText); if (typeof p.detail === "string") detail = `${file.name}: ${p.detail}`; } catch {}
          reject(new Error(detail));
        };
        call.onerror = () => reject(new Error(`${file.name}: the connection dropped. Upload it again.`));
        call.send(body);
      });
      show(data);
      const savedAs = data.saved_as;
      if (savedAs && savedAs !== file.name) setRenamed(list => [...list, { from: file.name, to: savedAs }]);
      const match = data.duplicate_of;
      if (match) setDuplicates(list => [...list, { file: file.name, ...match }]);
    } catch (e) { setError((e as Error).message); } finally { setSending(list => list.filter(s => s.key !== id)); }
  }

  function upload(files: FileList | File[] | null) {
    if (!files || selected === null || !listing?.editable) return;
    const max = overview?.max_bytes ?? 0;
    const problem = (f: File) => !/\.(pdf|docx)$/i.test(f.name) ? `${f.name} isn't a PDF or Word (.docx) file.`
      : max && f.size > max ? `${f.name} is larger than ${size(max)}.` : "";
    const list = Array.from(files);
    setError(list.map(problem).find(Boolean) ?? ""); setRenamed([]); setDuplicates([]);
    const vacancy = selected;
    void (async () => { for (const file of list.filter(f => !problem(f))) await send(file, vacancy); })();
  }

  async function download(item: Item) {
    if (selected === null) return;
    setError("");
    try {
      const response = await fetch(`${API_URL}/staff/knowledge/${selected}/items/${item.id}/download`, { credentials: "include", cache: "no-store" });
      if (!response.ok) throw new Error("The file could not be downloaded. Try again.");
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a"); link.href = url; link.download = item.title; link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setError((e as Error).message); }
  }

  function actions(item: Item): MenuAction[] {
    const list: MenuAction[] = [];
    if (item.state !== "unavailable") list.push({ label: "Download", icon: <Download />, onSelect: () => void download(item) });
    if (editable) list.push({ label: "Remove from vacancy", icon: <Trash2 />, tone: "danger", separatorBefore: list.length > 0, onSelect: () => setRemoving(item) });
    return list;
  }

  function pick(id: number) {
    if (id === selected) return;
    setListing(null); setError(""); setRenamed([]); setDuplicates([]); setSelected(id);
  }

  const base = selected === null ? "" : `/staff/knowledge/${selected}`;
  const editable = !!listing?.editable;
  const vacancies = overview?.vacancies ?? [];

  function onDrop(event: DragEvent) {
    event.preventDefault(); setDragging(false);
    upload(event.dataTransfer.files);
  }

  if (loadError) return <Alert className="mt-8" title="Knowledge Base unavailable">{loadError}</Alert>;
  if (!overview) return <div className="mt-8 grid gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]"><Skeleton className="h-72 rounded-3xl" /><Skeleton className="h-96 rounded-3xl" /></div>;
  if (!vacancies.length) return <section className={cn(cardClass, "mt-8 px-6 py-14 text-center")}>
    <h2 className="text-lg font-semibold tracking-tight">No vacancies yet</h2>
    <p className="mx-auto mt-1.5 max-w-md text-sm leading-6 text-slate-500">Each vacancy you work on gets its own Knowledge Base. Create or join a vacancy to start adding project documents.</p>
  </section>;

  return <div className="mt-8 grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[18rem_minmax(0,1fr)]">
    <nav aria-label="Vacancies" className={cn(cardClass, "min-w-0 p-3 lg:sticky lg:top-6")}>
      <h2 className="px-3 pb-2 pt-1 text-sm font-medium text-slate-500">Vacancies</h2>
      <ul className="flex gap-1.5 overflow-x-auto pb-1 [scrollbar-width:thin] lg:block lg:space-y-0.5 lg:overflow-visible lg:pb-0">
        {vacancies.map(v => {
          const active = v.id === selected;
          return <li key={v.id} className="shrink-0">
            <button type="button" aria-current={active ? "page" : undefined} onClick={() => pick(v.id)}
              className={cn("flex w-full items-center gap-2.5 rounded-full px-3.5 py-2 text-left text-sm transition",
                active ? "bg-slate-900 font-medium text-white dark:bg-[#3b3166] dark:text-white" : "text-slate-700 hover:bg-slate-100 dark:hover:bg-[#2a2840]")}>
              <span aria-hidden className={cn("size-2 shrink-0 rounded-full", active && v.status === "approved" ? "bg-brand-300" : DOTS[v.status] ?? DOTS.draft)} />
              <span className="min-w-0 flex-1 truncate">{v.title}</span>
              <span className={cn("tabular-nums text-xs", active ? "text-white/70" : "text-slate-400")}>{v.count}</span>
              {v.status === "archived" && <span className="sr-only">(archived)</span>}
            </button>
          </li>;
        })}
      </ul>
      <p className="hidden px-3 pb-1 pt-4 text-xs leading-5 text-slate-400 lg:flex lg:gap-1.5"><LockKeyhole className="mt-0.5 size-3.5 shrink-0" />Only staff on a vacancy can see its documents.</p>
    </nav>

    <section aria-labelledby="kb-title" className={cn(cardClass, "min-w-0 p-5 sm:p-6")}
      onDragOver={e => { if (editable) { e.preventDefault(); setDragging(true); } }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDragging(false); }} onDrop={onDrop}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="kb-title" className="truncate text-lg font-semibold tracking-tight">{listing?.vacancy.title ?? vacancies.find(v => v.id === selected)?.title}</h2>
          <p className="mt-0.5 text-sm text-slate-500">{listing ? `${listing.items.length} ${listing.items.length === 1 ? "item" : "items"} · ${size(listing.size_bytes)}` : "Loading…"}</p>
        </div>
        {editable && <div>
          <button type="button" onClick={() => picker.current?.click()} className={buttonClass({ size: "sm" })}>Upload</button>
          <input ref={picker} type="file" accept={ACCEPT} multiple hidden onChange={e => { upload(e.target.files); e.target.value = ""; }} />
        </div>}
      </div>

      {listing && !editable && <Alert tone="info" className="mt-4">This vacancy is archived. Its documents stay readable, but nothing can be added or removed.</Alert>}
      {error && <Alert className="mt-4">{error}</Alert>}
      {(renamed.length > 0 || duplicates.length > 0) && <Alert tone="info" className="mt-4" action={<button type="button" onClick={() => { setRenamed([]); setDuplicates([]); }} className="shrink-0 underline">Dismiss</button>}>
        {renamed.map(r => <span key={r.to} className="block">A file named <span className="font-medium">{r.from}</span> is already here, so this one was saved as <span className="font-medium">{r.to}</span>.</span>)}
        {duplicates.map((d, i) => <span key={`${d.file}-${i}`} className="block"><span className="font-medium">{d.file}</span> {d.file.toLowerCase() === d.title.toLowerCase() ? "is already" : <>is the same file as <span className="font-medium">{d.title}</span>, already</>} in this Knowledge Base, so it wasn&apos;t added or read again.</span>)}
        {duplicates.length > 0 && <span className="block text-xs opacity-80">{duplicates.length === 1 ? "Its row is" : "Their rows are"} highlighted below.</span>}
      </Alert>}

      {editable && <button type="button" onClick={() => picker.current?.click()}
        className={cn("mt-5 flex w-full flex-wrap items-center justify-center gap-x-1.5 gap-y-1 rounded-2xl border-2 border-dashed px-4 py-6 text-sm text-slate-500 transition",
          dragging ? "border-brand-500 bg-brand-50 text-brand-800 dark:border-[#a78bfa] dark:bg-[#272044] dark:text-[#ddd6fe]" : "border-brand-200 bg-brand-50/40 hover:border-brand-300 hover:bg-brand-50/70 dark:border-[#3b3166] dark:bg-[#1f1c33]/50 dark:hover:bg-[#241f3d]")}>
        <FileUp className="size-4 text-brand-600 dark:text-[#c4b5fd]" />
        <span className="font-semibold text-brand-700 dark:text-[#c4b5fd]">{dragging ? "Drop to add to this vacancy" : "Drop files here"}</span>
        {!dragging && <span>or click Upload · PDF or Word, up to {size(overview.max_bytes)} each</span>}
      </button>}

      {!listing ? <div className="mt-5 space-y-3">{[0, 1, 2].map(i => <Skeleton key={i} className="h-14 rounded-2xl" />)}</div>
        : listing.items.length === 0 && sending.length === 0
          ? <div className="mt-5 rounded-2xl px-4 py-10 text-center">
              <p className="font-medium text-slate-800">Nothing here yet</p>
              <p className="mx-auto mt-1 max-w-md text-sm leading-6 text-slate-500">{editable
                ? "Add the project overview, tech stack notes or roadmap before setting up the vacancy. AI reads them when it drafts the description and the scorecard, and everyone hiring for this role can open them."
                : "No documents were added before this vacancy was archived."}</p>
            </div>
          : <div className="mt-5 overflow-x-auto [scrollbar-width:thin]">
              <table className="w-full min-w-[28rem] md:min-w-[36rem] text-left text-sm">
                <thead>
                  <tr className="border-b border-slate-200/80 text-xs font-medium text-slate-500 dark:border-[#2e2c44]">
                    <th scope="col" className="px-3 pb-2.5 font-medium">Document</th>
                    <th scope="col" className="w-36 px-3 pb-2.5 font-medium max-md:hidden">Added by</th>
                    <th scope="col" className="w-60 px-3 pb-2.5 font-medium">Status</th>
                    <th scope="col" className="w-12 pb-2.5"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200/70 dark:divide-[#2e2c44]">
                  {sending.map(s => <tr key={s.key}>
                    <td className="px-3 py-3"><div className="flex items-center gap-3"><Tile name={s.name} /><div className="min-w-0"><p className="truncate font-medium text-slate-900">{s.name}</p><p className="text-xs text-slate-500">{size(s.size)}</p></div></div></td>
                                        <td className="px-3 py-3 text-slate-400 max-md:hidden">You</td>
                    <td className="px-3 py-3 pr-12" colSpan={2}>
                      <Progress label="Uploading" percent={s.percent * UPLOADED / 100} />
                    </td>
                  </tr>)}
                  {listing.items.map(item => <tr key={item.id} className={cn(duplicates.some(d => d.id === item.id) && "bg-brand-50/70 outline outline-2 -outline-offset-2 outline-brand-300 dark:bg-[#211c3a] dark:outline-[#5b4a9e]")}>
                    <td className="px-3 py-3">
                      <div className="flex items-center gap-3">
                        <Tile item={item} />
                        <div className="min-w-0">
                          <p className="truncate font-medium text-slate-900">{item.title}</p>
                          <p className="truncate text-xs text-slate-500">{size(item.size_bytes)} · {day(item.added_at)}<span className="md:hidden"> · {item.added_by}</span></p>
                        </div>
                      </div>
                    </td>
                    <td className="truncate px-3 py-3 text-slate-700 max-md:hidden">{item.added_by}</td>
                    <td className="px-3 py-3"><Status item={item} editable={editable} busy={busy === `retry-${item.id}`} percent={readingPercent(item, extra)}
                      finishing={finishing.includes(item.id)} fresh={fresh.includes(item.id)}
                      onRetry={() => void act(`retry-${item.id}`, () => request<Listing>(`${base}/items/${item.id}/retry`, "POST", undefined, { "Idempotency-Key": key() }))} /></td>
                    <td className="py-3 pr-1 text-right">{actions(item).length > 0 && <ActionMenu label={`Actions for ${item.title}`} actions={actions(item)} />}</td>
                  </tr>)}
                </tbody>
              </table>
            </div>}
      {reading && <p role="status" className="mt-3 px-3 text-xs text-slate-400">Reading happens in the background, so you can leave this page; this list updates by itself.</p>}
    </section>

    <Dialog open={removing !== null} onClose={() => setRemoving(null)} dismissible={busy === null} size="sm" icon={<Trash2 />}
      title="Remove from this vacancy?" description={removing && <><span className="font-medium text-slate-800">{removing.title}</span> will no longer show for anyone on this vacancy. The uploaded file itself isn&apos;t deleted.</>}>
      <div className="flex justify-end gap-2">
        <button type="button" onClick={() => setRemoving(null)} disabled={busy !== null} className={buttonClass({ variant: "ghost" })}>Cancel</button>
        <button type="button" disabled={busy !== null} className={buttonClass({ variant: "danger" })}
          onClick={() => { const item = removing; if (!item) return; void act(`remove-${item.id}`, () => request<Listing>(`${base}/items/${item.id}`, "DELETE")).then(() => setRemoving(null)); }}>
          {busy?.startsWith("remove-") ? "Removing…" : "Remove"}
        </button>
      </div>
    </Dialog>
  </div>;
}
