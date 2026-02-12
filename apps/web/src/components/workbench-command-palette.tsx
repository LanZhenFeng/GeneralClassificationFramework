"use client";

import * as React from "react";
import {
  ArrowRight,
  ArrowLeft,
  RotateCw,
  ZoomIn,
  ZoomOut,
  Maximize,
  Check,
  X,
  Undo2,
} from "lucide-react";

import {
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandShortcut,
} from "@/components/ui/command";

interface WorkbenchCommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  actions: {
    next: () => void;
    prev: () => void;
    rotate: () => void;
    zoomIn: () => void;
    zoomOut: () => void;
    reset: () => void;
    ignore: () => void;
    confirm: () => void;
    undo: () => void;
  };
}

export function WorkbenchCommandPalette({
  open,
  onOpenChange,
  actions,
}: WorkbenchCommandPaletteProps) {
  // NOTE: Cmd+K is handled by useWorkbenchKeyboard hook — no duplicate listener here

  const run = (action: () => void) => {
    action();
    onOpenChange(false);
  };

  return (
    <CommandDialog open={open} onOpenChange={onOpenChange}>
      <CommandInput placeholder="输入命令或搜索..." />
      <CommandList>
        <CommandEmpty>未找到命令.</CommandEmpty>
        <CommandGroup heading="导航">
          <CommandItem onSelect={() => run(actions.next)}>
            <ArrowRight className="mr-2 h-4 w-4" />
            <span>下一张</span>
            <CommandShortcut>D / →</CommandShortcut>
          </CommandItem>
          <CommandItem onSelect={() => run(actions.prev)}>
            <ArrowLeft className="mr-2 h-4 w-4" />
            <span>上一张</span>
            <CommandShortcut>A / ←</CommandShortcut>
          </CommandItem>
        </CommandGroup>
        <CommandGroup heading="视图控制">
          <CommandItem onSelect={() => run(actions.rotate)}>
            <RotateCw className="mr-2 h-4 w-4" />
            <span>旋转 90°</span>
            <CommandShortcut>R</CommandShortcut>
          </CommandItem>
          <CommandItem onSelect={() => run(actions.zoomIn)}>
            <ZoomIn className="mr-2 h-4 w-4" />
            <span>放大</span>
            <CommandShortcut>+</CommandShortcut>
          </CommandItem>
          <CommandItem onSelect={() => run(actions.zoomOut)}>
            <ZoomOut className="mr-2 h-4 w-4" />
            <span>缩小</span>
            <CommandShortcut>-</CommandShortcut>
          </CommandItem>
          <CommandItem onSelect={() => run(actions.reset)}>
            <Maximize className="mr-2 h-4 w-4" />
            <span>重置视图</span>
            <CommandShortcut>F</CommandShortcut>
          </CommandItem>
        </CommandGroup>
        <CommandGroup heading="标注操作">
          <CommandItem onSelect={() => run(actions.confirm)}>
            <Check className="mr-2 h-4 w-4" />
            <span>确认并继续</span>
            <CommandShortcut>Space</CommandShortcut>
          </CommandItem>
          <CommandItem onSelect={() => run(actions.ignore)}>
            <X className="mr-2 h-4 w-4" />
            <span>忽略此图</span>
            <CommandShortcut>X</CommandShortcut>
          </CommandItem>
          <CommandItem onSelect={() => run(actions.undo)}>
            <Undo2 className="mr-2 h-4 w-4" />
            <span>撤销上一步</span>
            <CommandShortcut>Z</CommandShortcut>
          </CommandItem>
        </CommandGroup>
      </CommandList>
    </CommandDialog>
  );
}
