"use client";

import { use, useState, useCallback } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery, keepPreviousData } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { CyberLogo } from "@/components/cyber-logo";
import { projectsApi, imagesApi, type ImageBrief } from "@/lib/api";

/* ============================================================
 * 独立图像浏览器页面 — 全屏、高性能、专注审查
 * 路由: /projects/[id]/images
 * ============================================================ */

type GridSize = "xs" | "sm" | "md" | "lg";
type StatusFilter = "all" | "unlabeled" | "labeled" | "ignored";

const GRID_CONFIGS: Record<GridSize, { cols: string; pageSize: number; label: string }> = {
  xs: { cols: "grid-cols-8 sm:grid-cols-10 md:grid-cols-12 lg:grid-cols-14 xl:grid-cols-16", pageSize: 80, label: "极小" },
  sm: { cols: "grid-cols-5 sm:grid-cols-7 md:grid-cols-9 lg:grid-cols-11 xl:grid-cols-12", pageSize: 60, label: "小" },
  md: { cols: "grid-cols-3 sm:grid-cols-4 md:grid-cols-6 lg:grid-cols-8 xl:grid-cols-9", pageSize: 36, label: "中" },
  lg: { cols: "grid-cols-2 sm:grid-cols-3 md:grid-cols-4 lg:grid-cols-5 xl:grid-cols-6", pageSize: 24, label: "大" },
};

const STATUS_TABS: { key: StatusFilter; label: string; color: string; activeColor: string }[] = [
  { key: "all", label: "全部", color: "text-muted-foreground", activeColor: "text-foreground bg-background" },
  { key: "unlabeled", label: "未标注", color: "text-muted-foreground", activeColor: "text-[var(--color-neon-yellow)] bg-[var(--color-neon-yellow)]/10" },
  { key: "labeled", label: "已标注", color: "text-muted-foreground", activeColor: "text-[var(--color-neon-green)] bg-[var(--color-neon-green)]/10" },
  { key: "ignored", label: "已忽略", color: "text-muted-foreground", activeColor: "text-muted-foreground bg-muted" },
];

const statusDot: Record<string, string> = {
  unlabeled: "bg-[var(--color-neon-yellow)]",
  labeled: "bg-[var(--color-neon-green)]",
  ignored: "bg-muted-foreground",
};

export default function ImagesPage({ params }: { params: Promise<{ id: string }> }) {
  const { id: projectId } = use(params);
  const searchParams = useSearchParams();
  const initialStatus = (searchParams.get("status") as StatusFilter) || "all";

  const [statusFilter, setStatusFilter] = useState<StatusFilter>(initialStatus);
  const [search, setSearch] = useState("");
  const [gridSize, setGridSize] = useState<GridSize>("md");
  const [page, setPage] = useState(1);
  const [previewImage, setPreviewImage] = useState<ImageBrief | null>(null);
  const [previewIndex, setPreviewIndex] = useState(0);

  const pageSize = GRID_CONFIGS[gridSize].pageSize;

  // --- 数据查询 ---
  const { data: project } = useQuery({
    queryKey: ["project", projectId],
    queryFn: () => projectsApi.get(projectId),
  });

  const { data: stats } = useQuery({
    queryKey: ["image-stats", projectId],
    queryFn: () => imagesApi.getStats(projectId),
  });

  const { data: pageData, isLoading, isFetching } = useQuery({
    queryKey: ["images-page", projectId, page, pageSize, statusFilter],
    queryFn: () =>
      imagesApi.listImages(projectId, {
        page,
        page_size: pageSize,
        ...(statusFilter !== "all" ? { status: statusFilter } : {}),
      }),
    placeholderData: keepPreviousData,
  });

  const { data: previewDetail } = useQuery({
    queryKey: ["image-detail", projectId, previewImage?.id],
    queryFn: () => imagesApi.getImage(projectId, previewImage!.id),
    enabled: !!previewImage,
  });

  // 客户端文件名搜索
  const items = pageData?.items?.filter(
    (img) => !search || img.filename.toLowerCase().includes(search.toLowerCase())
  ) ?? [];
  const total = pageData?.total ?? 0;
  const totalPages = Math.ceil(total / pageSize);

  const resetPage = useCallback(() => setPage(1), []);

  // 预览中导航
  const openPreview = (img: ImageBrief, idx: number) => {
    setPreviewImage(img);
    setPreviewIndex(idx);
  };
  const previewPrev = () => {
    if (previewIndex > 0) {
      setPreviewImage(items[previewIndex - 1]);
      setPreviewIndex(previewIndex - 1);
    }
  };
  const previewNext = () => {
    if (previewIndex < items.length - 1) {
      setPreviewImage(items[previewIndex + 1]);
      setPreviewIndex(previewIndex + 1);
    }
  };

  // 当前筛选总数
  const filterTotal = statusFilter === "all" ? stats?.total : statusFilter === "unlabeled" ? stats?.unlabeled : statusFilter === "labeled" ? stats?.labeled : stats?.ignored;

  return (
    <div className="h-screen flex flex-col bg-[var(--background)] overflow-hidden">
      {/* ====== 顶部栏 ====== */}
      <header className="h-12 glass border-b border-[var(--border)] flex items-center justify-between px-4 shrink-0">
        <div className="flex items-center gap-3">
          <Link href={`/projects/${projectId}`}>
            <CyberLogo size="sm" />
          </Link>
          <Separator orientation="vertical" className="h-5" />
          <Link href={`/projects/${projectId}`} className="text-sm font-mono text-muted-foreground hover:text-foreground transition-colors truncate max-w-[140px]">
            {project?.name || "..."}
          </Link>
          <Separator orientation="vertical" className="h-5" />
          <h1 className="text-sm font-mono font-semibold text-[var(--color-neon-cyan)]">图像浏览器</h1>
        </div>

        <div className="flex items-center gap-3">
          {/* 统计摘要 */}
          {stats && (
            <div className="hidden md:flex items-center gap-3 text-[10px] font-mono">
              <span className="text-muted-foreground">{stats.total.toLocaleString()} 总计</span>
              <span className="text-[var(--color-neon-green)]">{stats.labeled} 已标</span>
              <span className="text-[var(--color-neon-yellow)]">{stats.unlabeled} 待标</span>
            </div>
          )}
          <Link href={`/projects/${projectId}`}>
            <Button size="sm" variant="outline" className="text-xs font-mono h-7">
              返回项目
            </Button>
          </Link>
        </div>
      </header>

      {/* ====== 工具栏 ====== */}
      <div className="h-11 border-b border-[var(--border)] flex items-center gap-3 px-4 bg-secondary/30 shrink-0">
        {/* 状态筛选 */}
        <div className="flex items-center bg-secondary rounded-md p-0.5 gap-0.5">
          {STATUS_TABS.map((tab) => (
            <button
              key={tab.key}
              onClick={() => { setStatusFilter(tab.key); resetPage(); }}
              className={`px-2.5 py-1 rounded text-xs font-mono transition-all ${
                statusFilter === tab.key ? `${tab.activeColor} shadow-sm` : `${tab.color} hover:text-foreground`
              }`}
            >
              {tab.label}
              {stats && (
                <span className="ml-1 opacity-60">
                  {tab.key === "all" ? stats.total : tab.key === "unlabeled" ? stats.unlabeled : tab.key === "labeled" ? stats.labeled : stats.ignored}
                </span>
              )}
            </button>
          ))}
        </div>

        <Separator orientation="vertical" className="h-5" />

        {/* 搜索 */}
        <div className="relative flex-1 max-w-[280px]">
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="搜索文件名..."
            className="h-7 text-xs font-mono pl-7 bg-secondary border-0"
          />
          <span className="absolute left-2.5 top-1/2 -translate-y-1/2 text-muted-foreground text-[10px]">⌕</span>
        </div>

        <div className="ml-auto flex items-center gap-2">
          {/* 页面信息 */}
          <span className="text-[10px] font-mono text-muted-foreground">
            {(filterTotal ?? 0).toLocaleString()} 张
            {isFetching && !isLoading && " · 加载中..."}
          </span>

          <Separator orientation="vertical" className="h-5" />

          {/* 网格大小 */}
          {(["xs", "sm", "md", "lg"] as GridSize[]).map((size) => (
            <button
              key={size}
              onClick={() => { setGridSize(size); resetPage(); }}
              className={`w-7 h-7 rounded flex items-center justify-center transition-all ${
                gridSize === size
                  ? "bg-[var(--color-neon-cyan)]/15 text-[var(--color-neon-cyan)] border border-[var(--color-neon-cyan)]/30"
                  : "text-muted-foreground hover:text-foreground border border-transparent"
              }`}
              title={GRID_CONFIGS[size].label}
            >
              <GridIcon size={size} />
            </button>
          ))}
        </div>
      </div>

      {/* ====== 图像网格 (全屏可滚动) ====== */}
      <div className="flex-1 overflow-y-auto p-4">
        {isLoading && !pageData ? (
          <div className="grid place-items-center h-full">
            <div className="text-muted-foreground font-mono text-sm animate-pulse">加载中...</div>
          </div>
        ) : items.length === 0 ? (
          <div className="grid place-items-center h-full">
            <div className="text-center text-muted-foreground space-y-3">
              <p className="text-5xl opacity-10">🖼</p>
              <p className="font-mono text-sm">
                {search ? "没有匹配的图像" : statusFilter !== "all" ? "该筛选下暂无图像" : "暂无图像"}
              </p>
              {search && (
                <Button variant="ghost" size="sm" className="text-xs" onClick={() => setSearch("")}>
                  清除搜索
                </Button>
              )}
            </div>
          </div>
        ) : (
          <div className={`grid ${GRID_CONFIGS[gridSize].cols} gap-1.5`}>
            {items.map((img, idx) => (
              <ImageCard
                key={img.id}
                image={img}
                projectId={projectId}
                gridSize={gridSize}
                onClick={() => openPreview(img, idx)}
              />
            ))}
          </div>
        )}
      </div>

      {/* ====== 底部分页栏 ====== */}
      {totalPages > 1 && (
        <div className="h-10 border-t border-[var(--border)] flex items-center justify-center gap-2 bg-secondary/30 shrink-0 px-4">
          <Button
            variant="ghost" size="sm"
            onClick={() => setPage((p) => Math.max(1, p - 1))}
            disabled={page <= 1}
            className="text-xs font-mono h-7 px-2"
          >
            ←
          </Button>

          {generatePageNumbers(page, totalPages).map((p, i) =>
            p === "..." ? (
              <span key={`e-${i}`} className="text-xs text-muted-foreground px-0.5">…</span>
            ) : (
              <button
                key={p}
                onClick={() => setPage(p as number)}
                className={`min-w-[28px] h-7 rounded text-xs font-mono transition-all ${
                  page === p
                    ? "bg-[var(--color-neon-cyan)]/15 text-[var(--color-neon-cyan)] border border-[var(--color-neon-cyan)]/30"
                    : "text-muted-foreground hover:text-foreground hover:bg-secondary"
                }`}
              >
                {p}
              </button>
            )
          )}

          <Button
            variant="ghost" size="sm"
            onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
            disabled={page >= totalPages}
            className="text-xs font-mono h-7 px-2"
          >
            →
          </Button>

          <Separator orientation="vertical" className="h-5 mx-1" />
          <span className="text-[10px] font-mono text-muted-foreground">
            {page} / {totalPages}
          </span>
        </div>
      )}

      {/* ====== 图像预览弹窗（含前后导航） ====== */}
      <Dialog open={!!previewImage} onOpenChange={(open) => !open && setPreviewImage(null)}>
        <DialogContent className="glass max-w-4xl max-h-[90vh] p-0 overflow-hidden" onKeyDown={(e) => {
          if (e.key === "ArrowLeft") previewPrev();
          if (e.key === "ArrowRight") previewNext();
        }}>
          {previewImage && (
            <div className="flex flex-col h-full">
              <DialogHeader className="px-5 pt-4 pb-3 border-b border-[var(--border)] flex flex-row items-center justify-between">
                <DialogTitle className="text-sm font-mono flex items-center gap-2 flex-1 min-w-0">
                  <StatusBadge status={previewImage.status} />
                  <span className="truncate">{previewImage.filename}</span>
                </DialogTitle>
                <span className="text-[10px] font-mono text-muted-foreground shrink-0 ml-3">
                  {previewIndex + 1} / {items.length}
                </span>
              </DialogHeader>

              {/* 图像 + 前后导航按钮 */}
              <div className="flex-1 flex items-center justify-center bg-[#08080c] min-h-[350px] max-h-[60vh] relative group">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={imagesApi.imageFileUrl(projectId, previewImage.id)}
                  alt={previewImage.filename}
                  className="max-w-full max-h-full object-contain"
                />
                {/* 前一张 */}
                {previewIndex > 0 && (
                  <button
                    onClick={previewPrev}
                    className="absolute left-2 top-1/2 -translate-y-1/2 w-9 h-9 rounded-full bg-black/50 backdrop-blur-sm text-white/80 hover:text-white hover:bg-black/70 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity"
                  >
                    ←
                  </button>
                )}
                {/* 后一张 */}
                {previewIndex < items.length - 1 && (
                  <button
                    onClick={previewNext}
                    className="absolute right-2 top-1/2 -translate-y-1/2 w-9 h-9 rounded-full bg-black/50 backdrop-blur-sm text-white/80 hover:text-white hover:bg-black/70 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity"
                  >
                    →
                  </button>
                )}
              </div>

              {/* 详情 */}
              <div className="px-5 py-3 border-t border-[var(--border)] bg-secondary/50">
                <div className="grid grid-cols-2 sm:grid-cols-5 gap-3">
                  <DetailItem label="文件名" value={previewImage.filename} />
                  <DetailItem label="尺寸" value={
                    previewImage.width && previewImage.height ? `${previewImage.width} × ${previewImage.height}` : "—"
                  } />
                  <DetailItem label="格式" value={previewImage.format?.toUpperCase() || "—"} />
                  <DetailItem label="状态" value={
                    previewImage.status === "labeled" ? "已标注" : previewImage.status === "ignored" ? "已忽略" : "未标注"
                  } />
                  {previewDetail && (
                    <DetailItem label="MD5" value={(previewDetail as any).md5?.slice(0, 16) || "—"} />
                  )}
                </div>
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}

/* --- 子组件 --- */

function ImageCard({ image, projectId, gridSize, onClick }: {
  image: ImageBrief; projectId: string; gridSize: GridSize; onClick: () => void;
}) {
  const [loaded, setLoaded] = useState(false);
  return (
    <div
      onClick={onClick}
      className="group relative aspect-square rounded-md overflow-hidden cursor-pointer border border-border/40 hover:border-[var(--color-neon-cyan)]/50 transition-all hover:shadow-[0_0_14px_rgba(0,240,255,0.12)] bg-secondary"
    >
      {!loaded && <div className="absolute inset-0 bg-secondary animate-pulse" />}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img
        src={imagesApi.imageFileUrl(projectId, image.id)}
        alt={image.filename}
        className={`w-full h-full object-cover transition-all duration-200 group-hover:scale-[1.04] ${loaded ? "opacity-100" : "opacity-0"}`}
        loading="lazy"
        onLoad={() => setLoaded(true)}
      />
      <div className={`absolute top-1.5 right-1.5 w-2 h-2 rounded-full ring-1 ring-black/40 ${statusDot[image.status] || statusDot.unlabeled}`} />
      <div className="absolute inset-x-0 bottom-0 bg-gradient-to-t from-black/80 via-black/30 to-transparent pt-5 pb-1.5 px-1.5 opacity-0 group-hover:opacity-100 transition-opacity">
        <p className="text-[10px] font-mono text-white/90 truncate">{image.filename}</p>
        {gridSize !== "xs" && image.width && image.height && (
          <p className="text-[9px] font-mono text-white/50">{image.width}×{image.height}</p>
        )}
      </div>
      <div className="absolute inset-0 flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity pointer-events-none">
        <div className="w-8 h-8 rounded-full bg-black/50 backdrop-blur-sm flex items-center justify-center">
          <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" className="text-white">
            <circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>
            <line x1="11" y1="8" x2="11" y2="14"/><line x1="8" y1="11" x2="14" y2="11"/>
          </svg>
        </div>
      </div>
    </div>
  );
}

function StatusBadge({ status }: { status: string }) {
  const cfg = {
    labeled: { label: "已标注", cls: "border-[var(--color-neon-green)]/40 text-[var(--color-neon-green)] bg-[var(--color-neon-green)]/10" },
    ignored: { label: "已忽略", cls: "border-muted-foreground/30 text-muted-foreground" },
    unlabeled: { label: "未标注", cls: "border-[var(--color-neon-yellow)]/40 text-[var(--color-neon-yellow)] bg-[var(--color-neon-yellow)]/10" },
  }[status] ?? { label: status, cls: "border-border" };
  return <Badge variant="outline" className={`text-[10px] font-mono ${cfg.cls}`}>{cfg.label}</Badge>;
}

function DetailItem({ label, value }: { label: string; value: string }) {
  return (
    <div className="min-w-0">
      <p className="text-[10px] text-muted-foreground font-mono">{label}</p>
      <p className="text-xs font-mono truncate" title={value}>{value}</p>
    </div>
  );
}

function GridIcon({ size }: { size: GridSize }) {
  if (size === "xs") return (
    <svg width="14" height="14" viewBox="0 0 14 14">
      {[0,3,6,9].map(y => [0,3,6,9].map(x => <rect key={`${x}-${y}`} x={x} y={y} width="2" height="2" rx="0.3" fill="currentColor"/>))}
    </svg>
  );
  if (size === "sm") return (
    <svg width="14" height="14" viewBox="0 0 14 14">
      <rect x="0" y="0" width="3" height="3" rx="0.5" fill="currentColor"/>
      <rect x="4" y="0" width="3" height="3" rx="0.5" fill="currentColor"/>
      <rect x="8" y="0" width="3" height="3" rx="0.5" fill="currentColor"/>
      <rect x="0" y="4" width="3" height="3" rx="0.5" fill="currentColor"/>
      <rect x="4" y="4" width="3" height="3" rx="0.5" fill="currentColor"/>
      <rect x="8" y="4" width="3" height="3" rx="0.5" fill="currentColor"/>
      <rect x="0" y="8" width="3" height="3" rx="0.5" fill="currentColor"/>
      <rect x="4" y="8" width="3" height="3" rx="0.5" fill="currentColor"/>
      <rect x="8" y="8" width="3" height="3" rx="0.5" fill="currentColor"/>
    </svg>
  );
  if (size === "md") return (
    <svg width="14" height="14" viewBox="0 0 14 14">
      <rect x="0" y="0" width="5" height="5" rx="0.5" fill="currentColor"/>
      <rect x="7" y="0" width="5" height="5" rx="0.5" fill="currentColor"/>
      <rect x="0" y="7" width="5" height="5" rx="0.5" fill="currentColor"/>
      <rect x="7" y="7" width="5" height="5" rx="0.5" fill="currentColor"/>
    </svg>
  );
  return (
    <svg width="14" height="14" viewBox="0 0 14 14">
      <rect x="0" y="0" width="12" height="5" rx="0.5" fill="currentColor"/>
      <rect x="0" y="7" width="12" height="5" rx="0.5" fill="currentColor"/>
    </svg>
  );
}

function generatePageNumbers(current: number, total: number): (number | "...")[] {
  if (total <= 7) return Array.from({ length: total }, (_, i) => i + 1);
  const pages: (number | "...")[] = [1];
  if (current > 3) pages.push("...");
  for (let i = Math.max(2, current - 1); i <= Math.min(total - 1, current + 1); i++) pages.push(i);
  if (current < total - 2) pages.push("...");
  pages.push(total);
  return pages;
}
