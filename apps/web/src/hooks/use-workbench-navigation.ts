"use client";

import { useState, useCallback, useMemo } from "react";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import {
  imagesApi,
  trainingApi,
  alApi,
  type ImageBrief,
  type QueueData,
  type QueueItemData,
  type DatasetData,
  type PaginatedImages,
} from "@/lib/api";

const PAGE_SIZE = 100;

interface UseWorkbenchNavigationOptions {
  projectId: string;
  datasetId: string | null;
  initialQueueId: string | null;
  mode: string | null;
}

interface UseWorkbenchNavigationReturn {
  // Current state
  currentIndex: number;
  currentImage: ImageBrief | null;
  totalCount: number;
  isQueueMode: boolean;
  activeQueueId: string | null;
  sourceName: string;
  // Navigation
  goNext: () => void;
  goPrev: () => void;
  goToIndex: (idx: number) => void;
  setActiveQueue: (queueId: string | null) => void;
  // Data
  pageData: PaginatedImages | undefined;
  queues: QueueData[] | undefined;
  queueItems: QueueItemData[] | undefined;
  currentQueueItem: QueueItemData | null;
  datasetInfo: DatasetData | null | undefined;
  isLoading: boolean;
  isPlaceholderData: boolean;
  // Image URLs for preloading
  currentImageUrl: string | null;
  nextImageUrl: string | null;
  prevImageUrl: string | null;
  // Page info
  currentPage: number;
  indexInPage: number;
}

export function useWorkbenchNavigation({
  projectId,
  datasetId,
  initialQueueId,
  mode,
}: UseWorkbenchNavigationOptions): UseWorkbenchNavigationReturn {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [activeQueueId, setActiveQueueId] = useState<string | null>(initialQueueId);

  // --- Data queries ---
  const { data: queues } = useQuery({
    queryKey: ["queues", projectId],
    queryFn: () => alApi.listQueues(projectId),
  });

  const { data: queueItems } = useQuery({
    queryKey: ["queue-items", projectId, activeQueueId],
    queryFn: () => alApi.getQueueItems(projectId, activeQueueId!),
    enabled: !!activeQueueId,
  });

  const { data: datasetInfo } = useQuery({
    queryKey: ["dataset-info", projectId, datasetId],
    queryFn: () =>
      trainingApi.listDatasets(projectId).then(
        (list) => list.find((d) => d.id === datasetId) ?? null
      ),
    enabled: !!datasetId,
  });

  // --- Pagination ---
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
    [projectId, datasetId, mode]
  );

  const isQueueMode = !!activeQueueId && !!queueItems && queueItems.length > 0;

  const {
    data: pageData,
    isLoading,
    isPlaceholderData,
  } = useQuery({
    queryKey: ["workbench-page", projectId, datasetId, mode, currentPage],
    queryFn: () => fetchPage(currentPage),
    placeholderData: keepPreviousData,
    enabled: !isQueueMode,
  });

  const totalCount = isQueueMode
    ? queueItems?.length ?? 0
    : pageData?.total ?? 0;
  const totalPages = Math.ceil(totalCount / PAGE_SIZE);

  // Prefetch next page
  useQuery({
    queryKey: ["workbench-page", projectId, datasetId, mode, currentPage + 1],
    queryFn: () => fetchPage(currentPage + 1),
    enabled: !isQueueMode && currentPage < totalPages,
  });

  // --- Current image ---
  const currentImage: ImageBrief | null = useMemo(() => {
    if (isQueueMode) {
      const item = queueItems?.[currentIndex];
      if (!item) return null;
      return {
        id: item.image_id,
        filename: item.filename ?? "",
        status: item.status === "completed" ? "labeled" : "unlabeled",
        width: null,
        height: null,
        format: null,
      };
    }
    return pageData?.items?.[indexInPage] ?? null;
  }, [isQueueMode, queueItems, currentIndex, pageData, indexInPage]);

  const currentQueueItem = isQueueMode ? queueItems?.[currentIndex] ?? null : null;

  // --- Image URLs for preloading ---
  const getImageUrl = useCallback(
    (idx: number): string | null => {
      if (isQueueMode) {
        const item = queueItems?.[idx];
        return item ? imagesApi.imageFileUrl(projectId, item.image_id) : null;
      }
      // For page mode, only within current page
      const pageIdx = idx % PAGE_SIZE;
      const page = Math.floor(idx / PAGE_SIZE) + 1;
      if (page !== currentPage) return null;
      const img = pageData?.items?.[pageIdx];
      return img ? imagesApi.imageFileUrl(projectId, img.id) : null;
    },
    [isQueueMode, queueItems, pageData, projectId, currentPage]
  );

  const currentImageUrl = currentImage
    ? imagesApi.imageFileUrl(projectId, currentImage.id)
    : null;
  const nextImageUrl = currentIndex < totalCount - 1 ? getImageUrl(currentIndex + 1) : null;
  const prevImageUrl = currentIndex > 0 ? getImageUrl(currentIndex - 1) : null;

  // --- Source name ---
  const sourceName = useMemo(() => {
    if (activeQueueId) {
      return queues?.find((q) => q.id === activeQueueId)?.name ?? "标注队列";
    }
    if (datasetId && datasetInfo) {
      return `${datasetInfo.dataset_type === "train" ? "训练集" : "测试集"} · ${datasetInfo.name}`;
    }
    if (datasetId) return "数据集";
    if (mode === "unlabeled") return "未标注池";
    return "全部图像";
  }, [activeQueueId, queues, datasetId, datasetInfo, mode]);

  // --- Navigation ---
  const goNext = useCallback(() => {
    if (currentIndex < totalCount - 1) {
      setCurrentIndex((i) => i + 1);
    }
  }, [currentIndex, totalCount]);

  const goPrev = useCallback(() => {
    if (currentIndex > 0) {
      setCurrentIndex((i) => i - 1);
    }
  }, [currentIndex]);

  const goToIndex = useCallback((idx: number) => {
    setCurrentIndex(idx);
  }, []);

  const handleSetActiveQueue = useCallback(
    (queueId: string | null) => {
      setActiveQueueId(queueId);
      setCurrentIndex(0);
    },
    []
  );

  return {
    currentIndex,
    currentImage,
    totalCount,
    isQueueMode,
    activeQueueId,
    sourceName,
    goNext,
    goPrev,
    goToIndex,
    setActiveQueue: handleSetActiveQueue,
    pageData,
    queues,
    queueItems,
    currentQueueItem,
    datasetInfo,
    isLoading,
    isPlaceholderData,
    currentImageUrl,
    nextImageUrl,
    prevImageUrl,
    currentPage,
    indexInPage,
  };
}
