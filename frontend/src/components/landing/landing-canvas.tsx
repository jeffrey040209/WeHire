"use client";

import { useEffect, useRef } from "react";
import type { RefObject } from "react";
import { createLandingScene, LABELS } from "@/components/landing/landing-scene";

/** The WebGL layer behind the landing copy. Renders nothing visible if WebGL is unavailable. */
export default function LandingCanvas({ scroller, still }: { scroller: RefObject<HTMLElement | null>; still: boolean }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const labels = useRef<HTMLDivElement[]>([]);

  useEffect(() => {
    if (!canvas.current) return;
    let landing: ReturnType<typeof createLandingScene> | null = null;
    try {
      landing = createLandingScene(canvas.current, {
        still,
        labels: labels.current,
        progress: () => {
          const element = scroller.current;
          return element ? element.scrollTop / Math.max(1, element.clientHeight) : 0;
        },
      });
    } catch {
      canvas.current.style.display = "none";
    }
    return () => landing?.dispose();
  }, [scroller, still]);

  return <div aria-hidden className="pointer-events-none fixed inset-0">
    <canvas ref={canvas} className="block size-full" />
    {/* Keeps the copy legible where it overlaps the 3D layer; the labels sit above it. */}
    <div className="absolute inset-0 bg-[linear-gradient(0deg,rgb(13_8_32/0.92)_0%,rgb(13_8_32/0.55)_34%,transparent_60%)] lg:bg-[linear-gradient(90deg,rgb(13_8_32/0.82)_0%,rgb(13_8_32/0.45)_36%,transparent_58%)]" />
    {LABELS.map((label, index) => <div key={`${label.scene}-${label.title}`} ref={element => { if (element) labels.current[index] = element; }}
      className="absolute left-0 top-0 whitespace-nowrap text-center opacity-0 will-change-transform">
      <span className="block text-[0.8rem] font-medium text-white/85">{label.title}</span>
      <span className="block text-[0.72rem] tabular-nums text-[#c4b5fd]">{label.detail}</span>
    </div>)}
  </div>;
}
