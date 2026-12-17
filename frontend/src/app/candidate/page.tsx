import { CloudOff } from "lucide-react";
import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { PageSkeleton, StatePanel } from "@/components/app-frame";
import { CandidateHome, HOME_PREVIEW, type CandidateApplication, type CandidateOpening } from "@/components/candidate-home";
import type { Identity } from "@/lib/api";
import { SERVER_API_URL } from "@/lib/server-api";

async function CandidateAccount() {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  const options = { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" } as const;
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, options);
  } catch { return <StatePanel theme="candidate" icon={<CloudOff />} title="Account unavailable" message="Your account is temporarily unavailable. Please try again shortly." retryHref="/candidate" />; }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel theme="candidate" icon={<CloudOff />} title="Account unavailable" message="Unable to verify your account. Please try again." retryHref="/candidate" />;
  const user: Identity = await response.json();
  if (user.roles.length !== 1 || user.roles[0] !== "candidate") redirect("/access-denied");

  // The previews are optional: an unavailable list is passed as null and shown as such.
  const load = async <T,>(path: string): Promise<T | null> => {
    const result = await fetch(`${SERVER_API_URL}${path}`, options).catch(() => null);
    if (result?.status === 401) redirect("/sign-in");
    return result?.ok ? result.json() as Promise<T> : null;
  };
  const [contexts, listing] = await Promise.all([
    load<{ items: CandidateApplication[] }>("/candidate/resume-contexts"),
    load<{ items: CandidateOpening[]; total: number }>(`/candidate/vacancies?limit=${HOME_PREVIEW}&offset=0`),
  ]);
  const applications = contexts?.items.sort((a, b) => (b.applied_at ?? "").localeCompare(a.applied_at ?? "") || b.application_id - a.application_id) ?? null;
  return <CandidateHome user={user} applications={applications} listing={listing} />;
}

export default function CandidatePage() {
  return <Suspense fallback={<PageSkeleton theme="candidate" label="Loading your account…" />}><CandidateAccount /></Suspense>;
}
