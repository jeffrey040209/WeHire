"use client";

import { useEffect, useRef } from "react";
import type { RefObject } from "react";
import { createLandingScene, MILESTONES } from "@/components/landing/landing-scene";
import { cn } from "@/components/ui/styles";

type Props = {
  scroller: RefObject<HTMLElement | null>;
  still: boolean;
  onSelect: (stop: number) => void;
  /** The camera arrived at a stop, or left one (null). */
  onStop: (stop: number | null) => void;
};

/** The WebGL road behind the landing copy. Renders nothing visible if WebGL is unavailable. */
export default function LandingCanvas({ scroller, still, onSelect, onStop }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const labels = useRef<HTMLButtonElement[]>([]);
  const handlers = useRef({ onSelect, onStop });
  useEffect(() => { handlers.current = { onSelect, onStop }; }, [onSelect, onStop]);

  useEffect(() => {
    if (!canvas.current) return;
    let landing: ReturnType<typeof createLandingScene> | null = null;
    // Only the scene this effect created may report; one being torn down must not overwrite the page's state.
    let live = true;
    try {
      landing = createLandingScene(canvas.current, {
        still,
        labels: labels.current,
        onSelect: stop => { if (live) handlers.current.onSelect(stop); },
        onStop: stop => { if (live) handlers.current.onStop(stop); },
        progress: () => {
          const element = scroller.current;
          return element ? element.scrollTop / Math.max(1, element.clientHeight) : 0;
        },
      });
    } catch {
      canvas.current.style.display = "none";
    }
    return () => { live = false; landing?.dispose(); };
  }, [scroller, still]);

  return <div className="fixed inset-0">
    <canvas ref={canvas} aria-hidden className="block size-full touch-pan-y" />
    {/* A soft vignette around the edges. */}
    <div aria-hidden className="pointer-events-none absolute inset-0 bg-[radial-gradient(120%_90%_at_50%_45%,transparent_55%,rgb(13_8_32/0.7)_100%)]" />
    {/* The stations ahead, annotated like a map: stage, name, and a line down to the station; the start is marked in peach.
        Mouse shortcuts only; the roadmap rail is the accessible way to travel. */}
    {MILESTONES.map((name, index) => <button key={name} type="button" tabIndex={-1} aria-hidden
      ref={element => { if (element) labels.current[index] = element; }} onClick={() => onSelect(index)}
      className="group pointer-events-none absolute left-0 top-0 flex flex-col items-center whitespace-nowrap opacity-0 will-change-transform">
      {index > 0 && <span className="text-[0.68rem] font-medium text-[#c4b5fd]/90 [text-shadow:0_1px_10px_rgb(13_8_32/0.9)]">Stage {index}</span>}
      <span className="text-[0.98rem] font-semibold tracking-[-0.01em] text-white transition-colors [text-shadow:0_2px_14px_rgb(13_8_32/0.95)] group-hover:text-[#ddd3ff]">{name}</span>
      <span aria-hidden className="mt-1.5 h-8 w-px bg-gradient-to-b from-[#c4b5fd] to-[#c4b5fd]/0" />
      <span aria-hidden className={cn("-mt-0.5 size-1.5 rounded-full", index === 0 ? "bg-[#ffc4a3] shadow-[0_0_10px_2px_rgb(255_196_163/0.7)]" : "bg-[#c4b5fd] shadow-[0_0_10px_2px_rgb(196_181_253/0.7)]")} />
    </button>)}
  </div>;
}
