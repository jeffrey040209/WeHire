import { MessageCircle } from "lucide-react";
import type { ReactNode } from "react";
import { cn } from "@/components/ui/styles";

/** wa.me wants digits only, country code first: +60 11-0000 0000 -> 601100000000. A local 0 number is Malaysian. */
export function whatsappNumber(phone: string) {
  const digits = phone.replace(/\D/g, "");
  const international = phone.trim().startsWith("+") && !digits.startsWith("0") ? digits : digits.startsWith("0") ? `60${digits.slice(1)}` : digits;
  return international.length >= 8 && international.length <= 15 ? international : null;
}

/**
 * A contact number that opens a WhatsApp chat with that person (app on phones, WhatsApp Web or Desktop on computers),
 * without saving them as a contact first. Nothing is sent until the staff member clicks it.
 */
export function PhoneLink({ phone, icon = false, className, children }: { phone: string; icon?: boolean; className?: string; children?: ReactNode }) {
  const number = whatsappNumber(phone);
  if (!number) return <span className={cn("tabular-nums", className)}>{children ?? phone}</span>;
  return <a href={`https://wa.me/${number}`} target="_blank" rel="noopener noreferrer" title={`Chat with ${phone} on WhatsApp`}
    className={cn("group/phone inline-flex items-center gap-1.5 whitespace-nowrap rounded tabular-nums underline-offset-4 transition-colors hover:text-emerald-700 hover:underline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 dark:hover:text-emerald-300", className)}>
    {icon && <MessageCircle aria-hidden className="size-3.5 shrink-0 text-emerald-600 dark:text-emerald-400" />}
    {children ?? phone}<span className="sr-only"> (opens WhatsApp)</span>
  </a>;
}
