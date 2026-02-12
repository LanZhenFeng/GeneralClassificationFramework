"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { lineageApi, trainingApi, type SnapshotDiffData, type DatasetSnapshotData } from "@/lib/api";

/* ============================================================
 * Snapshot Diff Panel — compares two snapshots visually
 * ============================================================ */

function DiffStatCard({ label, count, color }: { label: string; count: number; color: string }) {
  return (
    <div
      className="rounded-lg p-3 text-center border"
      style={{
        borderColor: `color-mix(in srgb, ${color} 30%, transparent)`,
        background: `color-mix(in srgb, ${color} 5%, var(--secondary))`,
      }}
    >
      <p className="text-2xl font-mono font-bold" style={{ color }}>{count}</p>
      <p className="text-[10px] font-mono text-muted-foreground">{label}</p>
    </div>
  );
}

export function SnapshotDiffPanel({
  projectId,
  datasetId,
}: {
  projectId: string;
  datasetId: string;
}) {
  const [snapshotA, setSnapshotA] = useState<string>("");
  const [snapshotB, setSnapshotB] = useState<string>("");
  const [activeTab, setActiveTab] = useState<"added" | "removed" | "relabeled">("added");

  const { data: snapshots } = useQuery({
    queryKey: ["snapshots", projectId, datasetId],
    queryFn: () => trainingApi.listSnapshots(projectId, datasetId),
  });

  const { data: diff, isLoading: diffLoading, refetch } = useQuery({
    queryKey: ["snapshot-diff", projectId, snapshotA, snapshotB],
    queryFn: () => lineageApi.diffSnapshots(projectId, snapshotA, snapshotB),
    enabled: false, // manual trigger
  });

  const canCompare = snapshotA && snapshotB && snapshotA !== snapshotB;

  return (
    <div className="space-y-4">
      <h3 className="text-sm font-mono font-bold text-[var(--color-neon-yellow)]">
        快照对比
      </h3>

      {/* Snapshot selectors */}
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <p className="text-[10px] font-mono text-muted-foreground">快照 A (早期)</p>
          <Select value={snapshotA} onValueChange={setSnapshotA}>
            <SelectTrigger className="h-8 text-xs font-mono">
              <SelectValue placeholder="选择快照..." />
            </SelectTrigger>
            <SelectContent>
              {snapshots?.map((s) => (
                <SelectItem key={s.id} value={s.id} className="text-xs font-mono">
                  {s.version_tag} ({s.total_images} 张)
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <p className="text-[10px] font-mono text-muted-foreground">快照 B (新版)</p>
          <Select value={snapshotB} onValueChange={setSnapshotB}>
            <SelectTrigger className="h-8 text-xs font-mono">
              <SelectValue placeholder="选择快照..." />
            </SelectTrigger>
            <SelectContent>
              {snapshots?.map((s) => (
                <SelectItem key={s.id} value={s.id} className="text-xs font-mono">
                  {s.version_tag} ({s.total_images} 张)
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      <Button
        size="sm"
        className="w-full bg-[var(--color-neon-yellow)] text-black hover:bg-[var(--color-neon-yellow)]/80 font-mono text-xs"
        onClick={() => refetch()}
        disabled={!canCompare || diffLoading}
      >
        {diffLoading ? "对比中..." : "执行对比"}
      </Button>

      {/* Results */}
      {diff && (
        <div className="space-y-4">
          {/* Summary */}
          <div className="grid grid-cols-4 gap-2">
            <DiffStatCard label="新增" count={diff.added.length} color="#39ff14" />
            <DiffStatCard label="删除" count={diff.removed.length} color="#ef4444" />
            <DiffStatCard label="重标" count={diff.relabeled.length} color="#ffb800" />
            <DiffStatCard label="不变" count={diff.unchanged} color="#888" />
          </div>

          {/* Tab navigation */}
          <div className="flex gap-1 bg-secondary rounded-md p-0.5">
            {[
              { key: "added" as const, label: `新增 (${diff.added.length})`, color: "#39ff14" },
              { key: "removed" as const, label: `删除 (${diff.removed.length})`, color: "#ef4444" },
              { key: "relabeled" as const, label: `重标 (${diff.relabeled.length})`, color: "#ffb800" },
            ].map((tab) => (
              <button
                key={tab.key}
                onClick={() => setActiveTab(tab.key)}
                className={`flex-1 px-2 py-1 rounded text-[10px] font-mono transition-all text-center ${
                  activeTab === tab.key
                    ? "bg-background shadow-sm"
                    : "text-muted-foreground hover:text-foreground"
                }`}
                style={activeTab === tab.key ? { color: tab.color } : undefined}
              >
                {tab.label}
              </button>
            ))}
          </div>

          {/* Detail table */}
          <div className="max-h-[300px] overflow-y-auto rounded-lg border border-border">
            {activeTab === "added" && (
              diff.added.length > 0 ? (
                <table className="w-full text-[10px] font-mono">
                  <thead>
                    <tr className="border-b border-border bg-secondary/50">
                      <th className="text-left px-2 py-1.5 text-muted-foreground">Image ID</th>
                      <th className="text-left px-2 py-1.5 text-muted-foreground">标签</th>
                      <th className="text-left px-2 py-1.5 text-muted-foreground">Split</th>
                    </tr>
                  </thead>
                  <tbody>
                    {diff.added.map((row, i) => (
                      <tr key={i} className="border-b border-border/50 hover:bg-secondary/30">
                        <td className="px-2 py-1 text-[var(--color-neon-green)]">{(row.image_id as string)?.slice(0, 8)}...</td>
                        <td className="px-2 py-1">{row.label_name as string ?? "—"}</td>
                        <td className="px-2 py-1 text-muted-foreground">{row.split as string ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="text-[10px] text-muted-foreground text-center py-6">无新增图片</p>
              )
            )}

            {activeTab === "removed" && (
              diff.removed.length > 0 ? (
                <table className="w-full text-[10px] font-mono">
                  <thead>
                    <tr className="border-b border-border bg-secondary/50">
                      <th className="text-left px-2 py-1.5 text-muted-foreground">Image ID</th>
                      <th className="text-left px-2 py-1.5 text-muted-foreground">标签</th>
                      <th className="text-left px-2 py-1.5 text-muted-foreground">Split</th>
                    </tr>
                  </thead>
                  <tbody>
                    {diff.removed.map((row, i) => (
                      <tr key={i} className="border-b border-border/50 hover:bg-secondary/30">
                        <td className="px-2 py-1 text-red-400">{(row.image_id as string)?.slice(0, 8)}...</td>
                        <td className="px-2 py-1">{row.label_name as string ?? "—"}</td>
                        <td className="px-2 py-1 text-muted-foreground">{row.split as string ?? "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="text-[10px] text-muted-foreground text-center py-6">无删除图片</p>
              )
            )}

            {activeTab === "relabeled" && (
              diff.relabeled.length > 0 ? (
                <table className="w-full text-[10px] font-mono">
                  <thead>
                    <tr className="border-b border-border bg-secondary/50">
                      <th className="text-left px-2 py-1.5 text-muted-foreground">Image ID</th>
                      <th className="text-left px-2 py-1.5 text-muted-foreground">旧标签</th>
                      <th className="text-left px-2 py-1.5 text-muted-foreground">新标签</th>
                      <th className="text-left px-2 py-1.5 text-muted-foreground">版本</th>
                    </tr>
                  </thead>
                  <tbody>
                    {diff.relabeled.map((row, i) => (
                      <tr key={i} className="border-b border-border/50 hover:bg-secondary/30">
                        <td className="px-2 py-1">{row.image_id?.slice(0, 8)}...</td>
                        <td className="px-2 py-1 text-red-400">{row.old_label ?? "—"}</td>
                        <td className="px-2 py-1 text-[var(--color-neon-green)]">{row.new_label ?? "—"}</td>
                        <td className="px-2 py-1 text-muted-foreground">
                          {row.old_version ?? "?"} → {row.new_version ?? "?"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              ) : (
                <p className="text-[10px] text-muted-foreground text-center py-6">无重标图片</p>
              )
            )}
          </div>
        </div>
      )}
    </div>
  );
}
