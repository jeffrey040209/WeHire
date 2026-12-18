"use client";

import { useCallback, useEffect, useState } from "react";
import { Check } from "lucide-react";
import { DiscQuestionnaire } from "@/components/disc-questionnaire";
import { IqTest } from "@/components/iq-test";
import { Alert, Spinner } from "@/components/ui/feedback";
import { Reveal } from "@/components/ui/motion";
import { buttonClass, cardClass, cn } from "@/components/ui/styles";
import { API_URL } from "@/lib/api";

type Invite = { role_title: string; completed: { disc: boolean; iq: boolean } };
const ignorePending = () => {};

export function ExternalAssessmentPage({ token }: { token: string }) {
  const [invite, setInvite] = useState<Invite | null>(null);
  const [error, setError] = useState("");

  const request = useCallback(async <T,>(path: string, method = "GET", body?: unknown,
    extraHeaders: Record<string, string> = {}): Promise<T> => {
    const headers = new Headers(extraHeaders);
    headers.set("X-Assessment-Invite", token);
    headers.set("Accept", "application/json");
    if (body !== undefined) headers.set("Content-Type", "application/json");
    const response = await fetch(`${API_URL}${path}`, {
      method, headers, credentials: "same-origin", cache: "no-store", referrerPolicy: "no-referrer",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    const data = await response.json().catch(() => null);
    if (!response.ok || data === null) {
      throw new Error(typeof data?.detail === "string" ? data.detail : "WeHire couldn’t reach the assessment service. Reload this page and try again.");
    }
    return data as T;
  }, [token]);

  const load = useCallback(async () => {
    try {
      setInvite(await request<Invite>("/assessment-invite"));
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unable to load the assessment invite.");
    }
  }, [request]);
  useEffect(() => {
    const timer = setTimeout(() => void load(), 0);
    return () => clearTimeout(timer);
  }, [load]);
  const onComplete = useCallback(() => { void load(); }, [load]);

  // Both done: only a centred thank-you remains, so the candidate knows nothing else is needed.
  if (invite?.completed.disc && invite.completed.iq) return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <main className="grid min-h-dvh place-items-center px-4 py-10">
      <Reveal className={cn(cardClass, "w-full max-w-md p-8 text-center sm:p-10")}>
        <div role="status" aria-live="polite">
          <span aria-hidden className="mx-auto grid size-16 place-items-center rounded-full bg-gradient-to-br from-emerald-400 to-emerald-600 text-white shadow-[0_10px_24px_-8px_rgb(16_185_129/0.6)] ring-8 ring-emerald-500/15 dark:from-emerald-400 dark:to-emerald-500 dark:ring-emerald-400/15">
            <Check strokeWidth={3} className="size-8" />
          </span>
          <p className="mt-6 text-sm font-semibold text-brand-600 dark:text-[#c4b5fd]">WeHire</p>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight sm:text-3xl">You’re all done</h1>
          <p className="mt-3 text-sm leading-6 text-slate-600">Thank you for completing the DISC questionnaire and IQ test for <span className="font-medium text-slate-900">{invite.role_title}</span>.</p>
          <p className="mt-2 text-sm leading-6 text-slate-500">Your answers have been sent to the hiring team. You can close this page now.</p>
        </div>
      </Reveal>
    </main>
  </div>;

  return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <main className="mx-auto max-w-5xl px-4 py-10 sm:px-6">
      <header className={cn(cardClass, "p-6 sm:p-8")}>
        <p className="text-sm font-semibold text-brand-600">WeHire</p>
        <h1 className="mt-2 text-3xl font-semibold tracking-tight">Your assessments</h1>
        {invite && <>
          <p className="mt-2 text-sm text-slate-600">{invite.role_title}</p>
          <nav aria-label="Assessments" className="mt-5 flex flex-wrap gap-2">
            <a href="#disc" className={buttonClass({ variant: "secondary", size: "sm" })}>DISC questionnaire</a>
            <a href="#iq" className={buttonClass({ variant: "secondary", size: "sm" })}>IQ test</a>
          </nav>
        </>}
      </header>
      {error && <Alert className="mt-5" action={<button type="button" onClick={() => void load()} className="underline">Retry</button>}>{error}</Alert>}
      {!invite && !error && <p role="status" className="mt-5 flex items-center gap-2 text-sm"><Spinner />Loading assessments…</p>}
      {invite && <>
        <div id="disc" className="scroll-mt-5"><DiscQuestionnaire inviteRequest={request} onComplete={onComplete} onPendingChange={ignorePending} /></div>
        <div id="iq" className="scroll-mt-5"><IqTest inviteRequest={request} onComplete={onComplete} onPendingChange={ignorePending} /></div>
      </>}
    </main>
  </div>;
}
