"use client";

import { useMemo } from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Undo2 } from "lucide-react";
import { CyberButton } from "@/components/cyber-button";
import { LabelSelector } from "./label-selector";
import { PredictionPanel } from "./prediction-panel";
import { AnnotationHistory } from "./annotation-history";
import { ImageMeta } from "./image-meta";
import type {
  Label,
  ImageBrief,
  PredictionData,
  AnnotationData,
  QueueData,
  QueueItemData,
} from "@/lib/api";

interface RightPanelProps {
  projectId: string;
  labels: Label[] | undefined;
  taskType: string | undefined;
  currentImage: ImageBrief | null;
  currentPrediction: PredictionData | null;
  currentAnnotations: AnnotationData[] | undefined;
  selectedLabelId: string | null;
  multilabelValues: Record<string, boolean>;
  currentIndex: number;
  totalCount: number;
  isSubmitting: boolean;
  canUndo: boolean;
  showNeedLabelHint?: boolean;
  // Handlers
  onSelectLabel: (labelId: string) => void;
  onToggleLabel: (labelId: string) => void;
  onConfirm: () => void;
  onIgnore: () => void;
  onUndo: () => void;
  onNext: () => void;
  onPrev: () => void;
  // Queue context
  queues: QueueData[] | undefined;
  activeQueueId: string | null;
  currentQueueItem: QueueItemData | null;
}

function getQueueReason(
  queueType: string | undefined
): string {
  if (!queueType) return "采样选中";
  if (queueType.includes("contradiction"))
    return "模型预测与当前标注矛盾 — 可能是标注错误";
  if (queueType.includes("low_conf"))
    return "模型对此样本非常不确定";
  if (queueType.includes("entropy"))
    return "模型预测概率分散（高熵）";
  if (queueType.includes("uncertainty"))
    return "模型不确定性采样选中";
  if (queueType.includes("balance"))
    return "平衡采样：补充少数类样本";
  return "采样选中";
}

export function RightPanel({
  projectId,
  labels,
  taskType,
  currentImage,
  currentPrediction,
  currentAnnotations,
  selectedLabelId,
  multilabelValues,
  currentIndex,
  totalCount,
  isSubmitting,
  canUndo,
  showNeedLabelHint,
  onSelectLabel,
  onToggleLabel,
  onConfirm,
  onIgnore,
  onUndo,
  onNext,
  onPrev,
  queues,
  activeQueueId,
  currentQueueItem,
}: RightPanelProps) {
  // Memoize active queue lookup
  const activeQueue = useMemo(
    () => queues?.find((q) => q.id === activeQueueId),
    [queues, activeQueueId]
  );

  return (
    <div className="w-[300px] glass border-l border-[var(--border)] flex flex-col shrink-0">
      {/* Label header */}
      <div className="px-3 py-3 border-b border-[var(--border)]">
        <h3 className="text-sm font-mono font-semibold text-[var(--color-neon-cyan)]">
          标签
        </h3>
        <p className="text-xs text-muted-foreground mt-0.5">
          {taskType === "multilabel"
            ? "数字键切换 · Space确认"
            : "数字键选择 · Space确认"}
        </p>
      </div>

      <ScrollArea className="flex-1 px-2.5 py-2.5">
        {/* Label selector */}
        <LabelSelector
          labels={labels}
          taskType={taskType}
          selectedLabelId={selectedLabelId}
          multilabelValues={multilabelValues}
          prediction={currentPrediction}
          onSelectLabel={onSelectLabel}
          onToggleLabel={onToggleLabel}
        />

        {/* Divider sections below labels */}
        <div className="mt-4 space-y-4">
          {/* Annotation history */}
          {currentAnnotations && currentAnnotations.length > 0 && (
            <div className="pt-3 border-t border-[var(--border)]">
              <AnnotationHistory
                annotations={currentAnnotations}
                labels={labels}
              />
            </div>
          )}

          {/* Image metadata */}
          {currentImage && (
            <div className="pt-3 border-t border-[var(--border)]">
              <ImageMeta image={currentImage} />
            </div>
          )}

          {/* Model prediction */}
          {currentPrediction && (
            <div className="pt-3 border-t border-[var(--border)]">
              <PredictionPanel prediction={currentPrediction} />
            </div>
          )}

          {/* Queue context */}
          {currentQueueItem && (
            <div className="pt-3 border-t border-[var(--border)] space-y-1.5">
              <p className="text-xs font-semibold text-muted-foreground">
                选中原因
              </p>
              <div className="p-2.5 rounded-lg bg-[var(--color-neon-yellow)]/5 border border-[var(--color-neon-yellow)]/10">
                <p className="text-xs text-muted-foreground">
                  {getQueueReason(activeQueue?.queue_type)}
                </p>
                <p className="text-xs font-mono text-muted-foreground mt-1">
                  优先级: {currentQueueItem.priority.toFixed(3)}
                </p>
              </div>
            </div>
          )}

          {/* Annotation vs prediction comparison */}
          {currentAnnotations &&
            currentAnnotations.length > 0 &&
            currentPrediction && (
              <div className="pt-3 border-t border-[var(--border)] space-y-1.5">
                <p className="text-xs font-semibold text-muted-foreground">
                  标注 vs 预测
                </p>
                <div className="grid grid-cols-2 gap-2">
                  <div className="p-2 rounded-lg bg-secondary text-center">
                    <p className="text-xs text-muted-foreground">当前标注</p>
                    <p className="text-sm font-mono mt-0.5">
                      {currentAnnotations[0].is_ignored
                        ? "忽略"
                        : labels?.find(
                            (l) => l.id === currentAnnotations[0].label_id
                          )?.name || "—"}
                    </p>
                  </div>
                  <div className="p-2 rounded-lg bg-secondary text-center">
                    <p className="text-xs text-muted-foreground">模型预测</p>
                    <p className="text-sm font-mono text-[var(--color-neon-magenta)] mt-0.5">
                      {currentPrediction.predicted_label}
                    </p>
                  </div>
                </div>
              </div>
            )}
        </div>

        {/* No labels fallback link */}
        {(!labels || labels.length === 0) && (
          <div className="text-center py-4">
            <Link
              href={`/projects/${projectId}`}
              className="text-[var(--color-neon-cyan)] underline text-xs"
            >
              去添加标签
            </Link>
          </div>
        )}
      </ScrollArea>

      {/* Action buttons */}
      <div className="px-2.5 py-2.5 border-t border-[var(--border)] space-y-2">
        <CyberButton
          onClick={onConfirm}
          className={`w-full h-10 text-sm ${showNeedLabelHint ? "animate-shake ring-2 ring-[var(--color-neon-orange)]/60" : ""}`}
          disabled={!currentImage || isSubmitting}
        >
          {isSubmitting ? "保存中..." : showNeedLabelHint ? "请先选择标签!" : "确认并下一张 (Space)"}
        </CyberButton>
        <div className="flex gap-1.5">
          <Button
            variant="outline"
            size="sm"
            className="flex-1 text-xs font-mono h-8"
            onClick={onPrev}
            disabled={currentIndex <= 0}
          >
            ← 上一张
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="flex-1 text-xs font-mono h-8 text-[var(--color-neon-orange)]"
            onClick={onIgnore}
            disabled={!currentImage || isSubmitting}
          >
            忽略 (X)
          </Button>
          <Button
            variant="outline"
            size="sm"
            className="flex-1 text-xs font-mono h-8"
            onClick={onNext}
            disabled={currentIndex >= totalCount - 1}
          >
            下一张 →
          </Button>
        </div>
        <Button
          variant="outline"
          size="sm"
          className="w-full text-xs font-mono h-8"
          onClick={onUndo}
          disabled={!canUndo}
        >
          <Undo2 className="w-3.5 h-3.5 mr-1.5" />
          撤销 (Z)
        </Button>
        <div className="text-xs text-muted-foreground/60 text-center pt-0.5 flex items-center justify-center gap-2">
          <span>⌘K 命令面板</span>
          <span>·</span>
          <span>R旋转 · +/-缩放 · F适配</span>
        </div>
      </div>
    </div>
  );
}
