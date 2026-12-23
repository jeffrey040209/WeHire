import { BriefcaseBusiness, CalendarClock, Contact, FileSearch, LayoutDashboard, ShieldCheck } from "lucide-react";

type Section = "workspace" | "vacancies" | "applications" | "candidates" | "interviews";

/** The staff top bar, in one place so every page shows the same icons. */
export function staffNav(current: Section | null, isAdmin: boolean) {
  return [
    { href: "/staff", label: "Workspace", icon: <LayoutDashboard />, current: current === "workspace" },
    { href: "/staff/vacancies", label: "Vacancies", icon: <BriefcaseBusiness />, current: current === "vacancies" },
    { href: "/staff/resumes", label: "Applications", icon: <FileSearch />, current: current === "applications" },
    { href: "/staff/candidates", label: "Candidates", icon: <Contact />, current: current === "candidates" },
    { href: "/staff/interviews", label: "Interviews", icon: <CalendarClock />, current: current === "interviews" },
    ...(isAdmin ? [{ href: "/admin", label: "Administration", icon: <ShieldCheck /> }] : []),
  ];
}
