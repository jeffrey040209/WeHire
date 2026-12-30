"use client";

import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useId, useRef, useState } from "react";
import { AssistantPanel } from "@/components/assistant/assistant-panel";
import { useConversation } from "@/components/assistant/use-conversation";
import { usePathname } from "next/navigation";
import {
  EDGE, LAUNCHER, LAUNCHER_SIZE, MIN_PANEL, NO_POSITIONS, SHEET_BREAKPOINT, anchoredPanelPoint, clampPoint, defaultLauncherPoint, panelSize,
  readPositions, useViewport, writePositions, type Point, type Size, type StoredPositions,
} from "@/components/assistant/geometry";
import { useDraggable } from "@/components/assistant/use-draggable";
import { LogoGlyph } from "@/components/ui/brand";
import { cn } from "@/components/ui/styles";

/**
 * Floating assistant. Reads are permission-scoped; actions run only when staff confirm a card.
 */
export function AssistantWidget() {
  const viewport = useViewport();
  const pathname = usePathname();
  // Rendered client-side only: positions depend on the viewport and sessionStorage.
  return viewport && (pathname.startsWith("/staff") || pathname.startsWith("/admin")) ? <FloatingAssistant viewport={viewport} /> : null;
}

const launcherSpring = { type: "spring", stiffness: 460, damping: 22, mass: 0.8 } as const;

function FloatingAssistant({ viewport }: { viewport: Size }) {
  const [stored, setStored] = useState<StoredPositions>(readPositions);
  const [open, setOpen] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const conversation = useConversation();
  const panelId = useId(), launcherHintId = useId();
  const launcherRef = useRef<HTMLButtonElement>(null);
  const focusLauncher = useRef(false);

  const sheet = viewport.width < SHEET_BREAKPOINT;
  const size = panelSize(viewport, stored.size);
  // Live size while a resize gesture is in progress; committed to `stored` on release.
  const [liveSize, setLiveSize] = useState<Size | null>(null);
  const launcherAt = clampPoint(stored.launcher ?? defaultLauncherPoint(viewport), LAUNCHER, viewport);
  const panelAt = clampPoint(stored.panel ?? anchoredPanelPoint(launcherAt, size, viewport), size, viewport);
  const moved = stored.launcher !== null || stored.panel !== null || stored.size !== null;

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
  const close = () => { minimise(); setAnnouncement("Assistant closed. Your conversation is saved."); };

  // Clicking anywhere outside the assistant minimises it; focus stays where the user clicked.
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      const target = event.target as Element | null;
      if (!target?.isConnected || target.closest("[data-assistant]")) return;
      setOpen(false);
      setAnnouncement("Assistant minimised. Your conversation is saved.");
    };
    document.addEventListener("pointerdown", outside);
    return () => document.removeEventListener("pointerdown", outside);
  }, [open]);
  const reset = () => { save(NO_POSITIONS); setAnnouncement("Assistant size and position reset."); };

  /** Resizes from any edge or corner; `dir` says which sides move (-1 left/top, 1 right/bottom). */
  const startResize = (dir: Point) => (event: React.PointerEvent<HTMLElement>) => {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    event.preventDefault();
    const start = { px: event.clientX, py: event.clientY, x: panel.x.get(), y: panel.y.get(), ...size };
    let next = { x: start.x, y: start.y, width: start.width, height: start.height };
    const fit = (value: number, min: number, max: number) => Math.round(Math.min(Math.max(value, Math.min(min, max)), max));
    const move = (e: globalThis.PointerEvent) => {
      const dx = e.clientX - start.px, dy = e.clientY - start.py;
      let { x, y, width, height } = start;
      if (dir.x === 1) width = fit(start.width + dx, MIN_PANEL.width, viewport.width - EDGE - start.x);
      if (dir.x === -1) { width = fit(start.width - dx, MIN_PANEL.width, start.x + start.width - EDGE); x = start.x + start.width - width; }
      if (dir.y === 1) height = fit(start.height + dy, MIN_PANEL.height, viewport.height - EDGE - start.y);
      if (dir.y === -1) { height = fit(start.height - dy, MIN_PANEL.height, start.y + start.height - EDGE); y = start.y + start.height - height; }
      next = { x, y, width, height };
      panel.x.set(x); panel.y.set(y); setLiveSize({ width, height });
    };
    const end = () => {
      window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", end); window.removeEventListener("pointercancel", end);
      document.documentElement.style.removeProperty("cursor"); document.body.style.removeProperty("user-select");
      setLiveSize(null);
      save({ ...stored, panel: { x: next.x, y: next.y }, size: { width: next.width, height: next.height } });
    };
    document.documentElement.style.cursor = getComputedStyle(event.currentTarget).cursor;
    document.body.style.userSelect = "none";
    window.addEventListener("pointermove", move); window.addEventListener("pointerup", end); window.addEventListener("pointercancel", end);
  };
  /** Keyboard resize from the top-left handle: arrows grow or shrink by 24px (Shift: 72px). */
  const keyResize = (event: React.KeyboardEvent<HTMLElement>) => {
    const step = event.shiftKey ? 72 : 24;
    const delta = ({ ArrowLeft: [step, 0], ArrowRight: [-step, 0], ArrowUp: [0, step], ArrowDown: [0, -step] } as Record<string, [number, number]>)[event.key];
    if (!delta) return;
    event.preventDefault(); event.stopPropagation();
    const nextSize = panelSize(viewport, { width: size.width + delta[0], height: size.height + delta[1] });
    const point = clampPoint({ x: panelAt.x + size.width - nextSize.width, y: panelAt.y + size.height - nextSize.height }, nextSize, viewport);
    save({ ...stored, panel: point, size: nextSize });
    setAnnouncement(`Assistant panel ${nextSize.width} by ${nextSize.height} pixels.`);
  };
  const handles = sheet ? undefined : <>
    {([
      ["top", { x: 0, y: -1 }, "inset-x-4 top-0 h-1.5 cursor-ns-resize"], ["bottom", { x: 0, y: 1 }, "inset-x-4 bottom-0 h-1.5 cursor-ns-resize"],
      ["left", { x: -1, y: 0 }, "inset-y-4 left-0 w-1.5 cursor-ew-resize"], ["right", { x: 1, y: 0 }, "inset-y-4 right-0 w-1.5 cursor-ew-resize"],
      ["top-right", { x: 1, y: -1 }, "right-1.5 top-1.5 size-5 cursor-nesw-resize"], ["bottom-left", { x: -1, y: 1 }, "bottom-1.5 left-1.5 size-5 cursor-nesw-resize"],
      ["bottom-right", { x: 1, y: 1 }, "bottom-1.5 right-1.5 size-5 cursor-nwse-resize"],
    ] as const).map(([key, dir, place]) => <span key={key} aria-hidden onPointerDown={startResize(dir)} className={cn("absolute z-30 touch-none", place)} />)}
    <button type="button" aria-label="Resize assistant panel" title="Drag to resize · arrow keys work too" onPointerDown={startResize({ x: -1, y: -1 })} onKeyDown={keyResize}
      className="group/resize absolute left-1.5 top-1.5 z-30 size-6 cursor-nwse-resize touch-none rounded-tl-xl focus-visible:outline-none">
      <span aria-hidden className="absolute left-1 top-1 size-2.5 rounded-tl-[6px] border-l-2 border-t-2 border-white/0 transition-colors duration-200 group-hover/resize:border-white/70 group-focus-visible/resize:border-white" />
    </button>
  </>;

  const right = launcherAt.x + LAUNCHER_SIZE / 2 > viewport.width / 2;
  const origin = `${launcherAt.x + LAUNCHER_SIZE / 2 - panelAt.x}px ${launcherAt.y + LAUNCHER_SIZE / 2 - panelAt.y}px`;
  const ongoing = conversation.messages.length > 0;

  return <>
    <AnimatePresence>
      {!open && <motion.div data-assistant key="launcher" className="fixed left-0 top-0 z-40" style={{ x: launcher.x, y: launcher.y }}
        initial={{ opacity: 0, scale: 0.3 }} animate={{ opacity: 1, scale: launcher.dragging ? 1.1 : 1 }} exit={{ opacity: 0, scale: 0.3, transition: { duration: 0.18 } }} transition={launcherSpring}>
        <div className="group relative">
          {/* Behind the button: a gold glow trailing the rim's highlight, and a slow champagne ripple. */}
          <span aria-hidden className="launcher-glow pointer-events-none absolute -inset-2 rounded-full" />
          {!launcher.dragging && <span aria-hidden className="launcher-ripple pointer-events-none absolute inset-0 rounded-full" />}
          <motion.button ref={launcherRef} type="button" aria-label="Open WeHire Assistant" aria-expanded={false} aria-controls={panelId} aria-describedby={launcherHintId}
            {...launcher.handlers} onClick={() => setOpen(true)} whileHover={launcher.dragging ? undefined : { scale: 1.07 }} whileTap={{ scale: 0.92 }} transition={launcherSpring}
            className={cn("logo-violet ink-rim ink-rim-strong relative grid touch-none place-items-center rounded-full text-white transition-shadow duration-300",
              launcher.dragging ? "cursor-grabbing shadow-[0_24px_48px_-14px_rgb(0_0_0/0.6)]" : "cursor-pointer shadow-[0_14px_32px_-12px_rgb(0_0_0/0.55),0_2px_6px_rgb(0_0_0/0.12)] hover:shadow-[0_18px_40px_-12px_rgb(169_131_75/0.55),0_2px_6px_rgb(0_0_0/0.12)]")}
            style={{ width: LAUNCHER_SIZE, height: LAUNCHER_SIZE }}>
            <span aria-hidden className="pointer-events-none absolute inset-0 rounded-full bg-gradient-to-b from-white/20 via-white/[0.03] to-transparent" />
            <motion.span initial={{ opacity: 0, scale: 0.5 }} animate={{ opacity: 1, scale: 1 }} transition={{ ...launcherSpring, delay: 0.05 }} className="grid place-items-center">
              <LogoGlyph className="size-11" />
            </motion.span>
            {ongoing && <motion.span aria-hidden initial={{ scale: 0 }} animate={{ scale: 1 }} transition={launcherSpring} className="absolute right-0.5 top-0.5 size-3 rounded-full bg-emerald-400 ring-2 ring-white dark:ring-[rgb(14_12_22)]" />}
          </motion.button>
          <span id={launcherHintId} className="sr-only">{ongoing ? "A conversation is in progress. " : ""}Drag to move, or use the arrow keys. Hold Shift to move faster.</span>
          {/* Hover label, placed on the side facing the centre of the screen. */}
          <span aria-hidden className={cn("glass pointer-events-none absolute top-1/2 -translate-y-1/2 whitespace-nowrap rounded-full px-3 py-1.5 text-xs font-medium text-slate-700 opacity-0 transition duration-200 group-hover:opacity-100",
            right ? "right-full mr-3 translate-x-1 group-hover:translate-x-0" : "left-full ml-3 -translate-x-1 group-hover:translate-x-0", launcher.dragging && "!opacity-0")}>
            Ask WeHire Assistant <span className="text-slate-400">· you confirm every action</span>
          </span>
        </div>
      </motion.div>}
    </AnimatePresence>

    <AnimatePresence>
      {open && <AssistantPanel key="panel" id={panelId} sheet={sheet} x={panel.x} y={panel.y} width={(liveSize ?? size).width} height={(liveSize ?? size).height} origin={origin}
        dragging={panel.dragging} drag={panel.handlers} moved={moved} messages={conversation.messages} phase={conversation.phase} thinking={conversation.thinking}
        history={{ items: conversation.conversations, current: conversation.conversation, disabled: conversation.phase !== "idle", error: conversation.error,
          onSelect: id => void conversation.select(id), onNew: conversation.clear }}
        diagnostics={conversation.diagnostics.length>0&&<details className="mx-4 my-2 max-h-40 shrink-0 overflow-auto rounded-xl border border-amber-300/40 bg-amber-50/50 p-3 text-xs dark:bg-amber-950/20"><summary className="cursor-pointer font-semibold">Response validation details · Request #{conversation.jobId}</summary><p className="mt-2 text-slate-500">Invalid responses stop this request; no automatic repair call is made. Only safe error codes and field paths are shown.</p>{conversation.diagnostics.map(call=><div key={`${call.attempt}-${call.call_number}`} className="mt-2"><strong>Attempt {call.attempt} · Call {call.call_number} · {call.call_purpose}</strong><ul className="mt-1 list-inside list-disc">{call.validation_errors?.length?call.validation_errors.map((e,i)=><li key={i} className="break-words"><code>{e.path?.length?`${e.path.join(".")}: `:""}{e.type}</code></li>):<li>No detailed diagnostics were saved for this older call.</li>}</ul></div>)}</details>}
        resizeHandles={handles}
        onSend={conversation.send} onStop={conversation.stop} onMinimise={minimise} onClose={close} onReset={reset} onAnnounce={setAnnouncement} onActionChange={conversation.updateAction} />}
    </AnimatePresence>

    <p className="sr-only" role="status" aria-live="polite">{announcement}</p>
  </>;
}

