import { CloudOff, ShieldQuestion } from "lucide-react";
import type { ReactNode } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { StatePanel } from "@/components/app-frame";
import type { Identity } from "@/lib/api";
import { SERVER_API_URL } from "@/lib/server-api";

/** Server-side administrator check shared by /admin routes: an identity, or a panel to render instead. */
export async function adminGate(retryHref: string): Promise<{ user: Identity } | { panel: ReactNode }> {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
  } catch {
    return { panel: <StatePanel icon={<CloudOff />} title="Administration unavailable" message="Administration is temporarily unavailable. Please try again shortly." retryHref={retryHref} /> };
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return { panel: <StatePanel icon={<ShieldQuestion />} title="Verification failed" message="Unable to verify administrator access." retryHref={retryHref} /> };
  const user: Identity = await response.json();
  if (!user.is_admin || !user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");
  return { user };
}
