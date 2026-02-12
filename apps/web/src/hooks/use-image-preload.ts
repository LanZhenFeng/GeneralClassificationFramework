"use client";

import { useState, useEffect, useRef, useCallback } from "react";

interface UseImagePreloadOptions {
  currentUrl: string | null;
  nextUrl: string | null;
  prevUrl: string | null;
}

interface UseImagePreloadReturn {
  isLoading: boolean;
  isError: boolean;
  naturalWidth: number;
  naturalHeight: number;
  retry: () => void;
  retryKey: number;
}

const MAX_CACHE = 5;

export function useImagePreload({
  currentUrl,
  nextUrl,
  prevUrl,
}: UseImagePreloadOptions): UseImagePreloadReturn {
  const [isLoading, setIsLoading] = useState(false);
  const [isError, setIsError] = useState(false);
  const [naturalWidth, setNaturalWidth] = useState(0);
  const [naturalHeight, setNaturalHeight] = useState(0);
  const [retryKey, setRetryKey] = useState(0);

  // LRU cache of Image objects keyed by URL
  const cacheRef = useRef<Map<string, HTMLImageElement>>(new Map());

  const loadImage = useCallback((url: string): Promise<HTMLImageElement> => {
    const cache = cacheRef.current;
    const cached = cache.get(url);
    if (cached && cached.complete && cached.naturalWidth > 0) {
      // Move to end (most recently used)
      cache.delete(url);
      cache.set(url, cached);
      return Promise.resolve(cached);
    }

    return new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => {
        cache.delete(url);
        cache.set(url, img);
        // Evict oldest if over limit
        if (cache.size > MAX_CACHE) {
          const firstKey = cache.keys().next().value;
          if (firstKey) cache.delete(firstKey);
        }
        resolve(img);
      };
      img.onerror = reject;
      img.src = url;
    });
  }, []);

  // Load current image
  useEffect(() => {
    if (!currentUrl) {
      setIsLoading(false);
      setIsError(false);
      setNaturalWidth(0);
      setNaturalHeight(0);
      return;
    }

    let cancelled = false;
    setIsLoading(true);
    setIsError(false);

    loadImage(currentUrl)
      .then((img) => {
        if (!cancelled) {
          setNaturalWidth(img.naturalWidth);
          setNaturalHeight(img.naturalHeight);
          setIsLoading(false);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setIsError(true);
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [currentUrl, retryKey, loadImage]);

  // Prefetch next and prev in background
  useEffect(() => {
    if (nextUrl) loadImage(nextUrl).catch(() => {});
    if (prevUrl) loadImage(prevUrl).catch(() => {});
  }, [nextUrl, prevUrl, loadImage]);

  const retry = useCallback(() => {
    if (currentUrl) {
      // Remove from cache so it loads fresh
      cacheRef.current.delete(currentUrl);
      setRetryKey((k) => k + 1);
    }
  }, [currentUrl]);

  return { isLoading, isError, naturalWidth, naturalHeight, retry, retryKey };
}
