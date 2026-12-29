import type { ReactNode } from "react";
import { NotificationBell } from "@/components/notification-bell";
import { PageEnter } from "@/components/staff-shell";
import { cn } from "@/components/ui/styles";
import { TodayStamp } from "@/components/ui/today-stamp";

/**
 * A staff page's body inside the workspace shell (the /staff layout keeps the sidebar); it mounts fresh and fades in
 * on each visit. From lg, today's date, the
 * clock and the bell sit at the top right: on the title's line for pages that open with a big title (they use pt-8
 * and the same 120rem column), or in a row of their own above pages that open with a back link instead.
 */
export function StaffFrame({ className, stamp = "row", children }: {
  className?: string;
  /** Use false when the page places StaffDateAndBell in its own header. */
  stamp?: "inline" | "row" | false; children: ReactNode;
}) {
  return <PageEnter><div className={cn("min-w-0", className)}>
    {stamp === "inline"
      ? <div className="relative hidden lg:block print:hidden"><div className="absolute inset-x-0 top-0 z-30 mx-auto flex max-w-[120rem] justify-end px-10 pt-8"><StaffDateAndBell /></div></div>
      : stamp === "row" && <div className="hidden justify-end px-10 pt-5 lg:flex print:hidden"><StaffDateAndBell /></div>}
    {children}
  </div></PageEnter>;
}

export function StaffDateAndBell() {
  return <div className="flex h-10 items-center gap-4">
    <TodayStamp clock="always" />
    <span aria-hidden className="h-7 w-px bg-slate-200 dark:bg-white/10" />
    <NotificationBell />
  </div>;
}
