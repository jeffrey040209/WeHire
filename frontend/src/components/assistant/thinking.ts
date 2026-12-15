/**
 * Live "what the assistant is doing" steps, derived from the job's own audit trail: the tool
 * calls the backend records as each one finishes and the model rounds it records as they start.
 * Provider-independent and never shows model reasoning text, only what actually happened.
 */
export type ToolCallReceipt = { name: string; status: string };
export type ModelCallReceipt = { status: string };
export type ThinkingStep = { label: string; count: number; failed: boolean };
export type Thinking = { current: string; done: ThinkingStep[] };

const DONE: Record<string, string> = {
  list_my_vacancies: "Checked your vacancies",
  get_vacancy_details: "Read the vacancy details",
  list_applications: "Listed applications",
  get_application_summary: "Read the application",
  get_screening_evidence: "Reviewed screening evidence",
  get_eligibility_results: "Checked eligibility answers",
  get_recommendation_history: "Read the recommendation history",
  get_processing_status: "Checked processing status",
  get_dashboard_metrics: "Pulled dashboard figures",
  compare_applications: "Compared applications",
  get_assessment_summary: "Read DISC and IQ results",
  get_application_attachments: "Found the attachments",
  record_decision: "Prepared a decision card",
  reassess_matching: "Prepared a reassessment card",
  draft_interview_questions: "Prepared an interview questions card",
  revise_vacancy_draft: "Prepared a vacancy revision card",
  start_salary_research: "Prepared a salary research card",
  find_potential_candidates: "Prepared a candidate search card",
};

export function deriveThinking(job: { status: string; tool_calls?: ToolCallReceipt[]; llm_calls?: ModelCallReceipt[] }): Thinking {
  const done: ThinkingStep[] = [];
  for (const call of job.tool_calls ?? []) {
    const failed = call.status !== "succeeded";
    const label = failed ? "Couldn't open one record" : DONE[call.name] ?? "Looked something up";
    const last = done.at(-1);
    if (last && last.label === label) last.count += 1;
    else done.push({ label, count: 1, failed });
  }
  const calls = job.llm_calls ?? [];
  const modelBusy = calls.some(call => ["started", "received"].includes(call.status));
  // A finished model round with no newer tool receipt means a tool is running right now.
  const current = job.status === "queued" ? "Getting started"
    : modelBusy ? (done.length ? "Reviewing what I found" : "Understanding your request")
    : calls.length ? "Looking things up"
    : "Getting started";
  return { current, done };
}
