"use client";

import { useMemo } from "react";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import {
  imagesApi,
  type ImageBrief,
  type QueueData,
  type DatasetData,
  type PaginatedImages,
} from "@/lib/api";

interface LeftPanelProps {
  projectId: string;
  queues: QueueData[] | undefined;
  datasetId: string | null;
  datasetInfo: DatasetData | null | undefined;
  mode: string | null;
  activeQueueId: string | null;
  currentIndex: number;
  totalCount: number;
  pageData: PaginatedImages | undefined;
  currentPage: number;
  isLoading: boolean;
  imageStats: { labeled: number } | undefined;
  onSetActiveQueue: (queueId: string | null) => void;
  onGoToIndex: (idx: number) => void;
}

const PAGE_SIZE = 100;

export function LeftPanel({
  projectId,
  queues,
  datasetId,
  datasetInfo,
  mode,
  activeQueueId,
  currentIndex,
  totalCount,
  pageData,
  currentPage,
  isLoading,
  imageStats,
  onSetActiveQueue,
  onGoToIndex,
}: LeftPanelProps) {
  const hasQueues = queues && queues.length > 0;

  // Queue aggregations
  const queueTotals = useMemo(() => {
    if (!queues) return { completed: 0, total: 0 };
    return {
      completed: queues.reduce((s, q) => s + q.completed_items, 0),
      total: queues.reduce((s, q) => s + q.total_items, 0),
    };
  }, [queues]);

  return (
    <div className="w-[260px] glass border-r border-[var(--border)] flex flex-col shrink-0">
      {/* Header */}
      <div className="px-3 py-3 border-b border-[var(--border)]">
        {hasQueues ? (
          <h3 className="text-sm font-mono font-semibold text-muted-foreground">
            标注队列
          </h3>
        ) : datasetId && datasetInfo ? (
          <div>
            <h3 className="text-sm font-mono font-semibold text-muted-foreground">
              {datasetInfo.dataset_type === "train" ? "训练集" : "测试集"}
            </h3>
            <p className="text-xs text-muted-foreground truncate mt-0.5">
              {datasetInfo.name}
            </p>
          </div>
        ) : (
          <h3 className="text-sm font-mono font-semibold text-muted-foreground">
            {mode === "unlabeled" ? "未标注池" : "图像列表"}
          </h3>
        )}
      </div>

      <ScrollArea className="flex-1 p-2">
        {hasQueues ? (
          <div className="space-y-1.5">
            {/* Browse all button */}
            {datasetId && (
              <button
                onClick={() => onSetActiveQueue(null)}
                className={`w-full text-left p-2.5 rounded-lg transition-all text-xs font-mono ${
                  !activeQueueId
                    ? "bg-secondary/80 border border-border text-foreground"
                    : "border border-transparent hover:bg-secondary text-muted-foreground"
                }`}
              >
                全部图像 ({totalCount})
              </button>
            )}
            {queues!.map((q) => {
              const isActive = activeQueueId === q.id;
              const progress =
                q.total_items > 0
                  ? (q.completed_items / q.total_items) * 100
                  : 0;
              const isDone = progress >= 100;
              return (
                <button
                  key={q.id}
                  onClick={() => onSetActiveQueue(q.id)}
                  className={`w-full text-left p-3 rounded-lg transition-all ${
                    isActive
                      ? "bg-[var(--color-neon-cyan)]/10 border border-[var(--color-neon-cyan)]/30"
                      : isDone
                        ? "bg-[var(--color-neon-green)]/5 border border-[var(--color-neon-green)]/20 opacity-60"
                        : "border border-transparent hover:bg-secondary"
                  }`}
                >
                  <div className="flex items-center justify-between mb-1.5">
                    <span
                      className={`text-sm font-mono truncate ${
                        isActive
                          ? "text-[var(--color-neon-cyan)]"
                          : isDone
                            ? "text-[var(--color-neon-green)]"
                            : "text-foreground"
                      }`}
                    >
                      {isDone ? "✓ " : isActive ? "▶ " : ""}
                      {q.name}
                    </span>
                  </div>
                  <div className="flex items-center gap-2">
                    <div className="flex-1 h-1.5 bg-muted rounded-full overflow-hidden">
                      <div
                        className={`h-full rounded-full transition-all ${
                          isDone
                            ? "bg-[var(--color-neon-green)]"
                            : "bg-[var(--color-neon-cyan)]"
                        }`}
                        style={{ width: `${progress}%` }}
                      />
                    </div>
                    <span className="text-xs font-mono text-muted-foreground">
                      {q.completed_items}/{q.total_items}
                    </span>
                  </div>
                  <span className="text-xs text-muted-foreground font-mono mt-1 block">
                    {q.queue_type
                      .replace("refine_", "精炼·")
                      .replace("expand_", "扩展·")}
                  </span>
                </button>
              );
            })}
          </div>
        ) : (
          <div className="space-y-2">
            {/* Dataset info card */}
            {datasetId && datasetInfo && (
              <div className="p-3 rounded-lg border border-border bg-secondary/30 space-y-2">
                <div className="flex items-center justify-between">
                  <Badge
                    variant="outline"
                    className={`text-xs font-mono ${
                      datasetInfo.dataset_type === "train"
                        ? "border-blue-500/40 text-blue-400"
                        : "border-red-500/40 text-red-400"
                    }`}
                  >
                    {datasetInfo.dataset_type}
                  </Badge>
                  <span className="text-xs font-mono text-muted-foreground">
                    {datasetInfo.image_count} 张
                  </span>
                </div>
                <p className="text-sm font-mono truncate">{datasetInfo.name}</p>
              </div>
            )}

            {/* Image list */}
            {pageData?.items && pageData.items.length > 0 ? (
              <div className="space-y-0.5">
                <p className="text-xs text-muted-foreground font-mono px-1 mb-1.5">
                  图像列表 ({currentIndex + 1}/{totalCount})
                </p>
                {pageData.items.map((img: ImageBrief, idx: number) => {
                  const globalIdx = (currentPage - 1) * PAGE_SIZE + idx;
                  const isCurrent = globalIdx === currentIndex;
                  return (
                    <button
                      key={img.id}
                      onClick={() => onGoToIndex(globalIdx)}
                      className={`w-full flex items-center gap-2.5 px-2 py-1.5 rounded-lg text-left transition-all ${
                        isCurrent
                          ? "bg-[var(--color-neon-cyan)]/10 border border-[var(--color-neon-cyan)]/30"
                          : "border border-transparent hover:bg-secondary"
                      }`}
                    >
                      <img
                        src={imagesApi.imageFileUrl(projectId, img.id)}
                        alt=""
                        className="w-12 h-12 rounded-lg object-cover bg-muted shrink-0"
                        loading="lazy"
                      />
                      <div className="flex-1 min-w-0">
                        <p
                          className={`text-xs font-mono truncate ${
                            isCurrent
                              ? "text-[var(--color-neon-cyan)]"
                              : "text-foreground"
                          }`}
                        >
                          {img.filename || `#${globalIdx + 1}`}
                        </p>
                        <p
                          className={`text-xs font-mono mt-0.5 ${
                            img.status === "labeled"
                              ? "text-[var(--color-neon-green)]"
                              : img.status === "ignored"
                                ? "text-muted-foreground"
                                : "text-[var(--color-neon-yellow)]"
                          }`}
                        >
                          {img.status === "labeled"
                            ? "已标注"
                            : img.status === "ignored"
                              ? "已忽略"
                              : "未标注"}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            ) : !isLoading ? (
              <div className="text-center py-6 text-muted-foreground">
                <p className="text-xs font-mono">暂无图像</p>
              </div>
            ) : null}
          </div>
        )}
      </ScrollArea>

      {/* Footer */}
      {hasQueues ? (
        <div className="px-3 py-2.5 border-t border-[var(--border)]">
          <div className="flex items-center justify-between text-xs font-mono text-muted-foreground mb-1">
            <span>总进度</span>
            <span>
              {queueTotals.completed}/{queueTotals.total}
            </span>
          </div>
          <div className="h-1.5 bg-muted rounded-full overflow-hidden">
            <div
              className="h-full bg-[var(--color-neon-cyan)] rounded-full transition-all"
              style={{
                width: `${
                  queueTotals.total > 0
                    ? (queueTotals.completed / queueTotals.total) * 100
                    : 0
                }%`,
              }}
            />
          </div>
        </div>
      ) : totalCount > 0 ? (
        <div className="px-3 py-2.5 border-t border-[var(--border)]">
          <div className="flex items-center justify-between text-xs font-mono text-muted-foreground">
            <span>
              {currentIndex + 1} / {totalCount}
            </span>
            {imageStats && (
              <span className="text-[var(--color-neon-green)]">
                {imageStats.labeled} 已标
              </span>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
