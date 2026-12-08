"use client";

import { useSyncExternalStore } from "react";

/** Viewport geometry for the floating assistant. All values are CSS pixels from the top-left. */
export type Point = { x: number; y: number };
export type Size = { width: number; height: number };

export const EDGE = 12;
export const LAUNCHER_SIZE = 56;
export const LAUNCHER: Size = { width: LAUNCHER_SIZE, height: LAUNCHER_SIZE };
/** Below this width the panel becomes a bottom sheet (Tailwind `sm`). */
export const SHEET_BREAKPOINT = 640;

/** Keeps a box of `size` fully inside the viewport with an `EDGE` gap. */
export function clampPoint(point: Point, size: Size, viewport: Size): Point {
  const maxX = Math.max(EDGE, viewport.width - size.width - EDGE);
  const maxY = Math.max(EDGE, viewport.height - size.height - EDGE);
  return { x: Math.round(Math.min(Math.max(point.x, EDGE), maxX)), y: Math.round(Math.min(Math.max(point.y, EDGE), maxY)) };
}

export function defaultLauncherPoint(viewport: Size): Point {
  const inset = viewport.width < SHEET_BREAKPOINT ? 16 : 24;
  return { x: viewport.width - LAUNCHER_SIZE - inset, y: viewport.height - LAUNCHER_SIZE - inset };
}

/** Smallest panel the user can resize to; the largest is the viewport minus the edge gap. */
export const MIN_PANEL: Size = { width: 340, height: 440 };

/** The user's chosen size (if any), kept within the viewport; otherwise the default size. */
export function panelSize(viewport: Size, chosen: Size | null = null): Size {
  const maxWidth = viewport.width - EDGE * 2, maxHeight = viewport.height - EDGE * 2;
  const fit = (value: number, min: number, max: number) => Math.round(Math.min(Math.max(value, Math.min(min, max)), max));
  return chosen
    ? { width: fit(chosen.width, MIN_PANEL.width, maxWidth), height: fit(chosen.height, MIN_PANEL.height, maxHeight) }
    : { width: Math.min(408, maxWidth), height: Math.min(640, maxHeight) };
}

/** Opens the panel over the launcher's corner, growing towards the centre of the screen. */
export function anchoredPanelPoint(launcher: Point, size: Size, viewport: Size): Point {
  const right = launcher.x + LAUNCHER_SIZE / 2 > viewport.width / 2;
  const below = launcher.y + LAUNCHER_SIZE / 2 > viewport.height / 2;
  return clampPoint({
    x: right ? launcher.x + LAUNCHER_SIZE - size.width : launcher.x,
    y: below ? launcher.y + LAUNCHER_SIZE - size.height : launcher.y,
  }, size, viewport);
}

/*
 * Layout memory lasts for the browser tab's session only (sessionStorage) and holds nothing
 * but two coordinates and the panel size. Conversations are never stored here.
 */
const KEY = "wehire.assistant.position.v1";
export type StoredPositions = { launcher: Point | null; panel: Point | null; size: Size | null };
export const NO_POSITIONS: StoredPositions = { launcher: null, panel: null, size: null };

const asSize = (value: unknown): Size | null => {
  const size = value as Partial<Size> | null;
  return size && Number.isFinite(size.width) && Number.isFinite(size.height) ? { width: Number(size.width), height: Number(size.height) } : null;
};

const asPoint = (value: unknown): Point | null => {
  const point = value as Partial<Point> | null;
  return point && Number.isFinite(point.x) && Number.isFinite(point.y) ? { x: Number(point.x), y: Number(point.y) } : null;
};

export function readPositions(): StoredPositions {
  try {
    const value = JSON.parse(window.sessionStorage.getItem(KEY) ?? "null");
    return { launcher: asPoint(value?.launcher), panel: asPoint(value?.panel), size: asSize(value?.size) };
  } catch {
    return NO_POSITIONS;
  }
}

export function writePositions(value: StoredPositions) {
  try {
    if (!value.launcher && !value.panel && !value.size) window.sessionStorage.removeItem(KEY);
    else window.sessionStorage.setItem(KEY, JSON.stringify(value));
  } catch {
    // Storage may be unavailable (private mode, quotas); the position simply isn't remembered.
  }
}

/* Viewport size as an external store: null on the server and during hydration, so the widget renders client-side only. */
let cached: Size | null = null;
function subscribe(onChange: () => void) {
  window.addEventListener("resize", onChange);
  window.addEventListener("orientationchange", onChange);
  return () => { window.removeEventListener("resize", onChange); window.removeEventListener("orientationchange", onChange); };
}
function snapshot(): Size {
  // clientWidth/Height exclude classic scrollbars, so the launcher never hides beneath one.
  const width = document.documentElement.clientWidth || window.innerWidth;
  const height = window.innerHeight;
  if (!cached || cached.width !== width || cached.height !== height) cached = { width, height };
  return cached;
}
export function useViewport() {
  return useSyncExternalStore(subscribe, snapshot, () => null);
}
