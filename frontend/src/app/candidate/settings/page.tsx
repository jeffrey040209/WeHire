import { Suspense } from "react";
import { cookies } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import { ArrowLeft, CloudOff } from "lucide-react";
import { AccountSettings } from "@/components/account-settings";
import { AppHeader, PageSkeleton, StatePanel } from "@/components/app-frame";
import { buttonClass } from "@/components/ui/styles";
import { UserMenu } from "@/components/user-menu";
import { SERVER_API_URL } from "@/lib/server-api";
import type { Identity } from "@/lib/api";

const path = "/candidate/settings";

async function Content() {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) redirect("/sign-in");
  const unavailable = <StatePanel theme="candidate" icon={<CloudOff />} title="Settings unavailable" message="Please try again shortly." retryHref={path} />;
  const response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" }).catch(() => null);
  if (!response) return unavailable;
  if (response.status === 401) redirect("/sign-in");
  if (!response.ok) return unavailable;
  const user: Identity = await response.json();
  if (user.roles.length !== 1 || user.roles[0] !== "candidate") redirect(user.roles.some(role => ["hr", "hiring_manager"].includes(role)) ? "/staff/settings" : "/access-denied");

  return <div data-theme="candidate" className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={user} />} />
    <main id="main" className="mx-auto max-w-6xl px-4 pb-16 pt-8 sm:px-6 sm:pt-10">
      <Link href="/candidate" className={buttonClass({ variant: "ghost", size: "sm" })}><ArrowLeft aria-hidden />Home</Link>
      <h1 className="mt-5 text-3xl font-semibold tracking-tight sm:text-4xl">Settings</h1>
      <p className="mt-2 text-sm text-slate-500">Your profile, password, appearance and personal data.</p>
      <AccountSettings user={user} />
    </main>
  </div>;
}

export default function CandidateSettingsPage() {
  return <Suspense fallback={<PageSkeleton theme="candidate" label="Loading settings…" />}><Content /></Suspense>;
}
