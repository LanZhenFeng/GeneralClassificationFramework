"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ZoomIn, ZoomOut, RotateCw, Maximize, RefreshCw, AlertTriangle } from "lucide-react";
import Link from "next/link";
import type { CanvasTransform } from "@/hooks/use-canvas-gestures";

interface CanvasViewerProps {
  projectId: string;
  imageUrl: string | null;
  imageStatus?: string;
  filename?: string;
  isLoading?: boolean;
  isImageLoading?: boolean;
  isImageError?: boolean;
  transform: CanvasTransform;
  containerRef: React.RefObject<HTMLDivElement | null>;
  onImageLoad?: (w: number, h: number) => void;
  onRetry?: () => void;
  retryKey?: number; // incremented on retry to force <img> re-fetch
  // View controls
  onZoomIn?: () => void;
  onZoomOut?: () => void;
  onRotate?: () => void;
  onFitToView?: () => void;
  // Empty state
  emptyMessage?: string;
  activeQueueId?: string | null;
  datasetId?: string | null;
  mode?: string | null;
  // Confirm feedback
  showConfirmFeedback?: boolean;
  showNeedLabelHint?: boolean;
}

export function CanvasViewer({
  projectId,
  imageUrl,
  imageStatus,
  filename,
  isLoading,
  isImageLoading,
  isImageError,
  transform,
  containerRef,
  onImageLoad,
  onRetry,
  retryKey = 0,
  onZoomIn,
  onZoomOut,
  onRotate,
  onFitToView,
  emptyMessage,
  activeQueueId,
  datasetId,
  mode,
  showConfirmFeedback,
  showNeedLabelHint,
}: CanvasViewerProps) {
  const [imgLoaded, setImgLoaded] = useState(false);
  const prevUrlRef = useRef<string | null>(null);

  // Reset imgLoaded when URL changes to prevent flash at wrong position
  useEffect(() => {
    if (imageUrl !== prevUrlRef.current) {
      setImgLoaded(false);
      prevUrlRef.current = imageUrl;
    }
  }, [imageUrl]);

  const handleImgLoad = useCallback(
    (e: React.SyntheticEvent<HTMLImageElement>) => {
      const img = e.currentTarget;
      setImgLoaded(true);
      onImageLoad?.(img.naturalWidth, img.naturalHeight);
    },
    [onImageLoad]
  );

  const handleImgError = useCallback(() => {
    setImgLoaded(false);
  }, []);

  const showImage = imageUrl && !isLoading;
  const hasTransform = transform.scale !== 1 || transform.rotation !== 0;

  return (
    <div
      ref={containerRef}
      className="flex-1 flex items-center justify-center bg-[#08080c] relative overflow-hidden cursor-grab active:cursor-grabbing touch-none select-none"
    >
      {/* Main content */}
      {isLoading ? (
        <div className="flex flex-col items-center gap-3">
          <div className="w-16 h-16 rounded-lg bg-muted/30 animate-pulse" />
          <span className="text-muted-foreground font-mono text-sm animate-pulse">
            加载中...
          </span>
        </div>
      ) : showImage ? (
        <>
          {/* Two-layer transform: outer = translate+scale (origin 0,0), inner = rotate */}
          <div
            className="absolute top-0 left-0"
            style={{
              transform: `translate(${transform.x}px, ${transform.y}px) scale(${transform.scale})`,
              transformOrigin: "0 0",
              willChange: "transform",
            }}
          >
            <img
              src={retryKey > 0 ? `${imageUrl}${imageUrl!.includes("?") ? "&" : "?"}_r=${retryKey}` : imageUrl!}
              alt={filename || ""}
              className="select-none"
              style={{
                transform: `rotate(${transform.rotation}deg)`,
                opacity: imgLoaded && !isImageLoading ? 1 : 0,
                transition: "opacity 200ms ease",
              }}
              draggable={false}
              onLoad={handleImgLoad}
              onError={handleImgError}
            />
          </div>

          {/* Image loading skeleton overlay — show when EITHER preload or <img> hasn't finished */}
          {(isImageLoading || !imgLoaded) && (
            <div className="absolute inset-0 flex items-center justify-center z-10 pointer-events-none">
              <div className="flex flex-col items-center gap-3">
                <div className="w-20 h-20 rounded-lg bg-muted/20 animate-pulse" />
                <span className="text-xs font-mono text-muted-foreground animate-pulse">
                  图片加载中...
                </span>
              </div>
            </div>
          )}

          {/* Image error overlay */}
          {isImageError && (
            <div className="absolute inset-0 flex items-center justify-center z-10">
              <div className="flex flex-col items-center gap-3 p-6 rounded-xl glass">
                <AlertTriangle className="w-10 h-10 text-[var(--color-neon-orange)]" />
                <p className="text-sm font-mono text-muted-foreground">图片加载失败</p>
                {filename && (
                  <p className="text-xs font-mono text-muted-foreground/60 truncate max-w-[200px]">
                    {filename}
                  </p>
                )}
                {onRetry && (
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={onRetry}
                    className="font-mono text-xs mt-1"
                  >
                    <RefreshCw className="w-3 h-3 mr-1.5" />
                    重新加载
                  </Button>
                )}
              </div>
            </div>
          )}

          {/* Confirm feedback flash */}
          {showConfirmFeedback && (
            <div className="absolute top-4 right-4 z-20 pointer-events-none">
              <div className="flex items-center gap-2 px-3 py-1.5 rounded-lg bg-[var(--color-neon-green)]/20 border border-[var(--color-neon-green)]/40 backdrop-blur-sm animate-pulse">
                <span className="text-[var(--color-neon-green)] text-sm">✓</span>
                <span className="text-xs font-mono text-[var(--color-neon-green)]">已保存</span>
              </div>
            </div>
          )}

          {/* Need label hint */}
          {showNeedLabelHint && (
            <div className="absolute top-4 left-1/2 -translate-x-1/2 z-20 pointer-events-none animate-bounce">
              <div className="flex items-center gap-2 px-4 py-2 rounded-lg bg-[var(--color-neon-orange)]/15 border border-[var(--color-neon-orange)]/40 backdrop-blur-sm">
                <span className="text-[var(--color-neon-orange)] text-sm">!</span>
                <span className="text-xs font-mono text-[var(--color-neon-orange)]">请先选择标签</span>
              </div>
            </div>
          )}

          {/* Image status badge */}
          <div className="absolute top-3 left-3 flex gap-1.5 z-10 pointer-events-none">
            {imageStatus && (
              <Badge
                variant="outline"
                className={`text-xs font-mono backdrop-blur-sm ${
                  imageStatus === "labeled"
                    ? "border-[var(--color-neon-green)]/50 text-[var(--color-neon-green)] bg-black/50"
                    : imageStatus === "ignored"
                      ? "border-muted-foreground/30 text-muted-foreground bg-black/50"
                      : "border-[var(--color-neon-yellow)]/50 text-[var(--color-neon-yellow)] bg-black/50"
                }`}
              >
                {imageStatus === "labeled" ? "已标注" : imageStatus === "ignored" ? "已忽略" : "未标注"}
              </Badge>
            )}
            {filename && (
              <Badge
                variant="outline"
                className="text-xs font-mono text-muted-foreground border-muted-foreground/20 bg-black/50 backdrop-blur-sm max-w-[200px] truncate"
              >
                {filename}
              </Badge>
            )}
          </div>
        </>
      ) : (
        /* Empty state */
        <div className="text-center space-y-3 text-muted-foreground">
          <p className="text-5xl opacity-15">🖼</p>
          <p className="font-mono text-sm">
            {emptyMessage ||
              (activeQueueId
                ? "队列已清空"
                : datasetId
                  ? "该数据集暂无图像"
                  : mode === "unlabeled"
                    ? "全部标注完成!"
                    : "暂无图像")}
          </p>
          <Link href={`/projects/${projectId}`}>
            <Button variant="outline" size="sm" className="font-mono text-xs mt-2">
              返回项目
            </Button>
          </Link>
        </div>
      )}

      {/* Mini control bar (bottom right) */}
      {showImage && (
        <div className="absolute bottom-3 right-3 z-10 flex items-center gap-1 glass rounded-lg px-2 py-1">
          <button
            onClick={onZoomOut}
            className="p-1 rounded hover:bg-secondary transition-colors text-muted-foreground hover:text-foreground"
            title="缩小 (-)"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span className="text-xs font-mono text-muted-foreground min-w-[3rem] text-center">
            {Math.round(transform.scale * 100)}%
          </span>
          <button
            onClick={onZoomIn}
            className="p-1 rounded hover:bg-secondary transition-colors text-muted-foreground hover:text-foreground"
            title="放大 (+)"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <div className="w-px h-4 bg-border mx-1" />
          <button
            onClick={onRotate}
            className="p-1 rounded hover:bg-secondary transition-colors text-muted-foreground hover:text-foreground"
            title="旋转 90° (R)"
          >
            <RotateCw className="w-3.5 h-3.5" />
          </button>
          {hasTransform && (
            <span className="text-xs font-mono text-muted-foreground/60 ml-1">
              {transform.rotation > 0 ? `${transform.rotation}°` : ""}
            </span>
          )}
          <div className="w-px h-4 bg-border mx-1" />
          <button
            onClick={onFitToView}
            className="p-1 rounded hover:bg-secondary transition-colors text-muted-foreground hover:text-foreground"
            title="适配视口 (F)"
          >
            <Maximize className="w-3.5 h-3.5" />
          </button>
        </div>
      )}
    </div>
  );
}
