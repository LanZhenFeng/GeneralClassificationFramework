"use client";

import { useRef, useState, useEffect, useCallback } from "react";

export interface CanvasTransform {
  x: number;
  y: number;
  scale: number;
  rotation: number; // 0, 90, 180, 270
}

interface UseCanvasGesturesOptions {
  minScale?: number;
  maxScale?: number;
}

interface UseCanvasGesturesReturn {
  containerRef: React.RefObject<HTMLDivElement | null>;
  transform: CanvasTransform;
  setTransformState: React.Dispatch<React.SetStateAction<CanvasTransform>>;
  zoomIn: () => void;
  zoomOut: () => void;
  rotate90: () => void;
  resetView: () => void;
  fitToView: (imgWidth: number, imgHeight: number) => void;
}

const DEFAULT_TRANSFORM: CanvasTransform = { x: 0, y: 0, scale: 1, rotation: 0 };

function clamp(value: number, min: number, max: number) {
  return Math.min(Math.max(value, min), max);
}

export function useCanvasGestures(
  options: UseCanvasGesturesOptions = {}
): UseCanvasGesturesReturn {
  const { minScale = 0.1, maxScale = 10 } = options;

  const containerRef = useRef<HTMLDivElement | null>(null);
  const transformRef = useRef<CanvasTransform>({ ...DEFAULT_TRANSFORM });
  const [transform, setTransform] = useState<CanvasTransform>({ ...DEFAULT_TRANSFORM });

  // --- rAF batching ---
  const rafRef = useRef(0);
  const scheduleUpdate = useCallback(() => {
    if (rafRef.current) return;
    rafRef.current = requestAnimationFrame(() => {
      rafRef.current = 0;
      setTransform({ ...transformRef.current });
    });
  }, []);

  // --- Zoom at a specific point (cursor-centered zoom) ---
  const zoomAtPoint = useCallback(
    (cx: number, cy: number, factor: number) => {
      const t = transformRef.current;
      const newScale = clamp(t.scale * factor, minScale, maxScale);
      const ratio = newScale / t.scale;
      const newX = cx - ratio * (cx - t.x);
      const newY = cy - ratio * (cy - t.y);
      transformRef.current = { ...t, x: newX, y: newY, scale: newScale };
      scheduleUpdate();
    },
    [minScale, maxScale, scheduleUpdate]
  );

  // --- Pointer (mouse) drag ---
  const dragRef = useRef({ active: false, startX: 0, startY: 0, pointerId: -1 });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const onPointerDown = (e: PointerEvent) => {
      if (e.button !== 0) return;
      // Don't start drag when clicking on interactive child elements (buttons, links, etc.)
      const target = e.target as HTMLElement;
      if (target.closest("button, a, [data-no-drag], input, select, textarea")) return;
      el.setPointerCapture(e.pointerId);
      dragRef.current = {
        active: true,
        startX: e.clientX - transformRef.current.x,
        startY: e.clientY - transformRef.current.y,
        pointerId: e.pointerId,
      };
    };

    const onPointerMove = (e: PointerEvent) => {
      if (!dragRef.current.active) return;
      transformRef.current = {
        ...transformRef.current,
        x: e.clientX - dragRef.current.startX,
        y: e.clientY - dragRef.current.startY,
      };
      scheduleUpdate();
    };

    const onPointerUp = (e: PointerEvent) => {
      if (dragRef.current.active && dragRef.current.pointerId === e.pointerId) {
        dragRef.current.active = false;
        try { el.releasePointerCapture(e.pointerId); } catch { /* ignore */ }
      }
    };

    el.addEventListener("pointerdown", onPointerDown);
    el.addEventListener("pointermove", onPointerMove);
    el.addEventListener("pointerup", onPointerUp);
    el.addEventListener("pointercancel", onPointerUp);

    return () => {
      el.removeEventListener("pointerdown", onPointerDown);
      el.removeEventListener("pointermove", onPointerMove);
      el.removeEventListener("pointerup", onPointerUp);
      el.removeEventListener("pointercancel", onPointerUp);
    };
  }, [scheduleUpdate]);

  // --- Wheel zoom (native event for proper preventDefault) ---
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      e.stopPropagation();

      const rect = el.getBoundingClientRect();
      const cursorX = e.clientX - rect.left;
      const cursorY = e.clientY - rect.top;

      if (e.ctrlKey) {
        // Trackpad pinch-to-zoom
        const factor = Math.exp(-e.deltaY * 0.01);
        zoomAtPoint(cursorX, cursorY, factor);
      } else {
        // Regular mouse wheel
        const factor = e.deltaY > 0 ? 0.9 : 1.1;
        zoomAtPoint(cursorX, cursorY, factor);
      }
    };

    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAtPoint]);

  // --- Touch gestures (two-finger pinch zoom, single-finger pan) ---
  const touchRef = useRef({ dist: 0, cx: 0, cy: 0, active: false });
  const singleTouchRef = useRef({ active: false, startX: 0, startY: 0 });

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;

    const onTouchStart = (e: TouchEvent) => {
      if (e.touches.length === 2) {
        e.preventDefault();
        const dx = e.touches[0].clientX - e.touches[1].clientX;
        const dy = e.touches[0].clientY - e.touches[1].clientY;
        const rect = el.getBoundingClientRect();
        touchRef.current = {
          dist: Math.hypot(dx, dy),
          cx: (e.touches[0].clientX + e.touches[1].clientX) / 2 - rect.left,
          cy: (e.touches[0].clientY + e.touches[1].clientY) / 2 - rect.top,
          active: true,
        };
        singleTouchRef.current.active = false;
      } else if (e.touches.length === 1) {
        singleTouchRef.current = {
          active: true,
          startX: e.touches[0].clientX - transformRef.current.x,
          startY: e.touches[0].clientY - transformRef.current.y,
        };
      }
    };

    const onTouchMove = (e: TouchEvent) => {
      if (e.touches.length === 2 && touchRef.current.active) {
        e.preventDefault();
        const dx = e.touches[0].clientX - e.touches[1].clientX;
        const dy = e.touches[0].clientY - e.touches[1].clientY;
        const newDist = Math.hypot(dx, dy);
        const factor = newDist / touchRef.current.dist;
        zoomAtPoint(touchRef.current.cx, touchRef.current.cy, factor);
        touchRef.current.dist = newDist;
      } else if (e.touches.length === 1 && singleTouchRef.current.active) {
        e.preventDefault();
        transformRef.current = {
          ...transformRef.current,
          x: e.touches[0].clientX - singleTouchRef.current.startX,
          y: e.touches[0].clientY - singleTouchRef.current.startY,
        };
        scheduleUpdate();
      }
    };

    const onTouchEnd = () => {
      touchRef.current.active = false;
      singleTouchRef.current.active = false;
    };

    el.addEventListener("touchstart", onTouchStart, { passive: false });
    el.addEventListener("touchmove", onTouchMove, { passive: false });
    el.addEventListener("touchend", onTouchEnd);
    el.addEventListener("touchcancel", onTouchEnd);

    return () => {
      el.removeEventListener("touchstart", onTouchStart);
      el.removeEventListener("touchmove", onTouchMove);
      el.removeEventListener("touchend", onTouchEnd);
      el.removeEventListener("touchcancel", onTouchEnd);
    };
  }, [zoomAtPoint, scheduleUpdate]);

  // --- Public actions ---
  const zoomIn = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    zoomAtPoint(rect.width / 2, rect.height / 2, 1.25);
  }, [zoomAtPoint]);

  const zoomOut = useCallback(() => {
    const el = containerRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    zoomAtPoint(rect.width / 2, rect.height / 2, 0.8);
  }, [zoomAtPoint]);

  const rotate90 = useCallback(() => {
    transformRef.current = {
      ...transformRef.current,
      rotation: (transformRef.current.rotation + 90) % 360,
    };
    setTransform({ ...transformRef.current });
  }, []);

  const resetView = useCallback(() => {
    transformRef.current = { ...DEFAULT_TRANSFORM };
    setTransform({ ...DEFAULT_TRANSFORM });
  }, []);

  const fitToView = useCallback((imgW: number, imgH: number) => {
    const el = containerRef.current;
    if (!el || imgW <= 0 || imgH <= 0) return;
    const { width: cw, height: ch } = el.getBoundingClientRect();
    const rot = transformRef.current.rotation;
    // Visual dimensions after rotation (what the user sees)
    const [effW, effH] = rot % 180 === 0 ? [imgW, imgH] : [imgH, imgW];
    // Scale based on visual dimensions
    const scale = Math.min(cw / effW, ch / effH) * 0.92;
    // Position: CSS rotate() rotates around the element's center (transform-origin: center),
    // so the visual center stays at (imgW/2, imgH/2) in element coordinates.
    // The outer translate positions the element box (still imgW x imgH layout size).
    // We need the element center to align with the viewport center.
    const x = (cw - imgW * scale) / 2;
    const y = (ch - imgH * scale) / 2;
    transformRef.current = { x, y, scale, rotation: rot };
    setTransform({ ...transformRef.current });
  }, []);

  // Cleanup rAF on unmount
  useEffect(() => {
    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
    };
  }, []);

  return {
    containerRef,
    transform,
    setTransformState: setTransform,
    zoomIn,
    zoomOut,
    rotate90,
    resetView,
    fitToView,
  };
}
