"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft } from "lucide-react";
import { AppHeader } from "@/components/app-frame";
import { ApplicationCompletion } from "@/components/application-completion";
import { MandatoryAnswers } from "@/components/mandatory-answers";
import { Alert, Spinner } from "@/components/ui/feedback";
import { buttonClass, cardClass, cn, inputClass } from "@/components/ui/styles";
import { UserMenu } from "@/components/user-menu";
import { adminRequest as request } from "@/lib/admin-api";
import type { Identity } from "@/lib/api";

type Context = { application_id: number; role_title: string };

export function CandidateMandatoryPage({ user, initialApplicationId }: {
  user: Identity; initialApplicationId?: string;
}) {
  const [applications, setApplications] = useState<Context[] | null>(null);
  const [selectedId, setSelectedId] = useState(initialApplicationId);
  const [error, setError] = useState("");
  const [answersPending, setAnswersPending] = useState(false);
  const [submittedApplication, setSubmittedApplication] = useState<number | null>(null);
  const clearSubmission = useCallback((id: number) => {
    setSubmittedApplication(current => current === id ? null : current);
  }, []);
  const selected = selectedId
    ? applications?.find(application => String(application.application_id) === selectedId)
    : applications?.[0];

  useEffect(() => {
    let active = true;
    request<{ items: Context[] }>("/candidate/resume-contexts")
      .then(result => { if (active) setApplications(result.items); })
      .catch(e => { if (active) setError((e as Error).message); });
    return () => { active = false; };
  }, []);

  return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <AppHeader caption="Mandatory questions" account={<UserMenu user={user} />} />
    <main id="main" className="mx-auto max-w-5xl px-4 py-8 sm:px-6 sm:py-10">
      <Link href="/candidate" className={buttonClass({ variant: "ghost", size: "sm" })}><ArrowLeft aria-hidden />Your input pages</Link>
      <h1 className="mt-5 text-3xl font-semibold tracking-tight">Mandatory questions</h1>
      {error ? <Alert className="mt-5">{error}</Alert> : !applications ? (
        <p role="status" className="mt-5 flex items-center gap-2 text-sm text-slate-500"><Spinner />Loading your applications…</p>
      ) : !applications.length ? (
        <section className={cn(cardClass, "mt-6 p-8 text-center")}>
          <p className="font-semibold">Apply to a vacancy first</p>
          <Link href="/candidate/vacancies" className={buttonClass({ className: "mt-4" })}>Explore vacancies</Link>
        </section>
      ) : <>
        {(applications.length > 1 || !selected) && <label className="mt-5 block text-sm font-medium">
          Application for your answers
          <select className={cn(inputClass, "mt-2 h-12")} disabled={answersPending}
            value={selected?.application_id ?? ""} onChange={event => setSelectedId(event.target.value)}>
            <option value="" disabled>Choose your application</option>
            {applications.map(application => <option key={application.application_id} value={application.application_id}>{application.role_title} · Application {application.application_id}</option>)}
          </select>
        </label>}
        {selected && <div className="mt-5" key={selected.application_id}>
          <ApplicationCompletion applicationId={selected.application_id} current="questions" roleTitle={selected.role_title}
            submitted={submittedApplication === selected.application_id} onSubmissionChecked={clearSubmission} />
          <MandatoryAnswers applicationId={selected.application_id} onPendingChange={setAnswersPending} onSubmitted={setSubmittedApplication} />
        </div>}
      </>}
    </main>
  </div>;
}
