import { useId } from "react";
import { cn } from "@/components/ui/styles";

/** Solid scalloped verification seal in the brand purple with a white tick. Decorative: pair with text. */
export function VerifiedBadge({ className = "size-5" }: { className?: string }) {
  const fill = useId();
  return (
    <svg aria-hidden viewBox="0 0 24 24" className={cn("shrink-0", className)}>
      <defs>
        <linearGradient id={fill} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#a78bfa" />
          <stop offset="0.55" stopColor="#7c3aed" />
          <stop offset="1" stopColor="#5b21b6" />
        </linearGradient>
      </defs>
      <polygon
        points="12.00,1.00 14.36,3.21 17.50,2.47 18.43,5.57 21.53,6.50 20.79,9.64 23.00,12.00 20.79,14.36 21.53,17.50 18.43,18.43 17.50,21.53 14.36,20.79 12.00,23.00 9.64,20.79 6.50,21.53 5.57,18.43 2.47,17.50 3.21,14.36 1.00,12.00 3.21,9.64 2.47,6.50 5.57,5.57 6.50,2.47 9.64,3.21"
        fill={`url(#${fill})`}
        stroke={`url(#${fill})`}
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
      <path d="m7.6 12.3 2.9 2.9 5.9-6.2" fill="none" stroke="white" strokeWidth="2.3" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
