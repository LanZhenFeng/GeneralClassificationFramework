"use client";

import { Badge } from "@/components/ui/badge";
import type { AnnotationData, Label } from "@/lib/api";

interface AnnotationHistoryProps {
  annotations: AnnotationData[] | undefined;
  labels: Label[] | undefined;
}

export function AnnotationHistory({ annotations, labels }: AnnotationHistoryProps) {
  if (!annotations || annotations.length === 0) return null;

  return (
    <div className="space-y-1.5">
      <p className="text-xs font-semibold text-muted-foreground">标注历史</p>
      {annotations.map((ann, idx) => (
        <div
          key={ann.id}
          className={`flex items-center justify-between p-2 rounded-lg text-xs font-mono ${
            idx === 0
              ? "bg-[var(--color-neon-cyan)]/5 border border-[var(--color-neon-cyan)]/20"
              : "bg-secondary/50"
          }`}
        >
          <div className="flex items-center gap-2">
            <span
              className={
                idx === 0
                  ? "text-[var(--color-neon-cyan)]"
                  : "text-muted-foreground"
              }
            >
              v{ann.version}
            </span>
            <Badge variant="outline" className="text-xs h-5">
              {ann.is_ignored
                ? "忽略"
                : ann.label_id
                  ? labels?.find((l) => l.id === ann.label_id)?.name || "已标注"
                  : "多标签"}
            </Badge>
          </div>
          {idx === 0 && (
            <span className="text-xs text-[var(--color-neon-cyan)]">当前</span>
          )}
        </div>
      ))}
    </div>
  );
}
