import type { Identity } from "@/lib/api";
/** "Jeffrey" from the profile name, else from the email ("alex.example@example.com" becomes "Alex"). */
export function displayName(user: Identity) {
  const named = [user.first_name, user.last_name].filter(Boolean).join(" ") || user.name;
  if (named) return named;
  const part = user.email.split("@")[0].split(/[._+-]/)[0] || user.email.split("@")[0];
  return part.charAt(0).toUpperCase() + part.slice(1);
}
