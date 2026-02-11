"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";

interface AppState {
  sidebarOpen: boolean;
  toggleSidebar: () => void;

  // Keyboard shortcuts config
  shortcuts: Record<string, string>;
  setShortcut: (action: string, key: string) => void;
}

export const useAppStore = create<AppState>()(
  persist(
    (set) => ({
      sidebarOpen: true,
      toggleSidebar: () => set((s) => ({ sidebarOpen: !s.sidebarOpen })),

      shortcuts: {
        "label.1": "1",
        "label.2": "2",
        "label.3": "3",
        "label.4": "4",
        "label.5": "5",
        "label.6": "6",
        "label.7": "7",
        "label.8": "8",
        "label.9": "9",
        "confirm": "Space",
        "next": "ArrowRight",
        "prev": "ArrowLeft",
        "undo": "z",
        "ignore": "x",
        "rotate": "r",
        "fit": "f",
      },
      setShortcut: (action, key) =>
        set((s) => ({ shortcuts: { ...s.shortcuts, [action]: key } })),
    }),
    { name: "gcf-app-store" }
  )
);
