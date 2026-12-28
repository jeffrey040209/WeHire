import { Suspense } from "react";
import { PageSkeleton } from "@/components/app-frame";
import { StaffDashboardPage } from "@/components/staff-dashboard-page";

export default function StaffPage() {
  return <Suspense fallback={<PageSkeleton label="Loading your workspace…" variant="staff" />}><StaffDashboardPage view="home" /></Suspense>;
}
