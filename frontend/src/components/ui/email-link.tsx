import { cn } from "@/components/ui/styles";

/** Gmail search for every conversation with one address, sent or received. The company sends from Gmail;
 *  staff can start a new message from there with Compose. */
export const gmailConversations = (email: string) => `https://mail.google.com/mail/#search/${encodeURIComponent(`from:${email} OR to:${email}`)}`;

/** An email address that opens the staff member's Gmail, filtered to past emails with that person, in a new tab. */
export function EmailLink({ email, className, children }: { email: string; className?: string; children?: React.ReactNode }) {
  return <a href={gmailConversations(email)} target="_blank" rel="noopener noreferrer" title={`View emails with ${email} in Gmail`} className={cn("rounded underline-offset-4 transition-colors hover:text-brand-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:hover:text-[#ddd3ff]", className)}>{children ?? email}<span className="sr-only"> (opens past emails in Gmail)</span></a>;
}
