import { Suspense } from "react";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { CloudOff } from "lucide-react";
import { PageSkeleton, StatePanel } from "@/components/app-frame";
import { DocumentLibrary } from "@/components/document-library";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";


async function Content() {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  let response: Response;
  try {
    response = await fetch(`${SERVER_API_URL}/auth/me`, {
      headers: { Cookie: `wehire_session=${token}` }, cache: "no-store",
    });
  } catch {
    return <StatePanel icon={<CloudOff />} title="Document library unavailable" message="Please try again shortly." retryHref="/staff/documents" />;
  }
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return <StatePanel icon={<CloudOff />} title="Unable to verify access" message="Please try again." retryHref="/staff/documents" />;
  const user: Identity = await response.json();
  if (!user.roles.some(role => ["hr", "hiring_manager"].includes(role))) redirect("/access-denied");
  return <DocumentLibrary user={user} />;
}
export default function StaffDocumentsPage() {
  return <Suspense fallback={<PageSkeleton label="Loading document library…" />}><Content /></Suspense>;
}
