"use client";
import { useCallback, useState } from "react";
import { cn } from "@/components/ui/styles";
import { Avatar } from "@/components/user-menu";
import { API_URL } from "@/lib/api";

type Props = { applicationId: number; email: string; scope?: "staff" | "admin"; size?: "sm" | "md" | "lg" | "xl"; className?: string };

/**
 * The candidate's photo from their resume (found by local face detection, never sent anywhere), over the letter avatar.
 * The letter shows until the photo loads, and stays if the resume has none.
 */
export function CandidatePhoto(props: Props) {
  const src = `${API_URL}/${props.scope ?? "staff"}/applications/${props.applicationId}/photo`;
  return <Photo key={src} src={src} {...props} />;
}

function Photo({ src, email, size = "md", className }: Props & { src: string }) {
  const [state, setState] = useState<"loading" | "shown" | "none">("loading");
  // A server-rendered img can finish before React hydrates and misses onLoad/onError, so check it on mount.
  const settled = useCallback((img: HTMLImageElement | null) => {
    if (img?.complete) setState(img.naturalWidth > 0 ? "shown" : "none");
  }, []);
  return <span className={cn("relative inline-grid shrink-0 rounded-full", className)}>
    <Avatar email={email} size={size} className="ring-0" />
    {state !== "none" && (
      // A plain img: the photo is a private, cookie-authenticated API response that next/image cannot proxy.
      // eslint-disable-next-line @next/next/no-img-element
      <img ref={settled} src={src} alt="" aria-hidden decoding="async" loading="lazy" draggable={false}
        onLoad={() => setState("shown")} onError={() => setState("none")}
        className={cn("absolute inset-0 size-full rounded-full object-cover outline-1 -outline-offset-1 outline-black/10 transition-opacity duration-300 dark:outline-white/15",
          state === "shown" ? "opacity-100" : "opacity-0")} />
    )}
  </span>;
}
