import { Suspense } from "react";
import { notFound } from "next/navigation";
import { PageSkeleton } from "@/components/app-frame";
import { AdminVacancyDetail } from "@/components/admin-vacancy-detail";
import { adminGate } from "@/lib/admin-gate";

type Params = Promise<{ vacancyId: string }>;

async function Content({ params }: { params: Params }) {
  const { vacancyId } = await params;
  if (!/^[1-9]\d*$/.test(vacancyId) || !Number.isSafeInteger(Number(vacancyId))) notFound();
  const gate = await adminGate(`/admin/vacancies/${vacancyId}`);
  if ("panel" in gate) return gate.panel;
  return <AdminVacancyDetail user={gate.user} vacancyId={Number(vacancyId)} />;
}

export default function AdminVacancyPage({ params }: { params: Params }) {
  return <Suspense fallback={<PageSkeleton label="Loading vacancy…" />}><Content params={params} /></Suspense>;
}
