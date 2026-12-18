"use client";

import { useRef, useState } from "react";
import { ScanSearch } from "lucide-react";
import { CitedEvidence, Citation } from "@/components/ui/evidence";
import { SectionHeading } from "@/components/ui/section-heading";
import { Alert, Badge } from "@/components/ui/feedback";
import { buttonClass } from "@/components/ui/styles";
import { adminRequest as request } from "@/lib/admin-api";

export type QualityIssue = { kind: string; severity: "warning" | "critical"; rule_id: number | null; criterion_id: number | null; summary: string; citations: { evidence_id: number; source_id: number; quote: string }[] };
export type Quality = { id: number; job_id: number; recommendation_id: number; round: number; verdict: "passed" | "warnings" | "manual_review"; rerun_target: string | null; issues: QualityIssue[]; created_at: string };
type Job = { id: number; status: string; failure_reason: string | null };

const verdicts = { passed: ["success", "Passed"], warnings: ["warning", "Warnings"], manual_review: ["danger", "Needs manual review"] } as const;
const kinds: Record<string, string> = {
  answer_contradiction: "Answer contradicts resume",
  unsupported_claim: "Unsupported claim",
  rating_inconsistency: "Rating inconsistency",
  recommendation_inconsistency: "Recommendation inconsistency",
  version_mismatch: "Version mismatch",
};

export function QualityCheck({ applicationId, recommendationId, canRun, quality, jobs, criteria, rules, sources, onQueued }: {
  applicationId: number; recommendationId: number; canRun: boolean; quality: Quality | null; jobs: Job[];
  criteria: Record<number, string>; rules: Record<number, string>;
  sources: { source_id: number; location: string; text: string }[]; onQueued: () => void;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const keys = useRef<Record<number, string>>({});
  const active = jobs.some(j => ["queued", "running"].includes(j.status));
  const current = quality && quality.recommendation_id === recommendationId ? quality : null;
  const failed = jobs[0]?.status === "failed" ? jobs[0] : null;

  async function run() {
    keys.current[recommendationId] ??= crypto.randomUUID();
    setBusy(true); setError("");
    try {
      await request(`/staff/applications/${applicationId}/quality-jobs`, "POST", { recommendation_id: recommendationId }, { "Idempotency-Key": keys.current[recommendationId] });
      delete keys.current[recommendationId];
      onQueued();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }

  const [tone, label] = current ? verdicts[current.verdict] : ["neutral", active ? "Checking…" : "Not checked yet"] as const;
  return <div className="space-y-3">
    <SectionHeading title="Quality check" tone={tone} status={current?.issues.length ? `${label}, ${current.issues.length} ${current.issues.length === 1 ? "issue" : "issues"}` : label} />
    <div className="space-y-4 rounded-2xl border border-slate-200/70 bg-white/50 p-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-slate-500">{current?.round === 1 ? "After one automatic rerun" : current ? "Latest check of the current recommendation" : active ? "Checking the current recommendation…" : "Not checked yet"}</p>
        <button type="button" disabled={!canRun || busy || active} onClick={() => void run()} className={buttonClass({ variant: "secondary", size: "sm" })}>
          <ScanSearch aria-hidden />{current ? "Check again" : "Run quality check"}
        </button>
      </div>
      <p className="text-xs leading-5 text-slate-500">Compares the candidate&apos;s answers with the resume, and checks ratings and the recommendation against the evidence and role level. It flags issues only; it never changes ratings or decides.</p>
      {error && <Alert>{error}</Alert>}
      {failed && !active && <Alert tone="warning">The last quality check failed{failed.failure_reason ? `: ${failed.failure_reason}` : ""}. Run it again.</Alert>}
      {current?.issues.some(i => i.kind === "answer_contradiction" && i.severity === "critical") && <Alert tone="warning">Resume evidence contradicts a mandatory answer, so this application is in Requirement check for HR.</Alert>}
      {current && current.issues.length === 0 && <p className="text-sm text-slate-600">No contradictions or unsupported claims found.</p>}
      {current && current.issues.length > 0 && <ul className="space-y-2.5">{current.issues.map((issue, i) => {
        const target = issue.rule_id ? rules[issue.rule_id] ?? `Requirement ${issue.rule_id}` : issue.criterion_id ? criteria[issue.criterion_id] ?? `Criterion ${issue.criterion_id}` : null;
        return <li key={i} className={issue.severity === "critical" ? "rounded-xl border border-red-200/70 border-l-4 border-l-red-400 bg-red-50/40 p-3.5 dark:border-red-400/30 dark:bg-red-500/10" : "rounded-xl border border-amber-200/70 border-l-4 border-l-amber-400 bg-amber-50/40 p-3.5 dark:border-amber-400/30 dark:bg-amber-500/10"}>
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold">{kinds[issue.kind] ?? issue.kind}</span>
            <Badge tone={issue.severity === "critical" ? "danger" : "warning"}>{issue.severity === "critical" ? "Critical" : "Warning"}</Badge>
            {target && <span className="text-xs text-slate-500">{target}</span>}
          </div>
          <p className="mt-1.5 text-sm leading-6 text-slate-700">{issue.summary}</p>
          {issue.citations.length > 0 && <CitedEvidence compact className="mt-2.5" count={issue.citations.length} preview={issue.citations[0].quote}>{issue.citations.map((cite, j) => { const source = sources.find(s => s.source_id === cite.source_id); return <Citation key={j} evidenceId={cite.evidence_id} location={source?.location} quote={cite.quote} sourceText={source?.text} />; })}</CitedEvidence>}
        </li>;
      })}</ul>}
    </div>
  </div>;
}
