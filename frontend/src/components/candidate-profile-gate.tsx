"use client";
import { useEffect, useState, type SubmitEvent } from "react";
import { useRouter } from "next/navigation";
import { IdCard } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { FormMessage, SubmitButton } from "@/components/ui/form";
import { ProfileFields, profileFrom, validationMessage } from "@/components/profile-fields";
import { API_URL, type Identity } from "@/lib/api";

/** Asks a signed-in candidate for their name and contact number once, before they continue.
 *  Accounts created before these were required see it on their next visit; staff never do. */
export function CandidateProfileGate() {
  const router = useRouter();
  const [user, setUser] = useState<Identity | null>(null);
  const [pending, setPending] = useState(false), [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    fetch(`${API_URL}/auth/me`, { credentials: "include", cache: "no-store" })
      .then(response => response.ok ? response.json() as Promise<Identity> : null)
      .then(identity => { if (live && identity?.roles.includes("candidate") && identity.profile_complete === false) setUser(identity); })
      .catch(() => undefined);
    return () => { live = false; };
  }, []);

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    const data = new FormData(event.currentTarget);
    setPending(true); setError("");
    try {
      const csrf = await fetch(`${API_URL}/auth/csrf`, { credentials: "include", cache: "no-store" });
      if (!csrf.ok) throw new Error("Unable to verify your session. Please sign in again.");
      const response = await fetch(`${API_URL}/auth/profile`, {
        method: "PUT", credentials: "include", cache: "no-store",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": (await csrf.json()).csrf_token },
        body: JSON.stringify(profileFrom(data)),
      });
      if (!response.ok) throw new Error(await validationMessage(response, "Your details could not be saved. Please try again."));
      setUser(null);
      router.refresh();
    } catch (e) { setError(e instanceof Error ? e.message : "Your details could not be saved."); }
    finally { setPending(false); }
  }

  return <Dialog open={!!user} onClose={() => undefined} dismissible={false} icon={<IdCard />} title="Add your contact details"
    description="Hiring teams see your name and contact number with your applications. You only need to do this once.">
    {user && <form onSubmit={submit} className="space-y-5" aria-busy={pending}>
      <ProfileFields disabled={pending} initial={user} />
      <FormMessage message={error} />
      <SubmitButton pending={pending} pendingLabel="Saving…">Save and continue</SubmitButton>
    </form>}
  </Dialog>;
}
