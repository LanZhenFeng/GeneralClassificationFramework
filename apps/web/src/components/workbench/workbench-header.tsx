"use client";

import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { CyberLogo } from "@/components/cyber-logo";
import type { ImageStats } from "@/lib/api";

interface WorkbenchHeaderProps {
  projectId: string;
  projectName: string | undefined;
  sourceName: string;
  currentIndex: number;
  totalCount: number;
  imageStats: ImageStats | undefined;
}

export function WorkbenchHeader({
  projectId,
  projectName,
  sourceName,
  currentIndex,
  totalCount,
  imageStats,
}: WorkbenchHeaderProps) {
  return (
    <header className="h-12 glass border-b border-[var(--border)] flex items-center justify-between px-4 shrink-0">
      <div className="flex items-center gap-3">
        <Link href={`/projects/${projectId}`}>
          <CyberLogo size="sm" />
        </Link>
        <Separator orientation="vertical" className="h-5" />
        <span className="text-sm font-mono text-muted-foreground truncate max-w-[160px]">
          {projectName || "..."}
        </span>
        <Separator orientation="vertical" className="h-5" />
        <Badge
          variant="outline"
          className="text-xs font-mono border-[var(--color-neon-magenta)]/40 text-[var(--color-neon-magenta)] px-2.5"
        >
          {sourceName}
        </Badge>
        <span className="text-sm font-mono text-muted-foreground tabular-nums">
          {totalCount > 0 ? `${currentIndex + 1} / ${totalCount}` : "—"}
        </span>
      </div>
      <div className="flex items-center gap-4">
        {imageStats && (
          <div className="flex items-center gap-3 text-xs font-mono">
            <span className="text-[var(--color-neon-green)]">
              {imageStats.labeled} 已标
            </span>
            <span className="text-[var(--color-neon-yellow)]">
              {imageStats.unlabeled} 待标
            </span>
          </div>
        )}
        <Link href={`/projects/${projectId}`}>
          <Button size="sm" variant="outline" className="text-xs font-mono h-8">
            退出
          </Button>
        </Link>
      </div>
    </header>
  );
}
