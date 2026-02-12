"use client";

import type { PredictionData } from "@/lib/api";

interface PredictionPanelProps {
  prediction: PredictionData | null;
}

export function PredictionPanel({ prediction }: PredictionPanelProps) {
  if (!prediction) return null;

  return (
    <div className="space-y-2">
      <p className="text-xs font-semibold text-muted-foreground">模型预测</p>
      <div className="p-2.5 rounded-lg bg-secondary/50 space-y-2">
        <div className="flex items-center justify-between">
          <span className="text-sm font-mono">{prediction.predicted_label}</span>
          <span className="text-sm font-mono text-[var(--color-neon-magenta)]">
            {(prediction.confidence * 100).toFixed(1)}%
          </span>
        </div>
        {/* Probability distribution */}
        {prediction.probabilities && (
          <div className="space-y-1">
            {Object.entries(prediction.probabilities)
              .sort(([, a], [, b]) => b - a)
              .slice(0, 5)
              .map(([name, prob]) => (
                <div key={name} className="flex items-center gap-2">
                  <span className="text-xs font-mono w-16 truncate text-muted-foreground">
                    {name}
                  </span>
                  <div className="flex-1 h-1.5 bg-muted rounded-full overflow-hidden">
                    <div
                      className="h-full bg-[var(--color-neon-magenta)]/60 rounded-full"
                      style={{ width: `${prob * 100}%` }}
                    />
                  </div>
                  <span className="text-xs font-mono text-muted-foreground w-10 text-right">
                    {(prob * 100).toFixed(0)}%
                  </span>
                </div>
              ))}
          </div>
        )}
        {/* Uncertainty scores */}
        {prediction.uncertainty_entropy != null && (
          <div className="flex items-center gap-3 text-xs text-muted-foreground font-mono pt-1.5 border-t border-border/50">
            <span>熵: {prediction.uncertainty_entropy.toFixed(3)}</span>
            {prediction.uncertainty_margin != null && (
              <span>margin: {prediction.uncertainty_margin.toFixed(3)}</span>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
