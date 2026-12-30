import { BookOpenText, BriefcaseBusiness, CalendarClock, ChartColumn, Contact, Cpu, FileSearch, FileUp, House, ListChecks, ShieldUser, SquareKanban, type LucideIcon } from "lucide-react";

export type Section = "workspace" | "vacancies" | "upload" | "applications" | "pipeline" | "candidates" | "interviews" | "questions" | "knowledge" | "analytics" | "models";
export type StaffLink = { href: string; label: string; icon: LucideIcon; current: boolean };
export type StaffGroup = { name: string | null; items: StaffLink[] };

/** The staff sidebar's sections, in one place so every page shows the same tabs and icons. */
export function staffGroups(current: Section | null): StaffGroup[] {
  const link = (section: Section, href: string, label: string, icon: LucideIcon): StaffLink => ({ href, label, icon, current: current === section });
  return [
    { name: null, items: [link("workspace", "/staff", "Home", House)] },
    { name: "Hiring", items: [link("vacancies", "/staff/vacancies", "Vacancies", BriefcaseBusiness),
      link("upload", "/staff/cv-upload", "CV Upload", FileUp), link("applications", "/staff/resumes", "Applications", FileSearch),
      link("pipeline", "/staff/pipeline", "Pipeline", SquareKanban), link("candidates", "/staff/candidates", "Candidates", Contact)] },
    { name: "Interviews", items: [link("interviews", "/staff/interviews", "Interviews", CalendarClock),
      link("questions", "/staff/question-bank", "Question Bank", ListChecks)] },
    { name: "Resources", items: [link("knowledge", "/staff/knowledge", "Knowledge Base", BookOpenText)] },
    { name: "Tools", items: [link("analytics", "/staff/analytics", "Analytics", ChartColumn), link("models", "/staff/models", "Models", Cpu)] },
  ];
}

/** The sidebar section a staff path belongs to, so the shell can mark the open tab from the address bar. */
export function sectionFor(pathname: string): Section | null {
  if (pathname === "/staff") return "workspace";
  const segment = pathname.split("/")[2];
  const sections: Record<string, Section> = { vacancies: "vacancies", "cv-upload": "upload", resumes: "applications", pipeline: "pipeline", candidates: "candidates",
    interviews: "interviews", "question-bank": "questions", knowledge: "knowledge", analytics: "analytics", models: "models" };
  return sections[segment] ?? null;
}

/** Administration, shown to admins at the foot of the sidebar; it opens the separate admin console. */
export const ADMIN_LINK = { href: "/admin", label: "Administration", icon: ShieldUser } as const;
