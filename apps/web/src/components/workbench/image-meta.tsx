"use client";

import type { ImageBrief } from "@/lib/api";

interface ImageMetaProps {
  image: ImageBrief | null;
}

export function ImageMeta({ image }: ImageMetaProps) {
  if (!image) return null;

  return (
    <div className="space-y-1.5">
      <p className="text-xs font-semibold text-muted-foreground">图像信息</p>
      <div className="grid grid-cols-2 gap-x-3 gap-y-1 text-xs font-mono text-muted-foreground">
        {image.filename && (
          <>
            <span>文件名</span>
            <span className="truncate text-foreground" title={image.filename}>
              {image.filename}
            </span>
          </>
        )}
        {image.width && image.height && (
          <>
            <span>尺寸</span>
            <span className="text-foreground">
              {image.width} x {image.height}
            </span>
          </>
        )}
        {image.format && (
          <>
            <span>格式</span>
            <span className="text-foreground uppercase">{image.format}</span>
          </>
        )}
        <span>状态</span>
        <span
          className={
            image.status === "labeled"
              ? "text-[var(--color-neon-green)]"
              : image.status === "ignored"
                ? "text-muted-foreground"
                : "text-[var(--color-neon-yellow)]"
          }
        >
          {image.status === "labeled"
            ? "已标注"
            : image.status === "ignored"
              ? "已忽略"
              : "未标注"}
        </span>
      </div>
    </div>
  );
}
