import { Suspense } from "react";
import { PageSkeleton } from "@/components/app-frame";
import { AdminConsole, type Section } from "@/components/admin-console";
import { adminGate } from "@/lib/admin-gate";

type Search = Promise<{ section?: string }>;
const SECTIONS: Section[] = ["users", "vacancies", "applications", "candidates", "interview"];

async function ProtectedAdmin({ searchParams }: { searchParams: Search }) {
  const gate = await adminGate("/admin");
  if ("panel" in gate) return gate.panel;
  const { section } = await searchParams;
  return <AdminConsole user={gate.user} initialSection={SECTIONS.find(value => value === section)} />;
}

export default function AdminPage({ searchParams }: { searchParams: Search }) {
  return <Suspense fallback={<PageSkeleton variant="admin" label="Loading administration…" />}><ProtectedAdmin searchParams={searchParams} /></Suspense>;
}
