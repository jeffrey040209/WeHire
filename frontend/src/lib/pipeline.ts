import { adminRequest as request } from "@/lib/admin-api";

/** The hiring pipeline board: one card per application, placed in a column worked out by the server. */

export type Stage = "uploaded" | "screened" | "shortlisted" | "scheduled" | "interviewed" | "on_hold" | "rejected";
export type Outcome = "shortlist" | "hold" | "reject";
export type PipelineCard = {
  application_id: number; vacancy_id: number; vacancy: string; name: string;
  role: { title: string | null; employer: string | null; current: boolean } | null;
  level: string | null; years: number | null; score: number | null;
  recommendation: string; decision: string; stage: Stage;
  /** The next interview, e.g. "Tue 30 Dec, 10:00". */
  interview: string | null;
  /** The panel's overall view from submitted feedback. */
  verdict: string | null; tests: string[];
};
export type Board = { vacancies: { id: number; title: string }[]; items: PipelineCard[]; limited: boolean };

export const STAGES: { key: Stage; label: string }[] = [
  { key: "uploaded", label: "Uploaded" }, { key: "screened", label: "AI Screened" }, { key: "shortlisted", label: "Shortlisted" },
  { key: "scheduled", label: "Interview Scheduled" }, { key: "interviewed", label: "Interviewed" },
];
export const OUTCOME_STAGES: { key: Stage; label: string }[] = [{ key: "on_hold", label: "On hold" }, { key: "rejected", label: "Rejected" }];

/** Dropping a card on these columns saves this staff decision. */
export const OUTCOME_FOR: Partial<Record<Stage, Outcome>> = { shortlisted: "shortlist", on_hold: "hold", rejected: "reject" };

/**
 * Where a card may move. Staff decisions need a current recommendation (or a failed screening), and an
 * interview can only be scheduled for a shortlisted candidate. The system fills Uploaded, AI Screened and Interviewed.
 */
export function targets(card: PipelineCard): Stage[] {
  switch (card.stage) {
    case "uploaded": return card.recommendation === "processing_issue" ? ["on_hold", "rejected"] : [];
    case "screened": return ["shortlisted", "on_hold", "rejected"];
    case "shortlisted": return ["scheduled", "on_hold", "rejected"];
    case "scheduled": case "interviewed": return ["on_hold", "rejected"];
    case "on_hold": return ["shortlisted", "rejected"];
    case "rejected": return ["shortlisted", "on_hold"];
  }
}

type Review = { review_context: Record<string, unknown>; outdated: boolean; recommendation: { id: number } | null };

export const pipelineApi = {
  board: (vacancyId?: number) => request<Board>(`/staff/pipeline${vacancyId ? `?vacancy_id=${vacancyId}` : ""}`),
  /** Save a staff decision exactly as the review page does, against the application's current review. */
  async decide(applicationId: number, outcome: Outcome) {
    const review = await request<Review>(`/staff/applications/${applicationId}/review`);
    await request(`/staff/applications/${applicationId}/decisions`, "POST", {
      review_context: review.review_context, recommendation_id: review.outdated ? null : review.recommendation?.id ?? null,
      outcome, remark: null, confirmed: true,
    }, { "Idempotency-Key": crypto.randomUUID() });
  },
};
