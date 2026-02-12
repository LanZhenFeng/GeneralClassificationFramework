"use client";

import { useEffect, useRef } from "react";
import type { Label } from "@/lib/api";

interface UseWorkbenchKeyboardOptions {
  labels: Label[] | undefined;
  taskType: string | undefined;
  enabled: boolean;
  onLabelSelect: (labelId: string) => void;
  onLabelToggle: (labelId: string) => void;
  onConfirm: () => void;
  onNext: () => void;
  onPrev: () => void;
  onIgnore: () => void;
  onRotate: () => void;
  onFitToView: () => void;
  onZoomIn: () => void;
  onZoomOut: () => void;
  onUndo: () => void;
  onToggleCmdPalette: () => void;
}

export function useWorkbenchKeyboard(options: UseWorkbenchKeyboardOptions) {
  // ref-stable pattern: store all callbacks in a ref
  // so the effect never needs to re-register
  const optionsRef = useRef(options);
  optionsRef.current = options;

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      const opts = optionsRef.current;

      // Skip when typing in inputs
      if (
        e.target instanceof HTMLInputElement ||
        e.target instanceof HTMLTextAreaElement
      ) {
        return;
      }

      // Toggle command palette (Cmd+K / Ctrl+K)
      if (e.key === "k" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        opts.onToggleCmdPalette();
        return;
      }

      // All other shortcuts disabled when palette is open
      if (!opts.enabled) return;

      // Label number keys (1-9)
      if (opts.labels) {
        for (let i = 0; i < Math.min(9, opts.labels.length); i++) {
          if (e.key === String(i + 1)) {
            e.preventDefault();
            const label = opts.labels[i];
            if (opts.taskType === "multilabel") {
              opts.onLabelToggle(label.id);
            } else {
              opts.onLabelSelect(label.id);
            }
            return;
          }
        }
      }

      // Action shortcuts
      switch (e.key) {
        case " ":
        case "Enter":
          e.preventDefault();
          opts.onConfirm();
          break;
        case "ArrowRight":
        case "d":
        case "D":
          e.preventDefault();
          opts.onNext();
          break;
        case "ArrowLeft":
        case "a":
        case "A":
          e.preventDefault();
          opts.onPrev();
          break;
        case "x":
        case "X":
          e.preventDefault();
          opts.onIgnore();
          break;
        case "r":
        case "R":
          e.preventDefault();
          opts.onRotate();
          break;
        case "f":
        case "F":
          e.preventDefault();
          opts.onFitToView();
          break;
        case "+":
        case "=":
          e.preventDefault();
          opts.onZoomIn();
          break;
        case "-":
          e.preventDefault();
          opts.onZoomOut();
          break;
        case "z":
        case "Z":
          if (!e.metaKey && !e.ctrlKey) {
            e.preventDefault();
            opts.onUndo();
          }
          break;
      }
    };

    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []); // Empty deps — never re-registers!
}
