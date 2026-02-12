"use client";

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { Square, CheckSquare } from "lucide-react";
import type { Label, PredictionData } from "@/lib/api";

interface LabelSelectorProps {
  labels: Label[] | undefined;
  taskType: string | undefined;
  selectedLabelId: string | null;
  multilabelValues: Record<string, boolean>;
  prediction: PredictionData | null;
  onSelectLabel: (labelId: string) => void;
  onToggleLabel: (labelId: string) => void;
}

export function LabelSelector({
  labels,
  taskType,
  selectedLabelId,
  multilabelValues,
  prediction,
  onSelectLabel,
  onToggleLabel,
}: LabelSelectorProps) {
  const isMultilabel = taskType === "multilabel";

  if (!labels || labels.length === 0) {
    return (
      <div className="text-center py-8 text-muted-foreground text-xs">
        <p>暂无标签</p>
      </div>
    );
  }

  return (
    <div className="space-y-1">
      {labels.map((label, idx) => {
        const isSelected = isMultilabel
          ? !!multilabelValues[label.id]
          : selectedLabelId === label.id;

        const predConf = prediction?.probabilities?.[label.name] ?? null;
        const isPredicted = prediction?.predicted_label === label.name;

        return (
          <Tooltip key={label.id}>
            <TooltipTrigger asChild>
              <button
                onClick={() => {
                  if (isMultilabel) {
                    onToggleLabel(label.id);
                  } else {
                    onSelectLabel(label.id);
                  }
                }}
                className={`w-full flex items-center gap-2.5 rounded-lg text-sm font-mono transition-all text-left overflow-hidden ${
                  isSelected
                    ? "bg-[var(--color-neon-cyan)]/15 border border-[var(--color-neon-cyan)]/50 text-[var(--color-neon-cyan)]"
                    : "border border-transparent hover:bg-secondary text-foreground"
                }`}
              >
                {/* Color bar left edge */}
                <div
                  className="w-1 self-stretch shrink-0 rounded-l-lg"
                  style={{
                    backgroundColor: isSelected ? label.color : `${label.color}40`,
                  }}
                />

                {/* Multilabel checkbox icon */}
                {isMultilabel && (
                  <div className="shrink-0 ml-1">
                    {isSelected ? (
                      <CheckSquare className="w-4 h-4 text-[var(--color-neon-cyan)]" />
                    ) : (
                      <Square className="w-4 h-4 text-muted-foreground/50" />
                    )}
                  </div>
                )}

                {/* Label name and prediction */}
                <div className="flex-1 min-w-0 py-2.5 pr-2">
                  <div className="flex items-center gap-2">
                    {!isMultilabel && (
                      <div
                        className="w-3 h-3 rounded-sm shrink-0"
                        style={{ backgroundColor: label.color }}
                      />
                    )}
                    <span className="truncate text-sm flex-1">{label.name}</span>
                    <kbd className="text-xs text-muted-foreground bg-secondary px-1.5 py-0.5 rounded shrink-0">
                      {idx + 1}
                    </kbd>
                  </div>
                  {/* Prediction confidence bar below label name */}
                  {predConf !== null && (
                    <div className="flex items-center gap-2 mt-1.5">
                      <div className="flex-1 h-1.5 bg-muted rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            isPredicted
                              ? "bg-[var(--color-neon-magenta)]"
                              : "bg-muted-foreground/40"
                          }`}
                          style={{ width: `${predConf * 100}%` }}
                        />
                      </div>
                      <span className="text-xs font-mono text-muted-foreground w-10 text-right">
                        {(predConf * 100).toFixed(0)}%
                      </span>
                    </div>
                  )}
                </div>
              </button>
            </TooltipTrigger>
            <TooltipContent side="left">
              <p>
                按 {idx + 1}
                {predConf !== null
                  ? ` · 模型置信度: ${(predConf * 100).toFixed(1)}%`
                  : ""}
              </p>
            </TooltipContent>
          </Tooltip>
        );
      })}
    </div>
  );
}
