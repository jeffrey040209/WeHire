"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { BookOpen, Check, FileText, FileUp, Info, Loader2, LockKeyhole, RefreshCw, RotateCw, Search, X } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { UploadPill } from "@/components/ui/upload-pill";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";
import { API_URL } from "@/lib/api";
import { formatDateTime } from "@/lib/datetime";

type State = "ready" | "processing" | "failed" | "needs_ocr" | "awaiting_configuration" | "reindex_required" | "outdated" | "unavailable" | "private";
type Selection = { id: number; owned: boolean; state: State; message: string; selected_at: string; document_id?: number; version?: number | null;
  filename?: string | null; file_type?: string | null; size_bytes?: number | null; failure_code?: string | null; latest_version?: number | null };
type Context = { configuration_id: number; editable: boolean; max_selections: number; items: Selection[];
  drafting: { available: boolean; inputs_ready: boolean; mode: "documents" | "brief_only"; blocking_selection_ids: number[]; dependency: string | null } };
type LibraryItem = { id: number; versions: { id: number; version: number; original_filename: string; file_type: string; size_bytes: number; status: string; created_at: string }[] };

const stateLabel: Record<State, string> = { ready: "Ready", processing: "Indexing", failed: "Failed", needs_ocr: "Needs OCR", awaiting_configuration: "Awaiting setup",
  reindex_required: "Reindex needed", outdated: "Newer version", unavailable: "Unavailable", private: "Private" };
const stateTone: Record<State, "success" | "brand" | "danger" | "warning" | "neutral"> = { ready: "success", processing: "brand", failed: "danger", needs_ocr: "warning",
  awaiting_configuration: "warning", reindex_required: "warning", outdated: "warning", unavailable: "neutral", private: "neutral" };
const libraryLabel: Record<string, string> = { ready: "Ready", processing: "Indexing", uploaded: "Indexing", failed: "Failed", needs_ocr: "Needs OCR", awaiting_configuration: "Awaiting setup", superseded: "Superseded" };
const size = (bytes?: number | null) => !bytes ? "" : bytes < 1048576 ? `${(bytes / 1024).toFixed(1)} KB` : `${(bytes / 1048576).toFixed(1)} MB`;

/** Optional private project documents for a vacancy draft. Reuses the private document library API for upload and indexing. */
export function ProjectContext({ vacancyId, versionId, onReady }: { vacancyId: number; versionId: number; onReady?: (ready: boolean) => void }) {
  const base = `/staff/vacancies/${vacancyId}/versions/${versionId}/context-documents`;
  const [data, setData] = useState<Context | null>(null), [error, setError] = useState(""), [busy, setBusy] = useState<string | null>(null);
  const [query, setQuery] = useState(""), [libraryTotal, setLibraryTotal] = useState(0), [loadingMore, setLoadingMore] = useState(false);
  const [picker, setPicker] = useState(false), [library, setLibrary] = useState<LibraryItem[] | null>(null), [chosen, setChosen] = useState<number[]>([]);
  const [progress, setProgress] = useState<{ name: string; size: number; percent: number } | null>(null), [uploaded, setUploaded] = useState(false);
  const xhr = useRef<XMLHttpRequest | null>(null), keys = useRef<Record<string, string>>({}), mounted = useRef(true);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; xhr.current?.abort(); }; }, []);

  const load = useCallback(async () => {
    try { const result = await request<Context>(base); if (mounted.current) { setData(result); onReady?.(result.drafting.inputs_ready); } }
    catch (e) { if (mounted.current) setError((e as Error).message); }
  }, [base, onReady]);
  useEffect(() => { const timer = setTimeout(() => void load(), 0); return () => clearTimeout(timer); }, [load]);
  // Poll only while something is indexing; selections persist server-side across refreshes.
  const indexing = !!data?.items.some(item => item.state === "processing");
  useEffect(() => { if (!indexing) return; const timer = setInterval(() => void load(), 4000); return () => clearInterval(timer); }, [indexing, load]);

  async function run(label: string, operation: () => Promise<Context | void>) {
    if (busy) return; setBusy(label); setError("");
    try { const result = await operation(); if (result && mounted.current) { setData(result); onReady?.(result.drafting.inputs_ready); } }
    catch (e) { if (mounted.current) { setError((e as Error).message); void load(); } }
    finally { if (mounted.current) setBusy(null); }
  }
  const key = (scope: string) => keys.current[scope] ??= crypto.randomUUID();

  const PAGE = 100;
  async function openPicker() {
    setPicker(true); setChosen([]); setLibrary(null); setQuery(""); setError("");
    try { const page = await request<{ items: LibraryItem[]; total: number }>(`/staff/documents?limit=${PAGE}&offset=0`); setLibrary(page.items); setLibraryTotal(page.total); }
    catch (e) { setPicker(false); setError((e as Error).message); }
  }
  async function loadMore() {
    if (!library || loadingMore) return;
    setLoadingMore(true);
    try { const page = await request<{ items: LibraryItem[]; total: number }>(`/staff/documents?limit=${PAGE}&offset=${library.length}`); setLibrary(current => [...(current ?? []), ...page.items.filter(item => !current?.some(c => c.id === item.id))]); setLibraryTotal(page.total); }
    catch (e) { setError((e as Error).message); } finally { setLoadingMore(false); }
  }
  function addChosen() {
    void run("select", async () => { let result: Context | undefined; for (const id of chosen) { result = await request<Context>(base, "POST", { document_id: id }); setChosen(ids => ids.filter(x => x !== id)); } setPicker(false); return result; });
  }
  function upload(file: File) {
    const scope = `upload:${file.name}:${file.size}:${file.lastModified}`;
    void run("upload", async () => {
      setProgress({ name: file.name, size: file.size, percent: 0 });
      const csrf = await fetch(`${API_URL}/auth/csrf`, { credentials: "include", cache: "no-store" });
      if (!csrf.ok) throw new Error("Please sign in again before uploading.");
      const token = (await csrf.json()).csrf_token; const body = new FormData(); body.append("file", file);
      try {
        const document = await new Promise<{ id: number }>((resolve, reject) => {
          const call = new XMLHttpRequest(); xhr.current = call; call.open("POST", `${API_URL}/staff/documents`); call.withCredentials = true;
          call.setRequestHeader("X-CSRF-Token", token); call.setRequestHeader("Idempotency-Key", key(scope));
          call.upload.onprogress = e => { if (e.lengthComputable && mounted.current) setProgress({ name: file.name, size: file.size, percent: Math.round(100 * e.loaded / e.total) }); };
          call.onload = () => { if (call.status >= 200 && call.status < 300) resolve(JSON.parse(call.responseText)); else { let detail = "Upload failed. Retry the same file."; try { const p = JSON.parse(call.responseText); if (typeof p.detail === "string") detail = p.detail; } catch {} reject(new Error(detail)); } };
          call.onerror = () => reject(new Error("Upload connection interrupted. Retry the same file."));
          call.onabort = () => reject(new Error("Upload cancelled."));
          call.send(body);
        });
        delete keys.current[scope];
        // The file now lives in your private library; selecting it only references it.
        const result = await request<Context>(base, "POST", { document_id: document.id });
        if (mounted.current) setUploaded(true);
        return result;
      } finally { xhr.current = null; if (mounted.current) setProgress(null); }
    });
  }
  const remove = (item: Selection) => void run(`remove-${item.id}`, () => request<Context>(`${base}/${item.id}`, "DELETE"));
  const repin = (item: Selection) => void run(`latest-${item.id}`, () => request<Context>(`${base}/${item.id}/use-latest`, "POST"));
  const retry = (item: Selection) => void run(`retry-${item.id}`, async () => {
    await request(`/staff/documents/${item.document_id}/reindex`, "POST", undefined, { "Idempotency-Key": key(`reindex:${item.document_id}:${item.id}`) });
    delete keys.current[`reindex:${item.document_id}:${item.id}`];
    return request<Context>(base);
  });

  const items = data?.items ?? [];
  const selectedIds = new Set(items.filter(i => i.owned).map(i => i.document_id));
  const editable = !!data?.editable;
  const full = items.length >= (data?.max_selections ?? 20);
  const readyCount = items.filter(i => i.state === "ready").length;

  return <section aria-labelledby="project-context-heading" className={cn(cardClass, "min-w-0 space-y-5 p-5 sm:p-7")}>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div className="min-w-0"><h2 id="project-context-heading" className="flex items-center gap-2 text-lg font-semibold">Project context <span className="text-sm font-normal text-slate-400">(optional)</span></h2>
        <p className="mt-1 text-sm leading-6 text-slate-500">Attach private project documents for AI drafting. Only you can read your files; colleagues see that a private document is attached.</p></div>
      {editable && <div className="flex flex-wrap gap-2">
        <button type="button" disabled={!!busy || full} onClick={() => void openPicker()} className={buttonClass({ variant: "secondary", size: "sm" })}><BookOpen aria-hidden />Select from previous uploads</button>
      </div>}
    </div>
    {error && <Alert action={!data ? <button type="button" onClick={() => { setError(""); void load(); }} className="underline">Retry</button> : undefined}>{error}</Alert>}
    {editable && (!full || progress || uploaded) && <UploadPill className="-mt-3" label="Upload PDF/DOCX" accept={[".pdf", ".docx"]} hint="Upload PDF/DOCX: drop it here" file={progress} progress={progress?.percent ?? 0}
      status={progress ? "uploading" : uploaded ? "done" : "idle"} disabled={!!busy} doneLabel="Uploaded and selected"
      onFile={upload} onReject={setError} onDoneComplete={() => setUploaded(false)} />}
    {!data && !error && <p role="status" className="flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading project context…</p>}

    {data && (items.length === 0
      ? <div className="rounded-2xl border border-dashed border-slate-200 bg-white/40 px-5 py-6 text-center text-sm text-slate-500"><FileText aria-hidden className="mx-auto size-6 text-brand-300" /><p className="mt-2">No project documents selected. Drafting will use the role brief only.</p></div>
      : <ul className="space-y-2.5">{items.map(item => <li key={item.id} className={cn("rounded-2xl border bg-white/50 p-4", data.drafting.blocking_selection_ids.includes(item.id) ? "border-amber-200/80" : "border-slate-200/70")}>
        <div className="flex flex-wrap items-start gap-3">
          <span aria-hidden className={cn("grid size-10 shrink-0 place-items-center rounded-xl ring-1 ring-inset", !item.owned ? "bg-slate-50 text-slate-400 ring-slate-200/70" : item.file_type === "pdf" ? "bg-red-50 text-red-600 ring-red-200/70" : "bg-sky-50 text-sky-600 ring-sky-200/70")}>{item.owned ? <FileText className="size-[18px]" /> : <LockKeyhole className="size-[18px]" />}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2"><p className="min-w-0 break-all text-sm font-semibold">{item.owned ? item.filename ?? "Archived document" : "Private document"}</p><Badge tone={stateTone[item.state]} dot>{item.state === "processing" && <Loader2 aria-hidden className="size-3 animate-spin" />}{stateLabel[item.state]}</Badge></div>
            <p className="mt-1 text-xs text-slate-500">{item.owned ? [item.version ? `Version ${item.version}` : "", size(item.size_bytes), `Selected ${formatDateTime(item.selected_at)}`].filter(Boolean).join(" · ") : `Selected by a colleague · ${formatDateTime(item.selected_at)}`}</p>
            {item.state !== "ready" && <p className={cn("mt-2 text-xs leading-5", item.state === "failed" ? "text-red-600" : "text-slate-600")}>{item.message}{item.failure_code ? ` (${item.failure_code.replaceAll("_", " ")})` : ""}</p>}
          </div>
          {editable && <div className="flex flex-wrap items-center gap-1">
            {item.owned && ["failed", "reindex_required", "awaiting_configuration"].includes(item.state) && <button type="button" disabled={!!busy} onClick={() => retry(item)} className={buttonClass({ variant: "ghost", size: "sm" })}>{busy === `retry-${item.id}` ? <Spinner /> : <RotateCw aria-hidden />}Retry</button>}
            {item.owned && item.state === "outdated" && <button type="button" disabled={!!busy} onClick={() => repin(item)} className={buttonClass({ variant: "ghost", size: "sm" })}>{busy === `latest-${item.id}` ? <Spinner /> : <RefreshCw aria-hidden />}Use version {item.latest_version}</button>}
            <button type="button" disabled={!!busy} onClick={() => remove(item)} aria-label={`Remove ${item.owned ? item.filename ?? "document" : "private document"} from this vacancy`} title="Remove from this vacancy (the file stays in your previous uploads)" className={buttonClass({ variant: "ghost", size: "sm", className: "text-slate-500 hover:bg-red-50 hover:text-red-600" })}>{busy === `remove-${item.id}` ? <Spinner /> : <X aria-hidden />}Remove</button>
          </div>}
        </div>
      </li>)}</ul>)}

    {data && <div className="space-y-2.5">
      {items.length > 0 && (data.drafting.inputs_ready
        ? <p className="flex items-start gap-2 rounded-xl bg-emerald-50/70 p-3 text-sm text-emerald-800"><Check aria-hidden className="mt-0.5 size-4 shrink-0" />{readyCount} {readyCount === 1 ? "document is" : "documents are"} indexed and ready as drafting context.</p>
        : <p className="flex items-start gap-2 rounded-xl bg-amber-50/70 p-3 text-sm leading-6 text-amber-900"><Info aria-hidden className="mt-0.5 size-4 shrink-0" />Drafting with documents waits until every selected document is Ready. To draft from the role brief alone, remove the documents above.</p>)}
      {data.drafting.dependency && <p className="flex items-start gap-2 text-xs leading-5 text-slate-500"><Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />AI drafting of the job description and responsibilities is not available yet. Your selections are saved with this draft for when it is.</p>}
      {!editable && <p className="text-xs text-slate-500">Approved and archived versions are read-only. Create a new draft to change project context.</p>}
    </div>}

    <Dialog open={picker} onClose={() => { if (busy !== "select") setPicker(false); }} size="md" title="Select from previous uploads" icon={<BookOpen />} description="Files you uploaded earlier. Selecting one references it for this vacancy; it is not copied or shared.">
      {picker && error && <Alert className="mb-4">{error}</Alert>}
      {!library ? <p role="status" className="flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading your uploads…</p>
        : library.length === 0 ? <div className="rounded-2xl border border-dashed border-slate-200 px-5 py-8 text-center text-sm text-slate-500"><FileText aria-hidden className="mx-auto size-6 text-brand-300" /><p className="mt-2">No previous uploads yet. Close this and use the upload bar to add a PDF or DOCX.</p></div>
        : <>
          {(libraryTotal > 6 || query) && <label className="relative mb-3 block"><span className="sr-only">Search by file name</span><Search aria-hidden className="pointer-events-none absolute left-3.5 top-1/2 size-4 -translate-y-1/2 text-slate-400" /><input type="search" value={query} onChange={e => setQuery(e.target.value)} placeholder="Search by file name" className={cn(inputClass, "h-10 pl-10 text-sm")} /></label>}
          {(() => { const term = query.trim().toLowerCase(); const shown = term ? library.filter(doc => doc.versions[0]?.original_filename.toLowerCase().includes(term)) : library;
            return shown.length === 0 ? <p className="py-6 text-center text-sm text-slate-500">No uploads match “{query}”.</p>
            : <ul className="max-h-80 space-y-1.5 overflow-y-auto pr-1">{shown.map(doc => { const latest = doc.versions[0]; if (!latest) return null; const already = selectedIds.has(doc.id); const checked = already || chosen.includes(doc.id);
              return <li key={doc.id}><label className={cn("flex items-center gap-3 rounded-xl border p-3 text-sm transition-colors", already ? "cursor-default border-slate-200/70 opacity-60" : checked ? "cursor-pointer border-brand-300 bg-brand-50/60" : "cursor-pointer border-slate-200/70 hover:border-slate-300")}>
                <input type="checkbox" className="size-4 shrink-0 accent-brand-600" disabled={already || !!busy} checked={checked} onChange={e => setChosen(ids => e.target.checked ? [...ids, doc.id] : ids.filter(id => id !== doc.id))} />
                <span aria-hidden className={cn("shrink-0 rounded-md px-1.5 py-0.5 text-[0.6rem] font-bold uppercase text-white", latest.file_type === "pdf" ? "bg-red-500" : "bg-sky-500")}>{latest.file_type}</span>
                <span className="min-w-0 flex-1"><span className="block truncate font-medium" title={latest.original_filename}>{latest.original_filename}</span><span className="text-xs text-slate-500">Version {latest.version} · {size(latest.size_bytes)} · {formatDateTime(latest.created_at)}{already ? " · already selected" : ""}</span></span>
                <Badge tone={latest.status === "ready" ? "success" : latest.status === "failed" ? "danger" : ["processing", "uploaded"].includes(latest.status) ? "brand" : "warning"}>{libraryLabel[latest.status] ?? latest.status}</Badge>
              </label></li>; })}</ul>; })()}
          {library.length < libraryTotal && !query.trim() && <button type="button" disabled={loadingMore} onClick={() => void loadMore()} className={buttonClass({ variant: "ghost", size: "sm", className: "mt-2 w-full" })}>{loadingMore ? <Spinner /> : null}Load more ({libraryTotal - library.length} remaining)</button>}
          {chosen.some(id => library.find(doc => doc.id === id)?.versions[0]?.status !== "ready") && <p className="mt-3 flex items-start gap-2 text-xs leading-5 text-slate-500"><Info aria-hidden className="mt-0.5 size-3.5 shrink-0" />Files that are not Ready yet can be selected, but drafting with documents waits until they finish indexing.</p>}
          {items.length + chosen.length > (data?.max_selections ?? 20) && <p className="mt-3 text-xs text-red-600">A vacancy draft can reference up to {data?.max_selections ?? 20} documents. Deselect {items.length + chosen.length - (data?.max_selections ?? 20)} to continue.</p>}
        </>}
      <div className="mt-5 flex flex-wrap justify-end gap-3">
        <button type="button" disabled={busy === "select"} onClick={() => setPicker(false)} className={buttonClass({ variant: "ghost" })}>Cancel</button>
        <button type="button" disabled={!chosen.length || !!busy || items.length + chosen.length > (data?.max_selections ?? 20)} onClick={addChosen} className={buttonClass()}>{busy === "select" ? <Spinner /> : <FileUp aria-hidden />}{chosen.length ? `Add ${chosen.length} ${chosen.length === 1 ? "document" : "documents"}` : "Add documents"}</button>
      </div>
    </Dialog>
  </section>;
}
