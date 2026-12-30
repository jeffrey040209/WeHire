import { adminRequest as request } from "@/lib/admin-api";
import { API_URL } from "@/lib/api";
import type { GoogleStatus } from "@/lib/interviews";

export type OfferStatus = "draft" | "sent" | "accepted" | "declined";
export type Signature = { name: string; title: string; phone: string };
export type OfferAttachment = { id: number; filename: string; media_type: string; size: string };

export type Offer = {
  id: number; application_id: number; status: OfferStatus; position: string;
  /** A decimal string such as "6500.00", or null until HR records it. */
  salary: string | null; salary_period: "month" | "year";
  start_date: string | null; start_date_display: string | null; reply_by: string | null; reply_by_display: string | null;
  reply_overdue: boolean; documents: string[]; guideline: string[]; password_hint: string; cc: string[];
  decline_reason: string | null; sent_at: string | null; sent_by: string | null; responded_at: string | null; responded_by: string | null;
  attachments: OfferAttachment[];
};

export type OfferInput = {
  position: string; salary: string | null; salary_period: "month" | "year"; start_date: string | null; reply_by: string | null;
  documents: string[]; guideline: string[]; password_hint: string; cc: string[]; signature: Signature;
};

export type OfferOverview = {
  offer: Offer | null;
  /** can_edit: the draft can be changed now; blocked says why not. can_respond: sent and waiting for the answer. */
  can_edit: boolean; blocked: string | null; can_respond: boolean;
  candidate: { name: string; email: string | null }; role: string; vacancy_id: number;
  defaults: { documents: string[]; guideline: string[]; password_hint: string; position: string; reply_by: string };
  signature: Signature; google: GoogleStatus;
};

export type OfferEmail = { to: string; cc: string[]; subject: string; html: string; text: string; compose_url: string; attachments: string[] };

export const OFFER_STATUS: Record<OfferStatus, string> = { draft: "Offer draft", sent: "Offer sent", accepted: "Offer accepted", declined: "Offer declined" };

async function csrf() {
  const response = await fetch(`${API_URL}/auth/csrf`, { credentials: "include", cache: "no-store" });
  if (response.status === 401) { window.location.replace("/sign-in"); throw new Error("Please sign in again."); }
  if (!response.ok) throw new Error("Unable to verify your session. Please try again.");
  return (await response.json()).csrf_token as string;
}

export const offerApi = {
  overview: (applicationId: number) => request<OfferOverview>(`/staff/applications/${applicationId}/offer`),
  save: (applicationId: number, body: OfferInput) => request<OfferOverview>(`/staff/applications/${applicationId}/offer`, "PUT", body),
  preview: (applicationId: number, body: OfferInput) =>
    request<{ to: string; cc: string[]; subject: string; html: string }>(`/staff/applications/${applicationId}/offer/preview`, "POST", body),
  email: (offerId: number) => request<OfferEmail>(`/staff/offers/${offerId}/email`),
  send: (offerId: number) => request<OfferOverview & { sent_to: string; sent_from: string }>(`/staff/offers/${offerId}/send`, "POST"),
  sent: (offerId: number) => request<OfferOverview>(`/staff/offers/${offerId}/sent`, "POST"),
  respond: (offerId: number, outcome: "accepted" | "declined", reason = "") =>
    request<OfferOverview>(`/staff/offers/${offerId}/response`, "POST", { outcome, reason }),
  removeAttachment: (offerId: number, attachmentId: number) => request<OfferOverview>(`/staff/offers/${offerId}/attachments/${attachmentId}`, "DELETE"),
  attachmentUrl: (offerId: number, attachmentId: number) => `${API_URL}/staff/offers/${offerId}/attachments/${attachmentId}`,
  async addAttachment(offerId: number, file: File) {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${API_URL}/staff/offers/${offerId}/attachments`, {
      method: "POST", body: form, credentials: "include", cache: "no-store", headers: { "X-CSRF-Token": await csrf() },
    });
    if (response.status === 401) { window.location.replace("/sign-in"); throw new Error("Your session has ended. Please sign in again."); }
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(typeof payload.detail === "string" ? payload.detail : `${file.name} could not be attached.`);
    }
    return await response.json() as OfferOverview;
  },
  /** Close the vacancy's intake once the role is filled; archiving stays a separate choice on the vacancy page. */
  closeIntake: (vacancyId: number) => request(`/staff/vacancies/${vacancyId}/intake`, "PUT", { closed: true }),
  archive: (vacancyId: number) => request(`/staff/vacancies/${vacancyId}/archive`, "POST"),
};

/** Salary as typed: digits with up to 2 decimals, commas ignored. null when blank; undefined when not a number. */
export function parseSalary(value: string): string | null | undefined {
  const text = value.replace(/[,\s]/g, "").replace(/^RM/i, "");
  if (!text) return null;
  return /^\d{1,10}(\.\d{1,2})?$/.test(text) ? text : undefined;
}

export function salaryLabel(offer: Pick<Offer, "salary" | "salary_period">) {
  if (offer.salary == null) return null;
  const amount = Number(offer.salary).toLocaleString("en-MY", { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  return `RM ${amount} / ${offer.salary_period}`;
}
