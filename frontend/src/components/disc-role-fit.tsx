"use client";

import { useEffect, useRef, useState } from "react";
import { Check, CircleAlert } from "lucide-react";
import { adminRequest as request } from "@/lib/admin-api";
import { Alert, Badge, Spinner } from "@/components/ui/feedback";
import { RevealIn, RevealScope, TypedText, revealEnd, revealPlan, useRevealAfterWait, type RevealSlot } from "@/components/ui/typing-reveal";
import { buttonClass, cn } from "@/components/ui/styles";

export type RoleFit = {
  profile: string; alignment: "strong" | "partial" | "limited"; summary: string;
  strengths: string[]; considerations: string[]; advisory_only: true;
};
export type RoleFitValue = {
  role_title: string | null; fit: RoleFit | null; available: boolean;
  job: { id: number; status: string; failure_reason: string | null } | null;
};

const ALIGNMENT = {
  strong: { label: "Strong alignment", tone: "success" },
  partial: { label: "Partial alignment", tone: "brand" },
  limited: { label: "Limited alignment", tone: "warning" },
} as const;

/** Staff-only: how the candidate's DISC work style lines up with the role this application is for. */
export function DiscRoleFit({ applicationId, value, canRequest, onRefresh }: {
  applicationId: number; value: RoleFitValue; canRequest: boolean; onRefresh?: () => Promise<void>;
}) {
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const key = useRef<string | null>(null);
  const { fit, job } = value;
  const pending = !!job && ["queued", "running"].includes(job.status);
  const role = value.role_title ?? "This role";
  // Generated while watching (job seen running, then a new result): reveal the summary, then the lists.
  const reveal = useRevealAfterWait(applicationId, pending, fit?.summary);
  const plan = fit ? revealPlan([fit.summary, ...fit.strengths, ...fit.considerations]) : [];
  const slots = (from: number, length: number) => plan.slice(from, from + length);

  useEffect(() => {
    if (!pending || !onRefresh) return;
    const timer = setInterval(() => { if (document.visibilityState !== "hidden") void onRefresh(); }, 4000);
    return () => clearInterval(timer);
  }, [pending, onRefresh]);

  async function assess() {
    if (busy || pending) return;
    setBusy(true); setError("");
    key.current ??= crypto.randomUUID();
    try {
      await request(`/staff/applications/${applicationId}/disc-role-fit`, "POST", undefined, { "Idempotency-Key": key.current });
      key.current = null; await onRefresh?.();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  const heading = <div>
    <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1.5">
      {fit && <Badge tone={ALIGNMENT[fit.alignment].tone} dot>{ALIGNMENT[fit.alignment].label}</Badge>}
      <span className="text-sm font-medium text-slate-500 dark:text-white/60">Work-style fit</span>
    </div>
    <h3 className="mt-2 text-2xl font-bold tracking-tight text-slate-950 dark:text-white">{role}</h3>
  </div>;

  if (!fit) return <section aria-label="DISC role fit" className="rounded-2xl border border-slate-200/80 bg-white/60 p-5 sm:p-6 dark:border-white/10 dark:bg-white/5">
    {heading}
    {pending ? <p role="status" className="mt-3 flex items-center gap-2 text-sm text-slate-500"><Spinner />Comparing the DISC result with this role…</p>
      : <p className="mt-3 text-sm leading-6 text-slate-500">{value.available
        ? "Compare the candidate's DISC work style with the demands of this role."
        : "AI analysis is currently unavailable. The DISC scores above are still accurate."}</p>}
    {canRequest && value.available && !pending && <button type="button" disabled={busy} onClick={() => void assess()} className={buttonClass({ variant: "secondary", size: "sm", className: "mt-4" })}>
      {busy && <Spinner />}{job?.status === "failed" ? "Retry role fit" : "Assess role fit"}
    </button>}
    {job?.failure_reason && !pending && <Alert className="mt-3" tone="warning">{job.failure_reason}</Alert>}
    {error && <Alert className="mt-3">{error}</Alert>}
  </section>;

  return <section aria-label="DISC role fit" className="rounded-2xl border border-slate-200/80 bg-white/60 p-5 sm:p-6 dark:border-white/10 dark:bg-white/5"><RevealScope active={reveal} revealKey={fit.summary}>
    {heading}
    <p className="mt-3 text-sm leading-7 text-slate-700 dark:text-white/85"><TypedText text={fit.summary} slot={plan[0]} /></p>
    <div className={cn("mt-5 grid gap-4", fit.considerations.length > 0 && "md:grid-cols-2")}>
      <FitList title="Where the style suits the role" items={fit.strengths} slots={slots(1, fit.strengths.length)} icon={<Check className="size-3" strokeWidth={3} />}
        dot="bg-emerald-500 text-white" box="border-emerald-200/70 bg-emerald-50/50 dark:border-emerald-400/20 dark:bg-emerald-400/[0.07]" />
      {fit.considerations.length > 0 && <FitList title="Worth exploring" items={fit.considerations} slots={slots(1 + fit.strengths.length, fit.considerations.length)} icon={<CircleAlert className="size-3.5" />}
        dot="text-amber-600 dark:text-amber-300" box="border-amber-200/70 bg-amber-50/50 dark:border-amber-400/20 dark:bg-amber-400/[0.07]" />}
    </div>
    <RevealIn as="p" at={revealEnd(plan)} className="mt-5 text-xs leading-5 text-slate-500">Based on preferred work style only, not skills, experience or ability. Use it alongside the screening results and interview.</RevealIn>
  </RevealScope></section>;
}

function FitList({ title, items, slots, icon, dot, box }: { title: string; items: string[]; slots: RevealSlot[]; icon: React.ReactNode; dot: string; box: string }) {
  return <RevealIn at={slots[0]} className={cn("rounded-xl border p-4", box)}>
    <h4 className="text-sm font-semibold">{title}</h4>
    <ul className="mt-3 space-y-2.5">{items.map((item, index) => <RevealIn as="li" key={index} at={slots[index]} className="flex gap-2.5 text-sm leading-6 text-slate-700 dark:text-white/85">
      <span aria-hidden className={cn("mt-1 grid size-4 shrink-0 place-items-center rounded-full", dot)}>{icon}</span><span><TypedText text={item} slot={slots[index]} /></span>
    </RevealIn>)}</ul>
  </RevealIn>;
}
