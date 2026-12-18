"use client";

import { LogOut } from "lucide-react";
import { useState } from "react";
import { Spinner } from "@/components/ui/feedback";
import { buttonClass, cn } from "@/components/ui/styles";
import { API_URL } from "@/lib/api";

export function SignOut({ variant = "secondary", block = false, className }: { variant?: "secondary" | "ghost" | "menu" | "icon"; block?: boolean; className?: string }) {
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");

  async function signOut() {
    setPending(true);
    setError("");
    try {
      const csrf = await fetch(`${API_URL}/auth/csrf`, { credentials: "include", cache: "no-store" });
      if (csrf.status === 401) {
        window.location.replace("/sign-in");
        return;
      }
      if (!csrf.ok) throw new Error();
      const { csrf_token } = await csrf.json();
      const response = await fetch(`${API_URL}/auth/logout`, {
        method: "POST", credentials: "include", headers: { "X-CSRF-Token": csrf_token },
      });
      if (!response.ok) throw new Error();
      window.location.replace("/sign-in");
    } catch {
      setError("Could not sign out. Please try again.");
      setPending(false);
    }
  }

  // Icon only (e.g. the admin rail): the name is the accessible label and a tooltip; failure shows in the tooltip slot.
  if (variant === "icon") return <div className={cn("group relative", className)}>
    <button type="button" onClick={signOut} disabled={pending} aria-busy={pending} aria-label={pending ? "Signing out" : "Sign out"}
      className="grid size-11 place-items-center rounded-2xl text-slate-500 transition hover:bg-red-50 hover:text-red-600 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:opacity-50 dark:hover:bg-red-500/15 dark:hover:text-red-300 [&_svg]:size-[18px]">
      {pending ? <Spinner /> : <LogOut aria-hidden />}
    </button>
    <span role={error ? "alert" : undefined} className={cn("pointer-events-none absolute left-full top-1/2 z-50 ml-3 -translate-y-1/2 whitespace-nowrap rounded-lg px-2.5 py-1.5 text-xs font-medium shadow-lg transition",
      error ? "bg-red-600 text-white opacity-100" : "bg-[#1c171d] text-white opacity-0 group-hover:opacity-100 group-has-[:focus-visible]:opacity-100 dark:bg-white dark:text-[#1c171d]")}>{error || "Sign out"}</span>
  </div>;

  const style = variant === "menu"
    ? "flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-medium text-slate-700 transition hover:bg-red-50 hover:text-red-700 disabled:opacity-50 [&_svg]:size-4"
    : buttonClass({ variant, className: cn(block && "w-full") });

  return <div className={cn("flex flex-col gap-2", variant === "menu" || block ? "items-stretch" : "items-end", className)}>
    <button type="button" onClick={signOut} disabled={pending} aria-busy={pending} className={style}>
      {pending ? <Spinner /> : <LogOut aria-hidden />}
      {pending ? "Signing out…" : "Sign out"}
    </button>
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
  </div>;
}
