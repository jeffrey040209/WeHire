import { Suspense, cache } from "react";
import type { Metadata } from "next";
import { cookies } from "next/headers";
import { MobileAccount, SideAccount, StaffShell } from "@/components/staff-shell";
import { Skeleton } from "@/components/ui/feedback";
import type { Identity } from "@/lib/api";
import { SERVER_API_URL } from "@/lib/server-api";

export const metadata: Metadata = { title: "Staff workspace" };

/** The signed-in staff member for the shell's account card; pages check access and redirect on their own. */
const identity = cache(async (): Promise<Identity | null> => {
  const token = (await cookies()).get("wehire_session")?.value;
  if (!token) return null;
  try {
    const response = await fetch(`${SERVER_API_URL}/auth/me`, { headers: { Cookie: `wehire_session=${token}` }, cache: "no-store" });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
});

async function Account({ mobile = false }: { mobile?: boolean }) {
  const user = await identity();
  if (!user) return null;
  return mobile ? <MobileAccount user={user} /> : <SideAccount user={user} />;
}

/** The sidebar stays mounted across staff pages; only the page beside it changes. */
export default function Layout({ children }: LayoutProps<"/staff">) {
  return <StaffShell
    account={<Suspense fallback={<Skeleton className="h-[3.6rem] rounded-2xl" />}><Account /></Suspense>}
    mobileAccount={<Suspense fallback={<Skeleton className="size-10 rounded-full" />}><Account mobile /></Suspense>}>
    {children}
  </StaffShell>;
}
