"use client";

import { animate, useMotionValue, useReducedMotion } from "motion/react";
import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from "react";
import type { Point } from "@/components/assistant/geometry";

type Options = {
  /** Where the element should rest (already clamped by the caller). */
  target: Point;
  /** Keeps a candidate point inside the viewport. */
  clamp: (point: Point) => Point;
  /** Saves a new resting point after a drag or keyboard move. */
  onCommit: (point: Point) => void;
  disabled?: boolean;
};

const settle = { type: "spring", stiffness: 520, damping: 38, mass: 0.8 } as const;

/**
 * Pointer (mouse, touch, pen) and keyboard repositioning for a fixed element.
 * - A drag starts only after a small movement threshold, so taps and clicks still work.
 * - The click that follows a real drag is swallowed (capture phase).
 * - Arrow keys move by 12px, Shift + arrow by 48px.
 * Position lives in motion values, so dragging never re-renders the element's contents.
 */
export function useDraggable({ target, clamp, onCommit, disabled = false }: Options) {
  const x = useMotionValue(target.x);
  const y = useMotionValue(target.y);
  const reduce = useReducedMotion();
  const [dragging, setDragging] = useState(false);
  const gesture = useRef<{ id: number; startX: number; startY: number; originX: number; originY: number; active: boolean } | null>(null);
  const swallowClickUntil = useRef(0);

  // Glide to the resting point whenever it changes: reset, viewport resize, keyboard moves.
  useEffect(() => {
    if (gesture.current?.active) return;
    if (reduce) { x.jump(target.x); y.jump(target.y); return; }
    const controls = [animate(x, target.x, settle), animate(y, target.y, settle)];
    return () => controls.forEach(control => control.stop());
  }, [target.x, target.y, reduce, x, y]);

  function onPointerDown(event: PointerEvent<HTMLElement>) {
    if (disabled || (event.pointerType === "mouse" && event.button !== 0)) return;
    gesture.current = { id: event.pointerId, startX: event.clientX, startY: event.clientY, originX: x.get(), originY: y.get(), active: false };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function onPointerMove(event: PointerEvent<HTMLElement>) {
    const current = gesture.current;
    if (!current || current.id !== event.pointerId) return;
    const dx = event.clientX - current.startX, dy = event.clientY - current.startY;
    if (!current.active) {
      if (Math.hypot(dx, dy) < (event.pointerType === "mouse" ? 4 : 8)) return;
      current.active = true;
      x.stop(); y.stop();
      setDragging(true);
    }
    const next = clamp({ x: current.originX + dx, y: current.originY + dy });
    x.set(next.x); y.set(next.y);
  }

  function finish(event: PointerEvent<HTMLElement>) {
    const current = gesture.current;
    if (!current || current.id !== event.pointerId) return;
    gesture.current = null;
    if (event.currentTarget.hasPointerCapture(event.pointerId)) event.currentTarget.releasePointerCapture(event.pointerId);
    if (!current.active) return;
    setDragging(false);
    swallowClickUntil.current = performance.now() + 400;
    onCommit(clamp({ x: x.get(), y: y.get() }));
  }

  function onClickCapture(event: MouseEvent<HTMLElement>) {
    if (performance.now() < swallowClickUntil.current) { event.preventDefault(); event.stopPropagation(); }
  }

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (disabled || event.altKey || event.ctrlKey || event.metaKey) return;
    const direction = ({ ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] } as Record<string, [number, number]>)[event.key];
    if (!direction) return;
    event.preventDefault();
    const step = event.shiftKey ? 48 : 12;
    onCommit(clamp({ x: target.x + direction[0] * step, y: target.y + direction[1] * step }));
  }

  return {
    x, y, dragging,
    handlers: { onPointerDown, onPointerMove, onPointerUp: finish, onPointerCancel: finish, onClickCapture, onKeyDown },
  };
}
