"use client";

import { use, useState, useCallback, useEffect } from "react";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  projectsApi,
  imagesApi,
  annotationsApi,
  trainingApi,
  type PredictionData,
} from "@/lib/api";

// Hooks
import { useCanvasGestures } from "@/hooks/use-canvas-gestures";
import { useImagePreload } from "@/hooks/use-image-preload";
import { useAnnotationFlow } from "@/hooks/use-annotation-flow";
import { useWorkbenchNavigation } from "@/hooks/use-workbench-navigation";
import { useWorkbenchKeyboard } from "@/hooks/use-workbench-keyboard";

// Components
import { WorkbenchHeader } from "@/components/workbench/workbench-header";
import { CanvasViewer } from "@/components/workbench/canvas-viewer";
import { LeftPanel } from "@/components/workbench/left-panel";
import { RightPanel } from "@/components/workbench/right-panel";
import { WorkbenchCommandPalette } from "@/components/workbench-command-palette";

export default function WorkbenchPage({
  params,
}: {
  params: Promise<{ projectId: string }>;
}) {
  const { projectId } = use(params);
  const searchParams = useSearchParams();
  const [cmdOpen, setCmdOpen] = useState(false);

  // URL parameters
  const datasetId = searchParams.get("dataset");
  const initialQueueId = searchParams.get("queue");
  const mode = searchParams.get("mode");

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

  const { data: imageStats } = useQuery({
    queryKey: ["image-stats", projectId],
    queryFn: () => imagesApi.getStats(projectId),
  });

  // --- Navigation hook ---
  const nav = useWorkbenchNavigation({
    projectId,
    datasetId,
    initialQueueId,
    mode,
  });

  // --- Prediction for current image ---
  const { data: predictions } = useQuery({
    queryKey: ["predictions", projectId, nav.currentImage?.id],
    queryFn: () =>
      trainingApi.listPredictions(projectId, {
        image_id: nav.currentImage!.id,
        page_size: 1,
      }),
    enabled: !!nav.currentImage,
  });
  const currentPrediction: PredictionData | null =
    predictions?.items?.[0] ?? null;

  // --- Current annotations ---
  const { data: currentAnnotations } = useQuery({
    queryKey: ["annotations", projectId, nav.currentImage?.id],
    queryFn: () => annotationsApi.list(projectId, nav.currentImage?.id),
    enabled: !!nav.currentImage,
  });

  // --- Canvas gestures ---
  const canvas = useCanvasGestures({ minScale: 0.1, maxScale: 10 });

  // --- Image preload ---
  const preload = useImagePreload({
    currentUrl: nav.currentImageUrl,
    nextUrl: nav.nextImageUrl,
    prevUrl: nav.prevImageUrl,
  });

  // Auto fit-to-view when image loads or when navigating
  const handleImageLoad = useCallback(
    (w: number, h: number) => {
      canvas.fitToView(w, h);
    },
    [canvas.fitToView]
  );

  // Auto re-fit after rotation (rotation changes dimensions, image may overflow)
  useEffect(() => {
    if (canvas.transform.rotation !== 0 && preload.naturalWidth > 0) {
      canvas.fitToView(preload.naturalWidth, preload.naturalHeight);
    }
    // Only re-fit when rotation changes, not on every transform
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [canvas.transform.rotation]);

  // Reset canvas view on image change
  useEffect(() => {
    canvas.resetView();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nav.currentImage?.id]);

  // --- Annotation flow ---
  const annotation = useAnnotationFlow({
    projectId,
    currentImageId: nav.currentImage?.id ?? null,
    taskType: project?.task_type ?? "multiclass",
    activeQueueId: nav.activeQueueId,
    currentQueueItem: nav.currentQueueItem,
    onNavigateNext: nav.goNext,
    onNavigatePrev: nav.goPrev,
  });

  // Reset label selection when image changes
  useEffect(() => {
    annotation.resetSelection();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nav.currentImage?.id]);

  // --- Keyboard shortcuts ---
  useWorkbenchKeyboard({
    labels,
    taskType: project?.task_type,
    enabled: !cmdOpen,
    onLabelSelect: annotation.selectLabel,
    onLabelToggle: annotation.toggleLabel,
    onConfirm: annotation.confirmAndNext,
    onNext: nav.goNext,
    onPrev: nav.goPrev,
    onIgnore: annotation.markIgnore,
    onRotate: canvas.rotate90,
    onFitToView: () => {
      if (preload.naturalWidth > 0) {
        canvas.fitToView(preload.naturalWidth, preload.naturalHeight);
      } else {
        canvas.resetView();
      }
    },
    onZoomIn: canvas.zoomIn,
    onZoomOut: canvas.zoomOut,
    onUndo: annotation.undo,
    onToggleCmdPalette: () => setCmdOpen((o) => !o),
  });

  return (
    <div className="h-screen flex flex-col bg-[var(--background)] overflow-hidden">
      {/* Command Palette */}
      <WorkbenchCommandPalette
        open={cmdOpen}
        onOpenChange={setCmdOpen}
        actions={{
          next: nav.goNext,
          prev: nav.goPrev,
          rotate: canvas.rotate90,
          zoomIn: canvas.zoomIn,
          zoomOut: canvas.zoomOut,
          reset: canvas.resetView,
          ignore: annotation.markIgnore,
          confirm: annotation.confirmAndNext,
          undo: annotation.undo,
        }}
      />

      {/* Header */}
      <WorkbenchHeader
        projectId={projectId}
        projectName={project?.name}
        sourceName={nav.sourceName}
        currentIndex={nav.currentIndex}
        totalCount={nav.totalCount}
        imageStats={imageStats}
      />

      {/* Three-column layout */}
      <div className="flex-1 flex overflow-hidden">
        {/* Left Panel */}
        <LeftPanel
          projectId={projectId}
          queues={nav.queues}
          datasetId={datasetId}
          datasetInfo={nav.datasetInfo}
          mode={mode}
          activeQueueId={nav.activeQueueId}
          currentIndex={nav.currentIndex}
          totalCount={nav.totalCount}
          pageData={nav.pageData}
          currentPage={nav.currentPage}
          isLoading={nav.isLoading}
          imageStats={imageStats}
          onSetActiveQueue={nav.setActiveQueue}
          onGoToIndex={nav.goToIndex}
        />

        {/* Center Canvas */}
        <CanvasViewer
          projectId={projectId}
          imageUrl={nav.currentImageUrl}
          imageStatus={nav.currentImage?.status}
          filename={nav.currentImage?.filename}
          isLoading={nav.isLoading}
          isImageLoading={preload.isLoading}
          isImageError={preload.isError}
          transform={canvas.transform}
          containerRef={canvas.containerRef}
          onImageLoad={handleImageLoad}
          onRetry={preload.retry}
          retryKey={preload.retryKey}
          onZoomIn={canvas.zoomIn}
          onZoomOut={canvas.zoomOut}
          onRotate={canvas.rotate90}
          onFitToView={() => {
            if (preload.naturalWidth > 0) {
              canvas.fitToView(preload.naturalWidth, preload.naturalHeight);
            }
          }}
          activeQueueId={nav.activeQueueId}
          datasetId={datasetId}
          mode={mode}
          showConfirmFeedback={annotation.showConfirmFeedback}
          showNeedLabelHint={annotation.showNeedLabelHint}
        />

        {/* Right Panel */}
        <RightPanel
          projectId={projectId}
          labels={labels}
          taskType={project?.task_type}
          currentImage={nav.currentImage}
          currentPrediction={currentPrediction}
          currentAnnotations={currentAnnotations}
          selectedLabelId={annotation.selectedLabelId}
          multilabelValues={annotation.multilabelValues}
          currentIndex={nav.currentIndex}
          totalCount={nav.totalCount}
          isSubmitting={annotation.isSubmitting}
          canUndo={annotation.canUndo}
          showNeedLabelHint={annotation.showNeedLabelHint}
          onSelectLabel={annotation.selectLabel}
          onToggleLabel={annotation.toggleLabel}
          onConfirm={annotation.confirmAndNext}
          onIgnore={annotation.markIgnore}
          onUndo={annotation.undo}
          onNext={nav.goNext}
          onPrev={nav.goPrev}
          queues={nav.queues}
          activeQueueId={nav.activeQueueId}
          currentQueueItem={nav.currentQueueItem}
        />
      </div>
    </div>
  );
}
