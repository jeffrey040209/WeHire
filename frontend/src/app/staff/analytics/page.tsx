import type { Metadata } from "next";
import { Suspense } from "react";
import { PageSkeleton } from "@/components/app-frame";
import { StaffDashboardPage } from "@/components/staff-dashboard-page";

export const metadata: Metadata = { title: "Analytics" };

export default function StaffAnalyticsPage() {
  return <Suspense fallback={<PageSkeleton label="Loading analytics…" variant="staff" />}><StaffDashboardPage view="analytics" /></Suspense>;
}
