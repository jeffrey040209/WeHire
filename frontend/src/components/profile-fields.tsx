"use client";
import { Phone, UserRound } from "lucide-react";
import { TextField } from "@/components/ui/form";

/** First name, last name and contact number: used by candidate sign-up and the profile prompt. */
export function ProfileFields({ disabled, initial }: { disabled?: boolean; initial?: { first_name?: string | null; last_name?: string | null; phone?: string | null } }) {
  return <>
    <div className="grid gap-5 sm:grid-cols-2">
      <TextField name="first_name" label="First name" icon={<UserRound />} required maxLength={80} autoComplete="given-name" placeholder="Mira Demo" defaultValue={initial?.first_name ?? ""} disabled={disabled} />
      <TextField name="last_name" label="Last name" required maxLength={80} autoComplete="family-name" placeholder="Example" defaultValue={initial?.last_name ?? ""} disabled={disabled} />
    </div>
    <TextField name="phone" type="tel" label="Contact number" icon={<Phone />} required maxLength={32} autoComplete="tel" inputMode="tel"
      pattern="[\(]?[+]?[0-9\(][0-9 \(\)\-]{5,}" title="Digits with an optional + country code, for example +60 12-000 0000"
      placeholder="+60 12-000 0000" defaultValue={initial?.phone ?? ""} disabled={disabled}
      hint="Hiring teams use this to contact you about your applications." />
  </>;
}

/** The profile values from a submitted form. */
export function profileFrom(data: FormData) {
  return { first_name: String(data.get("first_name") ?? ""), last_name: String(data.get("last_name") ?? ""), phone: String(data.get("phone") ?? "") };
}

/** First readable message from a FastAPI validation response, without pydantic's "Value error," prefix. */
export async function validationMessage(response: Response, fallback: string) {
  const payload = await response.json().catch(() => ({}));
  if (typeof payload.detail === "string") return payload.detail;
  const first = Array.isArray(payload.detail) ? payload.detail[0] : null;
  return typeof first?.msg === "string" ? first.msg.replace(/^Value error,\s*/, "") : fallback;
}
