import { adminRequest as request } from "@/lib/admin-api";
import { API_URL, type Identity } from "@/lib/api";

/** Settings API: the signed-in person's own profile, photo, password, devices, notifications and privacy. */

export type ProfileInput = { first_name: string; last_name: string; phone: string; job_title?: string; department?: string };
export type SessionItem = { id: number; device: string; signed_in_at: string; current: boolean };
export type NotificationKind = "application" | "interview" | "feedback" | "decision";

export const NOTIFICATION_KINDS: { kind: NotificationKind; label: string; detail: string }[] = [
  { kind: "application", label: "New applications", detail: "A candidate applies through the portal to a vacancy you're assigned to." },
  { kind: "interview", label: "Interview reminders", detail: "An interview you organised or sit on starts within the next day." },
  { kind: "feedback", label: "Panel feedback submitted", detail: "A colleague on the panel submits their interview feedback." },
  { kind: "decision", label: "Decisions on your vacancies", detail: "A colleague shortlists, holds or rejects a candidate." },
];

async function csrf() {
  const response = await fetch(`${API_URL}/auth/csrf`, { credentials: "include", cache: "no-store" });
  if (response.status === 401) { window.location.replace("/sign-in"); throw new Error("Please sign in again."); }
  if (!response.ok) throw new Error("Unable to verify your session. Please try again.");
  return (await response.json()).csrf_token as string;
}

export const accountApi = {
  saveProfile: (body: ProfileInput) => request<Identity>("/auth/profile", "PUT", body),
  async uploadPhoto(file: File) {
    const form = new FormData();
    form.append("file", file);
    const response = await fetch(`${API_URL}/auth/photo`, {
      method: "PUT", body: form, credentials: "include", cache: "no-store", headers: { "X-CSRF-Token": await csrf() },
    });
    if (response.status === 401) { window.location.replace("/sign-in"); throw new Error("Your session has ended. Please sign in again."); }
    if (response.status === 413) throw new Error("Choose an image under 5 MB.");
    if (!response.ok) {
      const payload = await response.json().catch(() => ({}));
      throw new Error(typeof payload.detail === "string" ? payload.detail : "The photo could not be uploaded.");
    }
    return (await response.json() as { photo: number | null }).photo;
  },
  removePhoto: () => request<{ photo: null }>("/auth/photo", "DELETE"),
  changePassword: (current_password: string, password: string) =>
    request<{ signed_out: number }>("/auth/password", "POST", { current_password, password }),
  sessions: () => request<{ items: SessionItem[] }>("/auth/sessions"),
  endSession: (id: number) => request<void>(`/auth/sessions/${id}`, "DELETE"),
  endOtherSessions: () => request<{ signed_out: number }>("/auth/sessions/sign-out-others", "POST"),
  notificationChoices: () => request<{ muted: NotificationKind[] }>("/staff/notifications/preferences"),
  saveNotificationChoices: (muted: NotificationKind[]) => request<{ muted: NotificationKind[] }>("/staff/notifications/preferences", "PUT", { muted }),
  exportUrl: `${API_URL}/auth/export`,
  close: (password: string) => request<void>("/auth/close", "POST", { password }),
};
