import { Suspense } from "react";
import { notFound } from "next/navigation";
import { LayoutDashboard, ShieldCheck } from "lucide-react";
import { AppHeader, PageSkeleton } from "@/components/app-frame";
import { CandidateProfilePage } from "@/components/candidate-profile";
import { UserMenu } from "@/components/user-menu";
import { adminGate } from "@/lib/admin-gate";

type Params = Promise<{ applicationId: string }>;

async function Content({ params }: { params: Params }) {
  const { applicationId } = await params;
  if (!/^[1-9]\d*$/.test(applicationId) || !Number.isSafeInteger(Number(applicationId))) notFound();
  const gate = await adminGate(`/admin/candidates/${applicationId}`);
  if ("panel" in gate) return gate.panel;
  return <div className="min-h-dvh text-slate-900">
    <AppHeader account={<UserMenu user={gate.user} />} nav={[
      { href: "/admin?section=candidates", label: "Administration", icon: <ShieldCheck />, current: true },
      { href: "/staff", label: "Staff workspace", icon: <LayoutDashboard /> },
    ]} />
    <main id="main" className="mx-auto w-full max-w-[84rem] px-4 pb-16 pt-6 sm:px-6 lg:px-10">
      <CandidateProfilePage id={Number(applicationId)} scope="admin" />
    </main>
  </div>;
}

export default function AdminCandidatePage({ params }: { params: Params }) {
  return <Suspense fallback={<PageSkeleton variant="admin" label="Loading the profile…" />}><Content params={params} /></Suspense>;
}
