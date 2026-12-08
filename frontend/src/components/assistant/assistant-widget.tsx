"use client";

import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { AssistantPanel } from "@/components/assistant/assistant-panel";
import { useDemoConversation } from "@/components/assistant/demo-conversation";
import {
  LAUNCHER, LAUNCHER_SIZE, NO_POSITIONS, SHEET_BREAKPOINT, anchoredPanelPoint, clampPoint, defaultLauncherPoint, panelSize,
  readPositions, useViewport, writePositions, type Size, type StoredPositions,
} from "@/components/assistant/geometry";
import { useDraggable } from "@/components/assistant/use-draggable";
import { LogoGlyph } from "@/components/ui/brand";
import { cn } from "@/components/ui/styles";

/**
 * Floating AI assistant for the staff workspace — UI preview only.
 * No API routes, model calls or persistence: conversation state is local and synthetic.
 */
export function AssistantWidget() {
  const viewport = useViewport();
  // Rendered client-side only: positions depend on the viewport and sessionStorage.
  return viewport ? <FloatingAssistant viewport={viewport} /> : null;
}

const launcherSpring = { type: "spring", stiffness: 460, damping: 22, mass: 0.8 } as const;

function FloatingAssistant({ viewport }: { viewport: Size }) {
  const [stored, setStored] = useState<StoredPositions>(readPositions);
  const [open, setOpen] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const conversation = useDemoConversation();
  const panelId = useId(), launcherHintId = useId();
  const launcherRef = useRef<HTMLButtonElement>(null);
  const focusLauncher = useRef(false);

  const sheet = viewport.width < SHEET_BREAKPOINT;
  const size = panelSize(viewport);
  const launcherAt = clampPoint(stored.launcher ?? defaultLauncherPoint(viewport), LAUNCHER, viewport);
  const panelAt = clampPoint(stored.panel ?? anchoredPanelPoint(launcherAt, size, viewport), size, viewport);
  const moved = stored.launcher !== null || stored.panel !== null;

  const save = useCallback((next: StoredPositions) => { setStored(next); writePositions(next); }, []);
  const launcher = useDraggable({
    target: launcherAt,
    clamp: point => clampPoint(point, LAUNCHER, viewport),
    onCommit: point => save({ ...stored, launcher: point }),
  });
  const panel = useDraggable({
    target: panelAt,
    clamp: point => clampPoint(point, size, viewport),
    onCommit: point => save({ ...stored, panel: point }),
    disabled: sheet,
  });

  // Return focus to the launcher after the panel is minimised or closed.
  useEffect(() => { if (!open && focusLauncher.current) { focusLauncher.current = false; launcherRef.current?.focus({ preventScroll: true }); } }, [open]);

  const minimise = () => { focusLauncher.current = true; setOpen(false); };
  const close = () => { conversation.clear(); minimise(); setAnnouncement("Assistant closed and preview conversation cleared."); };
  const reset = () => { save(NO_POSITIONS); setAnnouncement("Assistant position reset to the bottom-right corner."); };

  const right = launcherAt.x + LAUNCHER_SIZE / 2 > viewport.width / 2;
  const origin = `${launcherAt.x + LAUNCHER_SIZE / 2 - panelAt.x}px ${launcherAt.y + LAUNCHER_SIZE / 2 - panelAt.y}px`;
  const ongoing = conversation.messages.length > 0;

  return <>
    <AnimatePresence>
      {!open && <motion.div key="launcher" className="fixed left-0 top-0 z-40" style={{ x: launcher.x, y: launcher.y }}
        initial={{ opacity: 0, scale: 0.3 }} animate={{ opacity: 1, scale: launcher.dragging ? 1.1 : 1 }} exit={{ opacity: 0, scale: 0.3, transition: { duration: 0.18 } }} transition={launcherSpring}>
        <div className="group relative">
          <motion.button ref={launcherRef} type="button" aria-label="Open WeHire Assistant (UI preview)" aria-expanded={false} aria-controls={panelId} aria-describedby={launcherHintId}
            {...launcher.handlers} onClick={() => setOpen(true)} whileHover={launcher.dragging ? undefined : { scale: 1.07 }} whileTap={{ scale: 0.92 }} transition={launcherSpring}
            className={cn("btn-accent relative grid touch-none place-items-center rounded-full text-white ring-1 ring-inset ring-white/25 transition-shadow duration-300",
              launcher.dragging ? "cursor-grabbing shadow-[0_24px_48px_-14px_var(--color-accent-glow)]" : "cursor-pointer shadow-[0_14px_32px_-12px_var(--color-accent-glow),0_2px_6px_rgb(28_23_29/0.12)] hover:shadow-[0_18px_40px_-12px_var(--color-accent-glow),0_2px_6px_rgb(28_23_29/0.12)]")}
            style={{ width: LAUNCHER_SIZE, height: LAUNCHER_SIZE }}>
            <span aria-hidden className="pointer-events-none absolute inset-0 rounded-full bg-gradient-to-b from-white/30 via-white/5 to-transparent" />
            <motion.span initial={{ opacity: 0, scale: 0.5 }} animate={{ opacity: 1, scale: 1 }} transition={{ ...launcherSpring, delay: 0.05 }} className="grid place-items-center">
              <LogoGlyph className="size-11" />
            </motion.span>
            {ongoing && <motion.span aria-hidden initial={{ scale: 0 }} animate={{ scale: 1 }} transition={launcherSpring} className="absolute right-0.5 top-0.5 size-3 rounded-full bg-emerald-400 ring-2 ring-white dark:ring-[rgb(14_12_22)]" />}
          </motion.button>
          <span id={launcherHintId} className="sr-only">{ongoing ? "A preview conversation is in progress. " : ""}Drag to move, or use the arrow keys. Hold Shift to move faster.</span>
          {/* Hover label, placed on the side facing the centre of the screen. */}
          <span aria-hidden className={cn("glass pointer-events-none absolute top-1/2 -translate-y-1/2 whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-medium text-slate-700 opacity-0 transition duration-200 group-hover:opacity-100",
            right ? "right-full mr-3 translate-x-1 group-hover:translate-x-0" : "left-full ml-3 -translate-x-1 group-hover:translate-x-0", launcher.dragging && "!opacity-0")}>
            Ask WeHire Assistant <span className="text-slate-400">· preview</span>
          </span>
        </div>
      </motion.div>}
    </AnimatePresence>

    <AnimatePresence>
      {open && <AssistantPanel key="panel" id={panelId} sheet={sheet} x={panel.x} y={panel.y} width={size.width} height={size.height} origin={origin}
        dragging={panel.dragging} drag={panel.handlers} moved={moved} messages={conversation.messages} phase={conversation.phase}
        onSend={conversation.send} onStop={conversation.stop} onMinimise={minimise} onClose={close} onReset={reset} onAnnounce={setAnnouncement} />}
    </AnimatePresence>

    <p className="sr-only" role="status" aria-live="polite">{announcement}</p>
  </>;
}

