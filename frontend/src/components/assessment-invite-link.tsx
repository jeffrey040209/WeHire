"use client";

import { useId, useState, type ReactNode } from "react";
import { Link2 } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Alert } from "@/components/ui/feedback";
import { buttonClass, inputClass } from "@/components/ui/styles";
import { adminRequest } from "@/lib/admin-api";

/** `trigger` replaces the default pill, for compact rows (an icon button); it receives the function that opens the link. */
export function AssessmentInviteLink({ applicationId, trigger }: { applicationId: number; trigger?: (open: () => void) => ReactNode }) {
  const linkId = useId();
  const [open, setOpen] = useState(false);
  const [link, setLink] = useState("");
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");

  async function showLink() {
    setOpen(true);
    setCopied(false);
    setError("");
    if (link || busy) return;
    setBusy(true);
    try {
      const { path } = await adminRequest<{ path: string }>(`/staff/applications/${applicationId}/assessment-invite`, "POST");
      setLink(new URL(path, process.env.NEXT_PUBLIC_ASSESSMENT_ORIGIN || window.location.origin).href);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to create the assessment link.");
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    try {
      await navigator.clipboard.writeText(link);
      setError("");
      setCopied(true);
    } catch {
      document.getElementById(linkId)?.focus();
      setError("Select and copy the link from the field.");
    }
  }

  return <>
    {trigger ? trigger(() => void showLink()) : <button type="button" onClick={() => void showLink()}
      className="group inline-flex h-8 items-center gap-1.5 whitespace-nowrap rounded-full bg-brand-50 px-3 text-xs font-semibold text-brand-700 ring-1 ring-inset ring-brand-200/80 transition hover:-translate-y-px hover:bg-brand-100 hover:ring-brand-300 hover:shadow-[0_6px_14px_-8px_var(--color-accent-glow)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 active:translate-y-0 dark:bg-white/[0.08] dark:text-[#d9d0ff] dark:ring-white/15 dark:hover:bg-white/[0.14]">
      <Link2 data-button-icon aria-hidden className="size-3.5 transition-transform group-hover:-rotate-12" />Assessment link
    </button>}
    <Dialog open={open} onClose={() => setOpen(false)} title="Assessment link" icon={<Link2 />}
      description="Share this link with the candidate so they can complete DISC and IQ.">
      {busy && <p role="status" className="text-sm text-slate-600">Preparing link…</p>}
      {error && <Alert>{error}</Alert>}
      {link && <div className="space-y-3">
        <label htmlFor={linkId} className="block text-sm font-medium">Candidate link</label>
        <input id={linkId} value={link} readOnly className={inputClass} onFocus={event => event.currentTarget.select()} />
        <button type="button" className={buttonClass()} onClick={() => void copy()}>{copied ? "Copied" : "Copy link"}</button>
      </div>}
    </Dialog>
  </>;
}
