import { adminRequest as request } from "@/lib/admin-api";
import { API_URL, TUNNEL_HEADERS } from "@/lib/api";
import type { GoogleStatus, Interview } from "@/lib/interviews";

export type FormKind = "technical" | "hr" | "both";
export type Recommendation = "strong_no" | "no" | "yes" | "strong_yes";

/** One row of the score sheet: a technical question (key starts with t) or a behavioural competency (h). levels is
 * four texts for ratings 1 to 4, or empty. */
export type FeedbackItem = {
  section: "technical" | "hr"; key: string; title: string; question: string; type: string; description: string;
  answer: string; solution: string; points: string[]; levels: string[]; red_flags: string[]; follow_ups: string[];
};
/** Until someone saves feedback, items follow the Question Bank; after that they are fixed, and outdated says the bank
 * has changed since (staff only; always false through a personal link). */
export type FeedbackForm = { kind: FormKind; level: string; items: FeedbackItem[]; outdated: boolean };

/** skipped: the question was not asked. heard: indexes of the key points the candidate covered. */
export type Answer = { rating: number | null; skipped: boolean; heard: number[]; note: string };
export type Feedback = {
  answers: Record<string, Answer>; recommendation: Recommendation | null; summary: string; revision: number;
  status: "draft" | "submitted";
};

export type LinkState = { state: "none" | "active" | "expired" | "revoked"; expires: string | null; emailed: string | null };
export type PanelMember = {
  key: string; name: string; role: string; email: string | null; removed: boolean; is_me: boolean;
  /** Gives feedback (counted, can get a link). False for HR, who only view it. */
  rates: boolean;
  status: "not_started" | "draft" | "submitted"; via: "self" | "link" | "hr" | null; entered_by: string | null;
  submitted_at: string | null; updated_at: string | null; link: LinkState;
  /** visible: the signed-in user may see this feedback; feedback is null when they may not. */
  visible: boolean; can_edit: boolean; feedback: Feedback | null;
};
type Choice = { count: number; reason: string | null };
export type FeedbackView = {
  interview: Interview;
  candidate: { name: string; application_id: number };
  role: { title: string };
  form: FeedbackForm | null;
  choices: { suggested: FormKind | null; level: string; technical: Choice; hr: Choice } | null;
  can_change_form: boolean;
  open: boolean; opens_at: string;
  panel: PanelMember[]; me: string | null; hidden: number; can_manage: boolean;
  /** Days a new personal link works, as admins set it in Administration. */
  link_days: number;
  /** The panel's submitted feedback at a glance: the overall view and the average 1 to 4 rating of each part. */
  summary: { submitted: number; total: number; verdict: string | null; technical: number | null; behavioural: number | null };
  decision: RoundDecision | null;
  /** The round has started on a live vacancy, so staff can record what happens next. */
  can_decide: boolean;
  google: GoogleStatus;
};

export type Decision = "next_round" | "offer" | "hold" | "reject";
export type RoundDecision = { decision: Decision; remark: string; by: string | null; at: string | null };
export const DECISIONS: Record<Decision, { label: string; done: string; hint: string }> = {
  next_round: { label: "Next round", done: "Next round", hint: "Book another interview. Stays shortlisted." },
  offer: { label: "Make an offer", done: "Offer", hint: "Moves to the Offer lane in Pipeline." },
  hold: { label: "Hold", done: "On hold", hint: "Keep for later. Moves to On hold." },
  reject: { label: "Reject", done: "Rejected", hint: "Not moving forward. Moves to Rejected." },
};

export type FeedbackEdit = { revision: number; answers: Record<string, Answer>; recommendation: Recommendation | null; summary: string; submit: boolean };

const base = (interviewId: number) => `/staff/interviews/${interviewId}/feedback`;

/** How long new personal feedback links work, for the whole company (Administration, admins only). */
export type LinkSettings = { days: number; default: number; min: number; max: number; built_in: boolean; changed_by: string | null; changed_at: string | null };
export const linkSettingsApi = {
  get: () => request<LinkSettings>("/admin/feedback-links"),
  save: (days: number) => request<LinkSettings>("/admin/feedback-links", "PUT", { days }),
};

export const feedbackApi = {
  get: (interviewId: number) => request<FeedbackView>(base(interviewId)),
  chooseForm: (interviewId: number, kind: FormKind) => request<FeedbackView>(`${base(interviewId)}/form`, "PUT", { kind }),
  decide: (interviewId: number, decision: Decision, remark: string) => request<FeedbackView>(`${base(interviewId)}/decision`, "POST", { decision, remark }),
  save: (interviewId: number, interviewer: string, body: FeedbackEdit) => request<FeedbackView>(base(interviewId), "PUT", { interviewer, ...body }),
  createLink: (interviewId: number, interviewer: string) =>
    request<{ path: string; expires: string; feedback: FeedbackView }>(`${base(interviewId)}/link`, "POST", { interviewer }),
  emailLink: (interviewId: number, interviewer: string) =>
    request<{ sent_to: string; sent_from: string; feedback: FeedbackView }>(`${base(interviewId)}/link/email`, "POST", { interviewer }),
  revokeLink: (interviewId: number, interviewer: string) => request<FeedbackView>(`${base(interviewId)}/link/revoke`, "POST", { interviewer }),
};

/** What an interviewer without a login sees through their personal link: no contact details, no one else's feedback. */
export type PublicFeedbackView = {
  interviewer: { name: string; role: string };
  candidate: { name: string };
  role: { title: string };
  interview: { round_name: string; starts_display: string; duration_minutes: number; duration_seconds: number };
  open: boolean; form: FeedbackForm | null; feedback: Feedback; submitted_at: string | null; expires: string | null; can_edit: boolean;
};

/** Calls made with the personal link: the token travels in a header, never a cookie, and scopes every call. */
export async function linkRequest<T>(token: string, method: "GET" | "PUT" = "GET", body?: unknown): Promise<T> {
  const headers = new Headers({ ...TUNNEL_HEADERS, "X-Feedback-Link": token, Accept: "application/json" });
  if (body !== undefined) headers.set("Content-Type", "application/json");
  const response = await fetch(`${API_URL}/interview-feedback`, {
    method, headers, credentials: "omit", cache: "no-store", referrerPolicy: "no-referrer",
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await response.json().catch(() => null);
  if (!response.ok || data === null) {
    throw new Error(typeof data?.detail === "string" ? data.detail : "The feedback form could not be loaded. Try again shortly.");
  }
  return data as T;
}

export const RECOMMENDATIONS: { value: Recommendation; label: string }[] = [
  { value: "strong_no", label: "Strong no" }, { value: "no", label: "No" }, { value: "yes", label: "Yes" }, { value: "strong_yes", label: "Strong yes" },
];

/** What a rating means for a competency, which has no answer levels of its own. */
/** Asked before unsaved ratings would be lost: leaving the page, or switching the form or interviewer. */
export const LEAVE = { title: "Leave without saving?", tone: "danger" as const, confirmLabel: "Leave without saving",
  message: "Your ratings and notes on this form aren't saved yet. Stay and click Save draft to keep them." };

export const COMPETENCY_LEVELS = ["Not shown", "Partly shown", "Shown well", "Strong, clear examples"];

export const emptyAnswer = (): Answer => ({ rating: null, skipped: false, heard: [], note: "" });
