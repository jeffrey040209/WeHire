import { adminRequest as request } from "@/lib/admin-api";

export type Interviewer = { name: string; role: string; email?: string | null };
export type Signature = { name: string; title: string; phone: string };
export type InterviewState = "draft" | "update_pending" | "documents_pending" | "documents_overdue" | "ready" | "held" | "cancel_pending" | "cancelled";
export type EmailKind = "invite" | "reschedule" | "cancel";

export type Interview = {
  id: number; application_id: number; vacancy_id: number; round_name: string;
  starts_at: string; starts_local: string; starts_display: string; duration_minutes: number; duration_seconds?: number;
  mode: "online" | "in_person"; meeting_link: string | null; location: string | null; interviewers: Interviewer[];
  documents: string[]; documents_due: string | null; documents_due_display: string | null;
  additional_info: string; preparation: string[]; agenda: string[];
  status: "scheduled" | "cancelled"; pending_email: EmailKind | null; state: InterviewState;
  invite_sent_at: string | null; documents_received_at: string | null; cancelled_at: string | null; created_at: string;
  calendar: { linked: boolean; mine: boolean; owner: string | null }; gmail_draft: boolean;
};

export type GoogleStatus = { configured: boolean; connected: boolean; email: string | null; gmail: boolean; calendar: boolean };
export type StaffOption = { user_id: number; name: string; email: string; role: string };
export type Defaults = { documents: string[]; additional_info: string; preparation: string[]; agenda: string[]; rounds: string[]; duration_minutes: number };

export type InterviewOverview = {
  items: Interview[]; decision: string | null; can_schedule: boolean; role: string;
  candidate: { name: string; email: string | null; phone: string | null };
  defaults: Defaults;
  /** Documents the candidate already sent for an earlier round; a new round's defaults leave them out. */
  received_documents: string[];
  staff: StaffOption[]; signature: Signature; google: GoogleStatus;
};

export type InterviewInput = {
  round_name: string; starts_at: string; duration_seconds: number; mode: "online" | "in_person";
  meeting_link: string; location: string; interviewers: Interviewer[]; documents: string[]; documents_due: string | null;
  additional_info: string; preparation: string[]; agenda: string[]; signature: Signature; calendar: boolean;
};

/** Older responses and local fixtures only have minutes. Use the exact duration when provided. */
export function interviewSeconds(interview: { duration_minutes: number; duration_seconds?: number }) {
  return interview.duration_seconds ?? interview.duration_minutes * 60;
}

export function formatInterviewDuration(seconds: number) {
  return seconds < 60 ? `${seconds} sec` : `${seconds / 60} min`;
}

export type Saved = { interview: Interview; warning?: string | null };
export type EmailContent = { kind: EmailKind; to: string; subject: string; html: string; text: string; compose_url: string };

/** Badge text and tone for each state; the wording matches the steps HR follows. */
export const stateLabels: Record<InterviewState, { label: string; tone: "brand" | "warning" | "success" | "neutral" | "danger" }> = {
  draft: { label: "Invite not sent", tone: "brand" },
  update_pending: { label: "Updated time not sent", tone: "warning" },
  documents_pending: { label: "Documents pending", tone: "warning" },
  documents_overdue: { label: "Documents overdue", tone: "danger" },
  ready: { label: "Ready for interview", tone: "success" },
  held: { label: "Interview held", tone: "neutral" },
  cancel_pending: { label: "Cancellation not sent", tone: "warning" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

/** Day, month and weekday of the interview's wall-clock time ("2026-12-23T10:00"), for the date stub. */
export function stubParts(local: string) {
  const [y, m, d, h, min] = local.split(/[-T:]/).map(Number);
  const date = new Date(y, m - 1, d, h, min);
  return { month: date.toLocaleDateString("en-US", { month: "short" }).toUpperCase(), year: y, day: d,
    weekday: date.toLocaleDateString("en-US", { weekday: "long" }), time: date.toLocaleTimeString("en-US", { hour: "2-digit", minute: "2-digit" }) };
}

export const emailLabels: Record<EmailKind, string> = { invite: "invitation", reschedule: "updated time", cancel: "cancellation" };

export type PrepQuestion = { question: string; look_for: string; source: "ai" | "staff" };
export type PrepGap = {
  criterion_id: number; name: string; description: string; rating: number; significance: string | null;
  why: string; quotes: string[]; questions: PrepQuestion[];
};
export type PrepConfirm = { kind: "cgpa" | "experience" | "eligibility" | "contradiction" | "criterion"; state: string; title: string; required: string; found: string; question: string; note: string };
export type PrepSheet = {
  interview: Interview;
  candidate: { name: string; application_id: number };
  role: { title: string; level: string };
  glance: { score: number | null; category: string | null; relevant_years: number | null; field_years: number | null;
    iq: { iq: number | null; percentile: number | null } | null; disc: string | null };
  gaps: PrepGap[];
  strengths: { criterion_id: number; name: string; rating: number; quote: string }[];
  confirm: PrepConfirm[];
  /** From the technical question bank once it has questions (with answer and answer_levels), else the vacancy's saved questions. */
  role_questions: { question: string; topic: string; level: string; purpose: string; look_for: string[]; answer?: string; solution?: string; answer_levels?: string[]; follow_ups?: string[] }[];
  disc: { alignment: string | null; considerations: string[]; questions: string[] } | null;
  questions: { available: boolean; job: { id: number; status: string; failure_reason: string | null } | null;
    generated_at: string | null; edited_at: string | null; outdated: boolean };
  can_edit: boolean;
};
export type PrepEdit = { gaps: { criterion_id: number; questions: PrepQuestion[] }[] };

export const prepApi = {
  get: (id: number) => request<PrepSheet>(`/staff/interviews/${id}/prep`),
  generate: (id: number) => request<PrepSheet>(`/staff/interviews/${id}/prep/questions`, "POST"),
  save: (id: number, body: PrepEdit) => request<PrepSheet>(`/staff/interviews/${id}/prep/questions`, "PUT", body),
};

export const interviewApi = {
  overview: (applicationId: number) => request<InterviewOverview>(`/staff/applications/${applicationId}/interviews`),
  schedule: (applicationId: number, body: InterviewInput) => request<Saved>(`/staff/applications/${applicationId}/interviews`, "POST", body),
  preview: (applicationId: number, body: InterviewInput & { kind: "invite" | "reschedule" }) =>
    request<{ to: string; subject: string; html: string }>(`/staff/applications/${applicationId}/interviews/preview`, "POST", body),
  update: (id: number, body: InterviewInput) => request<Saved>(`/staff/interviews/${id}`, "PUT", body),
  email: (id: number) => request<EmailContent>(`/staff/interviews/${id}/email`),
  draft: (id: number) => request<{ url: string; interview: Interview }>(`/staff/interviews/${id}/gmail-draft`, "POST", {}),
  send: (id: number, kind: EmailKind) => request<{ interview: Interview; sent_to: string; sent_from: string }>(`/staff/interviews/${id}/send`, "POST", { kind }),
  sent: (id: number) => request<Saved>(`/staff/interviews/${id}/sent`, "POST"),
  documents: (id: number, received: boolean) => request<Saved>(`/staff/interviews/${id}/documents`, "POST", { received }),
  cancel: (id: number, notify: boolean) => request<Saved>(`/staff/interviews/${id}/cancel`, "POST", { notify }),
  connectGoogle: async (returnTo: string) => {
    const { url } = await request<{ url: string }>(`/staff/google/connect?return_to=${encodeURIComponent(returnTo)}`, "POST");
    window.location.assign(url);
  },
  disconnectGoogle: () => request<GoogleStatus>("/staff/google/disconnect", "POST"),
};

/** Copy the email with its formatting (table, bold, logo) so it pastes into Gmail as designed; plain text elsewhere. */
export async function copyFormatted(email: Pick<EmailContent, "html" | "text">) {
  if (typeof ClipboardItem !== "undefined" && navigator.clipboard?.write) {
    await navigator.clipboard.write([new ClipboardItem({
      "text/html": new Blob([email.html], { type: "text/html" }),
      "text/plain": new Blob([email.text], { type: "text/plain" }),
    })]);
    return;
  }
  await navigator.clipboard.writeText(email.text);
}

/** The current page, so connecting Google brings HR back where they started. */
export function currentPath() {
  return `${window.location.pathname}${window.location.search}`.replace(/([?&])google=[^&]*&?/, "$1").replace(/[?&]$/, "");
}
