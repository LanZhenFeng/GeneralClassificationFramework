"use client";

import { useState, useCallback, useRef } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  annotationsApi,
  alApi,
  type AnnotationData,
  type QueueItemData,
} from "@/lib/api";

interface UndoEntry {
  imageId: string;
  annotationId: string;
}

interface UseAnnotationFlowOptions {
  projectId: string;
  currentImageId: string | null;
  taskType: "binary" | "multiclass" | "multilabel" | string;
  activeQueueId: string | null;
  currentQueueItem: QueueItemData | null;
  onNavigateNext: () => void;
  onNavigatePrev: () => void;
}

interface UseAnnotationFlowReturn {
  selectedLabelId: string | null;
  multilabelValues: Record<string, boolean>;
  toggleLabel: (labelId: string) => void;
  selectLabel: (labelId: string) => void;
  confirmAndNext: () => void;
  markIgnore: () => void;
  undo: () => void;
  canUndo: boolean;
  isSubmitting: boolean;
  showConfirmFeedback: boolean;
  showNeedLabelHint: boolean; // flashes when user tries to confirm without selecting a label
  resetSelection: () => void;
}

const MAX_UNDO = 10;

export function useAnnotationFlow({
  projectId,
  currentImageId,
  taskType,
  activeQueueId,
  currentQueueItem,
  onNavigateNext,
  onNavigatePrev,
}: UseAnnotationFlowOptions): UseAnnotationFlowReturn {
  const queryClient = useQueryClient();
  const [selectedLabelId, setSelectedLabelId] = useState<string | null>(null);
  const [multilabelValues, setMultilabelValues] = useState<Record<string, boolean>>({});
  const [showConfirmFeedback, setShowConfirmFeedback] = useState(false);
  const [showNeedLabelHint, setShowNeedLabelHint] = useState(false);
  const undoStackRef = useRef<UndoEntry[]>([]);
  const [undoCount, setUndoCount] = useState(0); // reactive counter for canUndo
  const feedbackTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const hintTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const invalidateQueries = useCallback(
    (imageId: string | null) => {
      queryClient.invalidateQueries({ queryKey: ["annotations", projectId, imageId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
      queryClient.invalidateQueries({ queryKey: ["workbench-page", projectId] });
      if (activeQueueId) {
        queryClient.invalidateQueries({ queryKey: ["queue-items", projectId, activeQueueId] });
        queryClient.invalidateQueries({ queryKey: ["queues", projectId] });
      }
    },
    [queryClient, projectId, activeQueueId]
  );

  const annotateMutation = useMutation({
    mutationFn: (data: {
      imageId: string;
      label_id?: string;
      label_values?: Record<string, boolean>;
      is_ignored?: boolean;
    }) => {
      const { imageId, ...annotationData } = data;
      return annotationsApi.annotate(projectId, imageId, {
        ...annotationData,
        source: activeQueueId ? "al_queue" : "workbench",
        queue_item_id: currentQueueItem?.id,
      });
    },
    onSuccess: (result: AnnotationData, variables) => {
      // Push to undo stack
      undoStackRef.current.push({
        imageId: variables.imageId,
        annotationId: result.id,
      });
      if (undoStackRef.current.length > MAX_UNDO) {
        undoStackRef.current.shift();
      }
      setUndoCount(undoStackRef.current.length);

      // Mark queue item completed if applicable
      if (activeQueueId && currentQueueItem) {
        alApi.updateQueueItem(projectId, activeQueueId, currentQueueItem.id, {
          status: "completed",
        });
      }

      invalidateQueries(variables.imageId);

      // Show feedback and navigate
      setShowConfirmFeedback(true);
      if (feedbackTimerRef.current) clearTimeout(feedbackTimerRef.current);
      feedbackTimerRef.current = setTimeout(() => {
        setShowConfirmFeedback(false);
      }, 400);

      // Navigate after brief delay for visual feedback
      setTimeout(() => {
        onNavigateNext();
        resetSelection();
      }, 50);
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (annotationId: string) =>
      annotationsApi.delete(projectId, annotationId),
  });

  const resetSelection = useCallback(() => {
    setSelectedLabelId(null);
    setMultilabelValues({});
  }, []);

  const toggleLabel = useCallback((labelId: string) => {
    setMultilabelValues((prev) => ({ ...prev, [labelId]: !prev[labelId] }));
  }, []);

  const selectLabel = useCallback((labelId: string) => {
    setSelectedLabelId(labelId);
  }, []);

  const flashNeedLabelHint = useCallback(() => {
    setShowNeedLabelHint(true);
    if (hintTimerRef.current) clearTimeout(hintTimerRef.current);
    hintTimerRef.current = setTimeout(() => setShowNeedLabelHint(false), 1200);
  }, []);

  const confirmAndNext = useCallback(() => {
    if (!currentImageId || annotateMutation.isPending) return;

    if (taskType === "multilabel") {
      const active = Object.entries(multilabelValues).filter(([, v]) => v);
      if (active.length > 0) {
        annotateMutation.mutate({
          imageId: currentImageId,
          label_values: multilabelValues,
        });
      } else {
        flashNeedLabelHint();
      }
    } else if (selectedLabelId) {
      annotateMutation.mutate({
        imageId: currentImageId,
        label_id: selectedLabelId,
      });
    } else {
      flashNeedLabelHint();
    }
  }, [currentImageId, taskType, selectedLabelId, multilabelValues, annotateMutation, flashNeedLabelHint]);

  const markIgnore = useCallback(() => {
    if (!currentImageId || annotateMutation.isPending) return;
    annotateMutation.mutate({
      imageId: currentImageId,
      is_ignored: true,
    });
  }, [currentImageId, annotateMutation]);

  const undo = useCallback(() => {
    const entry = undoStackRef.current.pop();
    if (!entry) return;
    setUndoCount(undoStackRef.current.length); // immediately reflect in UI

    deleteMutation.mutate(entry.annotationId, {
      onSuccess: () => {
        invalidateQueries(entry.imageId);
        onNavigatePrev();
      },
    });
  }, [deleteMutation, invalidateQueries, onNavigatePrev]);

  return {
    selectedLabelId,
    multilabelValues,
    toggleLabel,
    selectLabel,
    confirmAndNext,
    markIgnore,
    undo,
    canUndo: undoCount > 0,
    isSubmitting: annotateMutation.isPending,
    showConfirmFeedback,
    showNeedLabelHint,
    resetSelection,
  };
}
