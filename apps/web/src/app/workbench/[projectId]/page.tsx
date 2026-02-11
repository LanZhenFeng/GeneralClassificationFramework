"use client";

import { use, useState, useEffect, useCallback, useRef } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient, keepPreviousData } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Separator } from "@/components/ui/separator";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { CyberLogo } from "@/components/cyber-logo";
import {
  projectsApi,
  imagesApi,
  annotationsApi,
  trainingApi,
  alApi,
  type ImageBrief,
  type PredictionData,
  type QueueData,
  type QueueItemData,
} from "@/lib/api";
import { useAppStore } from "@/stores/app-store";

export default function WorkbenchPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = use(params);
  const searchParams = useSearchParams();
  const queryClient = useQueryClient();
  const shortcuts = useAppStore((s) => s.shortcuts);

  // --- URL parameters ---
  const datasetId = searchParams.get("dataset");
  const initialQueueId = searchParams.get("queue");
  const mode = searchParams.get("mode"); // "unlabeled"

  // --- State ---
  const [currentIndex, setCurrentIndex] = useState(0);
  const [selectedLabelId, setSelectedLabelId] = useState<string | null>(null);
  const [multilabelValues, setMultilabelValues] = useState<Record<string, boolean>>({});
  const [rotation, setRotation] = useState(0);
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const [isPanning, setIsPanning] = useState(false);
  const [panStart, setPanStart] = useState({ x: 0, y: 0 });
  const [activeQueueId, setActiveQueueId] = useState<string | null>(initialQueueId);
  const imgRef = useRef<HTMLImageElement>(null);
  const canvasRef = useRef<HTMLDivElement>(null);

  // --- Data queries ---
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.get(projectId),
  });

  const { data: labels } = useQuery({
    queryKey: ["project", projectId, "labels"],
    queryFn: () => projectsApi.listLabels(projectId),
    enabled: !!project,
  });

  // Queue list
  const { data: queues } = useQuery({
    queryKey: ["queues", projectId],
    queryFn: () => alApi.listQueues(projectId),
    enabled: !!project,
  });

  // Active queue items
  const { data: queueItems } = useQuery({
    queryKey: ["queue-items", projectId, activeQueueId],
    queryFn: () => alApi.getQueueItems(projectId, activeQueueId!),
    enabled: !!activeQueueId,
  });

  const { data: datasetInfo } = useQuery({
    queryKey: ["dataset-info", projectId, datasetId],
    queryFn: () => trainingApi.listDatasets(projectId).then(
      (list) => list.find((d) => d.id === datasetId) ?? null
    ),
    enabled: !!datasetId,
  });

  // --- Sliding window pagination ---
  const PAGE_SIZE = 100;
  const currentPage = Math.floor(currentIndex / PAGE_SIZE) + 1;
  const indexInPage = currentIndex % PAGE_SIZE;

  const fetchPage = useCallback(
    (page: number) => {
      if (datasetId) {
        return trainingApi.getDatasetImages(projectId, datasetId, { page, page_size: PAGE_SIZE });
      }
      if (mode === "unlabeled") {
        return imagesApi.listImages(projectId, { page, page_size: PAGE_SIZE, status: "unlabeled" });
      }
      return imagesApi.listImages(projectId, { page, page_size: PAGE_SIZE });
    },
    [projectId, datasetId, mode],
  );

  // Use queue-based navigation if active queue, otherwise page-based
  const isQueueMode = !!activeQueueId && queueItems && queueItems.length > 0;

  const { data: pageData, isLoading: imagesLoading, isPlaceholderData } = useQuery({
    queryKey: ["workbench-page", projectId, datasetId, mode, currentPage],
    queryFn: () => fetchPage(currentPage),
    placeholderData: keepPreviousData,
    enabled: !isQueueMode,
  });

  const totalInSource = isQueueMode
    ? queueItems?.length ?? 0
    : pageData?.total ?? 0;
  const totalPages = Math.ceil(totalInSource / PAGE_SIZE);

  // Prefetch
  useQuery({
    queryKey: ["workbench-page", projectId, datasetId, mode, currentPage + 1],
    queryFn: () => fetchPage(currentPage + 1),
    enabled: !isQueueMode && currentPage < totalPages,
  });

  // Current image (from queue or page data)
  const currentImage: ImageBrief | null = isQueueMode
    ? queueItems?.[currentIndex]
      ? {
          id: queueItems[currentIndex].image_id,
          filename: queueItems[currentIndex].filename ?? "",
          status: queueItems[currentIndex].status === "completed" ? "labeled" : "unlabeled",
          width: null,
          height: null,
          format: null,
        }
      : null
    : pageData?.items?.[indexInPage] ?? null;

  // Prediction for current image
  const { data: predictions } = useQuery({
    queryKey: ["predictions", projectId, currentImage?.id],
    queryFn: () => trainingApi.listPredictions(projectId, { image_id: currentImage!.id, page_size: 1 }),
    enabled: !!currentImage,
  });

  const currentPrediction = predictions?.items?.[0] ?? null;

  // Current annotation
  const { data: currentAnnotations } = useQuery({
    queryKey: ["annotations", projectId, currentImage?.id],
    queryFn: () => annotationsApi.list(projectId, currentImage?.id),
    enabled: !!currentImage,
  });

  const { data: imageStats } = useQuery({
    queryKey: ["image-stats", projectId],
    queryFn: () => imagesApi.getStats(projectId),
  });

  // --- Mutations ---
  const annotateMutation = useMutation({
    mutationFn: (data: {
      label_id?: string;
      label_values?: Record<string, boolean>;
      is_ignored?: boolean;
    }) => annotationsApi.annotate(projectId, currentImage!.id, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["annotations", projectId, currentImage?.id] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
      queryClient.invalidateQueries({ queryKey: ["workbench-page", projectId] });
      if (activeQueueId && queueItems?.[currentIndex]) {
        // Mark queue item as completed
        alApi.updateQueueItem(projectId, activeQueueId, queueItems[currentIndex].id, { status: "completed" });
        queryClient.invalidateQueries({ queryKey: ["queue-items", projectId, activeQueueId] });
        queryClient.invalidateQueries({ queryKey: ["queues", projectId] });
      }
    },
  });

  // --- Navigation ---
  const resetView = useCallback(() => {
    setRotation(0);
    setZoom(1);
    setPan({ x: 0, y: 0 });
    setSelectedLabelId(null);
    setMultilabelValues({});
  }, []);

  const goNext = useCallback(() => {
    if (currentIndex < totalInSource - 1) {
      setCurrentIndex((i) => i + 1);
      resetView();
    }
  }, [currentIndex, totalInSource, resetView]);

  const goPrev = useCallback(() => {
    if (currentIndex > 0) {
      setCurrentIndex((i) => i - 1);
      resetView();
    }
  }, [currentIndex, resetView]);

  const confirmAndNext = useCallback(() => {
    if (!currentImage) return;
    if (project?.task_type === "multilabel") {
      const active = Object.entries(multilabelValues).filter(([, v]) => v);
      if (active.length > 0) {
        annotateMutation.mutate({ label_values: multilabelValues });
      }
    } else if (selectedLabelId) {
      annotateMutation.mutate({ label_id: selectedLabelId });
    }
    setTimeout(goNext, 80);
  }, [currentImage, project, selectedLabelId, multilabelValues, annotateMutation, goNext]);

  const markIgnore = useCallback(() => {
    if (!currentImage) return;
    annotateMutation.mutate({ is_ignored: true });
    setTimeout(goNext, 80);
  }, [currentImage, annotateMutation, goNext]);

  // --- Gesture: Pan (drag) ---
  const handleMouseDown = useCallback((e: React.MouseEvent) => {
    if (e.button !== 0) return;
    setIsPanning(true);
    setPanStart({ x: e.clientX - pan.x, y: e.clientY - pan.y });
  }, [pan]);

  const handleMouseMove = useCallback((e: React.MouseEvent) => {
    if (!isPanning) return;
    setPan({ x: e.clientX - panStart.x, y: e.clientY - panStart.y });
  }, [isPanning, panStart]);

  const handleMouseUp = useCallback(() => {
    setIsPanning(false);
  }, []);

  // --- Gesture: Wheel zoom (mouse + trackpad pinch) ---
  const handleWheel = useCallback((e: React.WheelEvent) => {
    e.preventDefault();
    if (e.ctrlKey) {
      // Pinch-to-zoom on trackpad
      setZoom((z) => Math.max(0.1, Math.min(10, z - e.deltaY * 0.01)));
    } else {
      // Regular scroll → zoom
      const delta = e.deltaY > 0 ? -0.1 : 0.1;
      setZoom((z) => Math.max(0.1, Math.min(10, z + delta)));
    }
  }, []);

  // --- Keyboard shortcuts ---
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;

      if (labels) {
        for (let i = 0; i < Math.min(9, labels.length); i++) {
          if (e.key === shortcuts[`label.${i + 1}`] || e.key === String(i + 1)) {
            e.preventDefault();
            const label = labels[i];
            if (project?.task_type === "multilabel") {
              setMultilabelValues((prev) => ({ ...prev, [label.id]: !prev[label.id] }));
            } else {
              setSelectedLabelId(label.id);
            }
            return;
          }
        }
      }

      if (e.key === " " || e.key === "Enter") { e.preventDefault(); confirmAndNext(); }
      else if (e.key === "ArrowRight" || e.key === "d" || e.key === "D") { e.preventDefault(); goNext(); }
      else if (e.key === "ArrowLeft" || e.key === "a" || e.key === "A") { e.preventDefault(); goPrev(); }
      else if (e.key === "x" || e.key === "X") { e.preventDefault(); markIgnore(); }
      else if (e.key === "r" || e.key === "R") { e.preventDefault(); setRotation((r) => (r + 90) % 360); }
      else if (e.key === "f" || e.key === "F") { e.preventDefault(); resetView(); }
      else if (e.key === "+" || e.key === "=") { e.preventDefault(); setZoom((z) => Math.min(10, z + 0.25)); }
      else if (e.key === "-") { e.preventDefault(); setZoom((z) => Math.max(0.1, z - 0.25)); }
    };

    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [labels, project, shortcuts, confirmAndNext, goNext, goPrev, markIgnore, resetView]);

  // Source name
  const sourceName = activeQueueId
    ? queues?.find((q: QueueData) => q.id === activeQueueId)?.name ?? "标注队列"
    : datasetId
      ? datasetInfo
        ? `${datasetInfo.dataset_type === "train" ? "训练集" : "测试集"} · ${datasetInfo.name}`
        : "数据集"
      : mode === "unlabeled"
        ? "未标注池"
        : "全部图像";

  // Queue context for current item
  const currentQueueItem = isQueueMode ? queueItems?.[currentIndex] : null;

  return (
    <div className="h-screen flex flex-col bg-[var(--background)] overflow-hidden">
      {/* ====== Header ====== */}
      <header className="h-11 glass border-b border-[var(--border)] flex items-center justify-between px-4 shrink-0">
        <div className="flex items-center gap-3">
          <Link href={`/projects/${projectId}`}>
            <CyberLogo size="sm" />
          </Link>
          <Separator orientation="vertical" className="h-5" />
          <span className="text-sm font-mono text-muted-foreground truncate max-w-[120px]">
            {project?.name || "..."}
          </span>
          <Separator orientation="vertical" className="h-5" />
          <Badge
            variant="outline"
            className="text-xs font-mono border-[var(--color-neon-magenta)]/40 text-[var(--color-neon-magenta)] px-2.5"
          >
            {sourceName}
          </Badge>
          <span className="text-xs font-mono text-muted-foreground">
            {totalInSource > 0 ? `${currentIndex + 1}/${totalInSource}` : "—"}
          </span>
        </div>
        <div className="flex items-center gap-4">
          {imageStats && (
            <div className="flex items-center gap-2 text-xs font-mono">
              <span className="text-[var(--color-neon-green)]">{imageStats.labeled} 已标</span>
              <span className="text-[var(--color-neon-yellow)]">{imageStats.unlabeled} 待标</span>
            </div>
          )}
          {(zoom !== 1 || rotation !== 0) && (
            <span className="text-xs font-mono text-muted-foreground/60">
              {zoom !== 1 && `${Math.round(zoom * 100)}%`}
              {rotation !== 0 && ` ${rotation}°`}
            </span>
          )}
          <Link href={`/projects/${projectId}`}>
            <Button size="sm" variant="outline" className="text-xs font-mono h-7">退出</Button>
          </Link>
        </div>
      </header>

      {/* ====== Three-column layout ====== */}
      <div className="flex-1 flex overflow-hidden">

        {/* ===== Left: Queue Navigator / Dataset Browser ===== */}
        <div className="w-[220px] glass border-r border-[var(--border)] flex flex-col shrink-0">
          {/* Header */}
          <div className="px-3 py-2.5 border-b border-[var(--border)]">
            {queues && queues.length > 0 ? (
              <h3 className="text-xs font-mono font-semibold text-muted-foreground">标注队列</h3>
            ) : datasetId && datasetInfo ? (
              <div>
                <h3 className="text-xs font-mono font-semibold text-muted-foreground">
                  {datasetInfo.dataset_type === "train" ? "训练集" : "测试集"}
                </h3>
                <p className="text-[10px] text-muted-foreground truncate">{datasetInfo.name}</p>
              </div>
            ) : (
              <h3 className="text-xs font-mono font-semibold text-muted-foreground">
                {mode === "unlabeled" ? "未标注池" : "图像列表"}
              </h3>
            )}
          </div>

          <ScrollArea className="flex-1 p-2">
            {/* Mode A: Queue list */}
            {queues && queues.length > 0 ? (
              <div className="space-y-1.5">
                {/* Option to exit queue mode and browse dataset directly */}
                {datasetId && (
                  <button
                    onClick={() => {
                      setActiveQueueId(null);
                      setCurrentIndex(0);
                      resetView();
                    }}
                    className={`w-full text-left p-2 rounded-lg transition-all text-xs font-mono ${
                      !activeQueueId
                        ? "bg-secondary/80 border border-border text-foreground"
                        : "border border-transparent hover:bg-secondary text-muted-foreground"
                    }`}
                  >
                    全部图像 ({totalInSource})
                  </button>
                )}
                {queues.map((q: QueueData) => {
                  const isActive = activeQueueId === q.id;
                  const progress = q.total_items > 0 ? (q.completed_items / q.total_items) * 100 : 0;
                  const isDone = progress >= 100;
                  return (
                    <button
                      key={q.id}
                      onClick={() => {
                        setActiveQueueId(q.id);
                        setCurrentIndex(0);
                        resetView();
                      }}
                      className={`w-full text-left p-2.5 rounded-lg transition-all ${
                        isActive
                          ? "bg-[var(--color-neon-cyan)]/10 border border-[var(--color-neon-cyan)]/30"
                          : isDone
                            ? "bg-[var(--color-neon-green)]/5 border border-[var(--color-neon-green)]/20 opacity-60"
                            : "border border-transparent hover:bg-secondary"
                      }`}
                    >
                      <div className="flex items-center justify-between mb-1">
                        <span className={`text-xs font-mono truncate ${
                          isActive ? "text-[var(--color-neon-cyan)]" : isDone ? "text-[var(--color-neon-green)]" : "text-foreground"
                        }`}>
                          {isDone ? "✓ " : isActive ? "▶ " : ""}{q.name}
                        </span>
                      </div>
                      <div className="flex items-center gap-2">
                        <div className="flex-1 h-1 bg-muted rounded-full overflow-hidden">
                          <div
                            className={`h-full rounded-full transition-all ${
                              isDone ? "bg-[var(--color-neon-green)]" : "bg-[var(--color-neon-cyan)]"
                            }`}
                            style={{ width: `${progress}%` }}
                          />
                        </div>
                        <span className="text-[10px] font-mono text-muted-foreground">
                          {q.completed_items}/{q.total_items}
                        </span>
                      </div>
                      <span className="text-[10px] text-muted-foreground font-mono mt-0.5 block">
                        {q.queue_type.replace("refine_", "精炼·").replace("expand_", "扩展·")}
                      </span>
                    </button>
                  );
                })}
              </div>
            ) : (
              /* Mode B: Dataset / image browser (no queues) */
              <div className="space-y-2">
                {/* Dataset info card */}
                {datasetId && datasetInfo && (
                  <div className="p-2.5 rounded-lg border border-border bg-secondary/30 space-y-1.5">
                    <div className="flex items-center justify-between">
                      <Badge variant="outline" className={`text-[10px] font-mono ${
                        datasetInfo.dataset_type === "train"
                          ? "border-blue-500/40 text-blue-400"
                          : "border-red-500/40 text-red-400"
                      }`}>
                        {datasetInfo.dataset_type}
                      </Badge>
                      <span className="text-[10px] font-mono text-muted-foreground">
                        {datasetInfo.image_count} 张
                      </span>
                    </div>
                    <p className="text-xs font-mono truncate">{datasetInfo.name}</p>
                  </div>
                )}

                {/* Image thumbnail list */}
                {pageData?.items && pageData.items.length > 0 ? (
                  <div className="space-y-0.5">
                    <p className="text-[10px] text-muted-foreground font-mono px-1 mb-1">
                      图像列表 ({currentIndex + 1}/{totalInSource})
                    </p>
                    {pageData.items.map((img: ImageBrief, idx: number) => {
                      const globalIdx = (currentPage - 1) * PAGE_SIZE + idx;
                      const isCurrent = globalIdx === currentIndex;
                      return (
                        <button
                          key={img.id}
                          onClick={() => {
                            setCurrentIndex(globalIdx);
                            resetView();
                          }}
                          className={`w-full flex items-center gap-2 px-2 py-1.5 rounded text-left transition-all ${
                            isCurrent
                              ? "bg-[var(--color-neon-cyan)]/10 border border-[var(--color-neon-cyan)]/30"
                              : "border border-transparent hover:bg-secondary"
                          }`}
                        >
                          <img
                            src={imagesApi.imageFileUrl(projectId, img.id)}
                            alt=""
                            className="w-8 h-8 rounded object-cover bg-muted shrink-0"
                            loading="lazy"
                          />
                          <div className="flex-1 min-w-0">
                            <p className={`text-[10px] font-mono truncate ${
                              isCurrent ? "text-[var(--color-neon-cyan)]" : "text-foreground"
                            }`}>
                              {img.filename || `#${globalIdx + 1}`}
                            </p>
                            <p className={`text-[9px] font-mono ${
                              img.status === "labeled" ? "text-[var(--color-neon-green)]"
                                : img.status === "ignored" ? "text-muted-foreground"
                                  : "text-[var(--color-neon-yellow)]"
                            }`}>
                              {img.status === "labeled" ? "已标注" : img.status === "ignored" ? "已忽略" : "未标注"}
                            </p>
                          </div>
                        </button>
                      );
                    })}
                  </div>
                ) : !imagesLoading ? (
                  <div className="text-center py-6 text-muted-foreground">
                    <p className="text-xs font-mono">暂无图像</p>
                  </div>
                ) : null}
              </div>
            )}
          </ScrollArea>

          {/* Footer: Total progress (queues) or page info (dataset) */}
          {queues && queues.length > 0 ? (
            <div className="px-3 py-2 border-t border-[var(--border)]">
              <div className="flex items-center justify-between text-[10px] font-mono text-muted-foreground mb-1">
                <span>总进度</span>
                <span>
                  {queues.reduce((s: number, q: QueueData) => s + q.completed_items, 0)}/
                  {queues.reduce((s: number, q: QueueData) => s + q.total_items, 0)}
                </span>
              </div>
              <div className="h-1.5 bg-muted rounded-full overflow-hidden">
                <div
                  className="h-full bg-[var(--color-neon-cyan)] rounded-full transition-all"
                  style={{
                    width: `${
                      queues.reduce((s: number, q: QueueData) => s + q.total_items, 0) > 0
                        ? (queues.reduce((s: number, q: QueueData) => s + q.completed_items, 0) /
                            queues.reduce((s: number, q: QueueData) => s + q.total_items, 0)) *
                          100
                        : 0
                    }%`,
                  }}
                />
              </div>
            </div>
          ) : totalInSource > 0 ? (
            <div className="px-3 py-2 border-t border-[var(--border)]">
              <div className="flex items-center justify-between text-[10px] font-mono text-muted-foreground">
                <span>{currentIndex + 1} / {totalInSource}</span>
                {imageStats && (
                  <span className="text-[var(--color-neon-green)]">
                    {imageStats.labeled} 已标
                  </span>
                )}
              </div>
            </div>
          ) : null}
        </div>

        {/* ===== Center: Canvas ===== */}
        <div
          ref={canvasRef}
          className="flex-1 flex items-center justify-center bg-[#08080c] relative overflow-hidden cursor-grab active:cursor-grabbing"
          onWheel={handleWheel}
          onMouseDown={handleMouseDown}
          onMouseMove={handleMouseMove}
          onMouseUp={handleMouseUp}
          onMouseLeave={handleMouseUp}
        >
          {imagesLoading ? (
            <div className="text-muted-foreground font-mono text-sm animate-pulse">加载中...</div>
          ) : currentImage ? (
            <>
              <img
                ref={imgRef}
                src={imagesApi.imageFileUrl(projectId, currentImage.id)}
                alt={currentImage.filename}
                className="max-w-full max-h-full object-contain transition-transform duration-150 select-none"
                style={{
                  transform: `translate(${pan.x}px, ${pan.y}px) scale(${zoom}) rotate(${rotation}deg)`,
                }}
                draggable={false}
              />
              {isPlaceholderData && (
                <div className="absolute inset-0 bg-black/20 flex items-center justify-center z-10 pointer-events-none">
                  <span className="text-xs font-mono text-muted-foreground animate-pulse">加载中...</span>
                </div>
              )}
              {/* Image status badge */}
              <div className="absolute top-3 left-3 flex gap-1.5">
                <Badge
                  variant="outline"
                  className={`text-[10px] font-mono backdrop-blur-sm ${
                    currentImage.status === "labeled"
                      ? "border-[var(--color-neon-green)]/50 text-[var(--color-neon-green)] bg-black/40"
                      : currentImage.status === "ignored"
                        ? "border-muted-foreground/30 text-muted-foreground bg-black/40"
                        : "border-[var(--color-neon-yellow)]/50 text-[var(--color-neon-yellow)] bg-black/40"
                  }`}
                >
                  {currentImage.status === "labeled" ? "已标注" : currentImage.status === "ignored" ? "已忽略" : "未标注"}
                </Badge>
                {currentImage.filename && (
                  <Badge variant="outline" className="text-[10px] font-mono text-muted-foreground border-muted-foreground/20 bg-black/40 backdrop-blur-sm">
                    {currentImage.filename}
                  </Badge>
                )}
              </div>
            </>
          ) : (
            <div className="text-center space-y-3 text-muted-foreground">
              <p className="text-5xl opacity-15">🖼</p>
              <p className="font-mono text-sm">
                {activeQueueId ? "队列已清空" : datasetId ? "该数据集暂无图像" : mode === "unlabeled" ? "全部标注完成!" : "暂无图像"}
              </p>
              <Link href={`/projects/${projectId}`}>
                <Button variant="outline" size="sm" className="font-mono text-xs mt-2">返回项目</Button>
              </Link>
            </div>
          )}
        </div>

        {/* ===== Right: Annotation + AL Context ===== */}
        <div className="w-[260px] glass border-l border-[var(--border)] flex flex-col shrink-0">
          {/* Label selection */}
          <div className="px-3 py-2.5 border-b border-[var(--border)]">
            <h3 className="text-sm font-mono font-semibold text-[var(--color-neon-cyan)]">标签</h3>
            <p className="text-[10px] text-muted-foreground mt-0.5">
              {project?.task_type === "multilabel" ? "数字键切换 · Space确认" : "数字键选择 · Space确认"}
            </p>
          </div>

          <ScrollArea className="flex-1 px-2 py-2">
            {labels && labels.length > 0 ? (
              <div className="space-y-1">
                {labels.map((label, idx) => {
                  const isSelected =
                    project?.task_type === "multilabel"
                      ? multilabelValues[label.id]
                      : selectedLabelId === label.id;
                  // Find prediction confidence for this label
                  const predConf = currentPrediction?.probabilities?.[label.name] ?? null;
                  const isPredicted = currentPrediction?.predicted_label === label.name;
                  return (
                    <Tooltip key={label.id}>
                      <TooltipTrigger asChild>
                        <button
                          onClick={() => {
                            if (project?.task_type === "multilabel") {
                              setMultilabelValues((prev) => ({ ...prev, [label.id]: !prev[label.id] }));
                            } else {
                              setSelectedLabelId(label.id);
                            }
                          }}
                          className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded text-sm font-mono transition-all text-left ${
                            isSelected
                              ? "bg-[var(--color-neon-cyan)]/15 border border-[var(--color-neon-cyan)]/50 text-[var(--color-neon-cyan)]"
                              : "border border-transparent hover:bg-secondary text-foreground"
                          }`}
                        >
                          <div className="w-2.5 h-2.5 rounded-sm shrink-0" style={{ backgroundColor: label.color }} />
                          <span className="truncate text-xs flex-1">{label.name}</span>
                          {/* Model prediction confidence bar */}
                          {predConf !== null && (
                            <div className="w-10 h-1 bg-muted rounded-full overflow-hidden" title={`模型: ${(predConf * 100).toFixed(0)}%`}>
                              <div
                                className={`h-full rounded-full ${isPredicted ? "bg-[var(--color-neon-magenta)]" : "bg-muted-foreground/40"}`}
                                style={{ width: `${predConf * 100}%` }}
                              />
                            </div>
                          )}
                          <kbd className="text-[10px] text-muted-foreground bg-secondary px-1 rounded">{idx + 1}</kbd>
                        </button>
                      </TooltipTrigger>
                      <TooltipContent side="left">
                        <p>按 {idx + 1}{predConf !== null ? ` · 模型置信度: ${(predConf * 100).toFixed(1)}%` : ""}</p>
                      </TooltipContent>
                    </Tooltip>
                  );
                })}
              </div>
            ) : (
              <div className="text-center py-8 text-muted-foreground text-xs">
                <p>暂无标签</p>
                <Link href={`/projects/${projectId}`} className="text-[var(--color-neon-cyan)] underline text-[10px]">去添加</Link>
              </div>
            )}

            {/* Current annotation + history */}
            {currentAnnotations && currentAnnotations.length > 0 && (
              <div className="mt-3 pt-2 border-t border-[var(--border)] space-y-1.5">
                <p className="text-[10px] font-semibold text-muted-foreground">标注历史</p>
                {currentAnnotations.map((ann, idx) => (
                  <div
                    key={ann.id}
                    className={`flex items-center justify-between p-1.5 rounded text-[10px] font-mono ${
                      idx === 0 ? "bg-[var(--color-neon-cyan)]/5 border border-[var(--color-neon-cyan)]/20" : "bg-secondary/50"
                    }`}
                  >
                    <div className="flex items-center gap-1.5">
                      <span className={idx === 0 ? "text-[var(--color-neon-cyan)]" : "text-muted-foreground"}>
                        v{ann.version}
                      </span>
                      <Badge variant="outline" className="text-[9px] h-4">
                        {ann.is_ignored
                          ? "忽略"
                          : ann.label_id
                            ? labels?.find((l) => l.id === ann.label_id)?.name || "已标注"
                            : "多标签"}
                      </Badge>
                    </div>
                    {idx === 0 && (
                      <span className="text-[9px] text-[var(--color-neon-cyan)]">当前</span>
                    )}
                  </div>
                ))}
              </div>
            )}

            {/* Image metadata */}
            {currentImage && (
              <div className="mt-3 pt-2 border-t border-[var(--border)] space-y-1">
                <p className="text-[10px] font-semibold text-muted-foreground">图像信息</p>
                <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 text-[10px] font-mono text-muted-foreground">
                  {currentImage.filename && (
                    <>
                      <span>文件名</span>
                      <span className="truncate text-foreground" title={currentImage.filename}>{currentImage.filename}</span>
                    </>
                  )}
                  {currentImage.width && currentImage.height && (
                    <>
                      <span>尺寸</span>
                      <span className="text-foreground">{currentImage.width} x {currentImage.height}</span>
                    </>
                  )}
                  {currentImage.format && (
                    <>
                      <span>格式</span>
                      <span className="text-foreground uppercase">{currentImage.format}</span>
                    </>
                  )}
                  <span>状态</span>
                  <span className={
                    currentImage.status === "labeled" ? "text-[var(--color-neon-green)]"
                      : currentImage.status === "ignored" ? "text-muted-foreground"
                        : "text-[var(--color-neon-yellow)]"
                  }>
                    {currentImage.status === "labeled" ? "已标注" : currentImage.status === "ignored" ? "已忽略" : "未标注"}
                  </span>
                </div>
              </div>
            )}

            {/* AL Context: Why was this image selected? */}
            {currentPrediction && (
              <div className="mt-3 pt-2 border-t border-[var(--border)] space-y-2">
                <p className="text-[10px] font-semibold text-muted-foreground">模型预测</p>
                <div className="p-2 rounded bg-secondary/50 space-y-1.5">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-mono">{currentPrediction.predicted_label}</span>
                    <span className="text-xs font-mono text-[var(--color-neon-magenta)]">
                      {(currentPrediction.confidence * 100).toFixed(1)}%
                    </span>
                  </div>
                  {/* Probability distribution */}
                  {currentPrediction.probabilities && (
                    <div className="space-y-0.5">
                      {Object.entries(currentPrediction.probabilities)
                        .sort(([, a], [, b]) => b - a)
                        .slice(0, 5)
                        .map(([name, prob]) => (
                          <div key={name} className="flex items-center gap-2">
                            <span className="text-[10px] font-mono w-14 truncate text-muted-foreground">{name}</span>
                            <div className="flex-1 h-1 bg-muted rounded-full overflow-hidden">
                              <div
                                className="h-full bg-[var(--color-neon-magenta)]/60 rounded-full"
                                style={{ width: `${prob * 100}%` }}
                              />
                            </div>
                            <span className="text-[9px] font-mono text-muted-foreground w-8 text-right">
                              {(prob * 100).toFixed(0)}%
                            </span>
                          </div>
                        ))}
                    </div>
                  )}
                  {/* Uncertainty scores */}
                  {currentPrediction.uncertainty_entropy != null && (
                    <div className="flex items-center gap-3 text-[9px] text-muted-foreground font-mono pt-1 border-t border-border/50">
                      <span>熵: {currentPrediction.uncertainty_entropy.toFixed(3)}</span>
                      {currentPrediction.uncertainty_margin != null && (
                        <span>margin: {currentPrediction.uncertainty_margin.toFixed(3)}</span>
                      )}
                    </div>
                  )}
                </div>
              </div>
            )}

            {/* Queue context */}
            {currentQueueItem && (
              <div className="mt-3 pt-2 border-t border-[var(--border)] space-y-1">
                <p className="text-[10px] font-semibold text-muted-foreground">选中原因</p>
                <div className="p-2 rounded bg-[var(--color-neon-yellow)]/5 border border-[var(--color-neon-yellow)]/10">
                  <p className="text-[10px] text-muted-foreground">
                    {queues?.find((q: QueueData) => q.id === activeQueueId)?.queue_type.includes("contradiction")
                      ? "模型预测与当前标注矛盾 — 可能是标注错误"
                      : queues?.find((q: QueueData) => q.id === activeQueueId)?.queue_type.includes("low_conf")
                        ? "模型对此样本非常不确定"
                        : queues?.find((q: QueueData) => q.id === activeQueueId)?.queue_type.includes("entropy")
                          ? "模型预测概率分散（高熵）"
                          : queues?.find((q: QueueData) => q.id === activeQueueId)?.queue_type.includes("uncertainty")
                            ? "模型不确定性采样选中"
                            : queues?.find((q: QueueData) => q.id === activeQueueId)?.queue_type.includes("balance")
                              ? "平衡采样：补充少数类样本"
                              : "采样选中"}
                  </p>
                  <p className="text-[9px] font-mono text-muted-foreground mt-1">
                    优先级: {currentQueueItem.priority.toFixed(3)}
                  </p>
                </div>
              </div>
            )}

            {/* Existing annotation vs prediction comparison (refine mode) */}
            {currentAnnotations && currentAnnotations.length > 0 && currentPrediction && (
              <div className="mt-3 pt-2 border-t border-[var(--border)] space-y-1">
                <p className="text-[10px] font-semibold text-muted-foreground">标注 vs 预测</p>
                <div className="grid grid-cols-2 gap-1.5">
                  <div className="p-1.5 rounded bg-secondary text-center">
                    <p className="text-[9px] text-muted-foreground">当前标注</p>
                    <p className="text-xs font-mono">
                      {currentAnnotations[0].is_ignored
                        ? "忽略"
                        : labels?.find((l) => l.id === currentAnnotations[0].label_id)?.name || "—"}
                    </p>
                  </div>
                  <div className="p-1.5 rounded bg-secondary text-center">
                    <p className="text-[9px] text-muted-foreground">模型预测</p>
                    <p className="text-xs font-mono text-[var(--color-neon-magenta)]">
                      {currentPrediction.predicted_label}
                    </p>
                  </div>
                </div>
              </div>
            )}
          </ScrollArea>

          {/* Action buttons */}
          <div className="px-2 py-2 border-t border-[var(--border)] space-y-1.5">
            <Button
              onClick={confirmAndNext}
              className="w-full bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)]/80 font-mono text-xs h-8"
              disabled={!currentImage}
            >
              确认并下一张 (Space)
            </Button>
            <div className="flex gap-1.5">
              <Button variant="outline" size="sm" className="flex-1 text-[10px] font-mono h-7" onClick={goPrev} disabled={currentIndex <= 0}>←</Button>
              <Button variant="outline" size="sm" className="flex-1 text-[10px] font-mono h-7 text-[var(--color-neon-orange)]" onClick={markIgnore} disabled={!currentImage}>忽略(X)</Button>
              <Button variant="outline" size="sm" className="flex-1 text-[10px] font-mono h-7" onClick={goNext} disabled={currentIndex >= totalInSource - 1}>→</Button>
            </div>
            <div className="text-[9px] text-muted-foreground/60 text-center pt-0.5">
              R旋转 · +/-缩放 · F重置 · 滚轮缩放 · 拖拽平移
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
