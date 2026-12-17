/** What a candidate has submitted for one application (receipt only, not interpretation). */
export type ApplicationProgress = { resume: boolean; questions: string; disc: boolean; iq: boolean; complete: boolean };
export type ProgressStep = { key: "resume" | "questions" | "disc" | "iq"; label: string; done: boolean };

/** Checklist in submission order; mandatory questions are left out when the vacancy has none. */
export function progressSteps(progress: ApplicationProgress): ProgressStep[] {
  return [
    { key: "resume", label: "Resume", done: progress.resume },
    ...(progress.questions === "not_required" ? [] : [{ key: "questions" as const, label: "Mandatory questions", done: progress.questions === "submitted" }]),
    { key: "disc", label: "DISC questionnaire", done: progress.disc },
    { key: "iq", label: "IQ test", done: progress.iq },
  ];
}

export function progressSummary(progress: ApplicationProgress) {
  const steps = progressSteps(progress), done = steps.filter(step => step.done).length;
  return { steps, done, total: steps.length, complete: progress.complete, label: progress.complete ? "All items submitted" : `${done} of ${steps.length} submitted` };
}

/** The page where a candidate submits one checklist item. */
export function stepHref(applicationId: number, key: ProgressStep["key"]) {
  return key === "resume" ? `/candidate/resume?application_id=${applicationId}` : `/candidate/assessments/${key}?application_id=${applicationId}`;
}
