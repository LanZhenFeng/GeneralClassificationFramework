"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Badge } from "@/components/ui/badge";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, Legend, ResponsiveContainer,
  RadarChart, Radar, PolarGrid, PolarAngleAxis, PolarRadiusAxis,
} from "recharts";
import { trainingApi, type ExperimentData } from "@/lib/api";

/* ============================================================
 * Experiment Compare Panel — side-by-side metrics comparison
 * ============================================================ */

function MetricBar({
  label,
  valueA,
  valueB,
  nameA,
  nameB,
}: {
  label: string;
  valueA: number | null;
  valueB: number | null;
  nameA: string;
  nameB: string;
}) {
  const a = valueA ?? 0;
  const b = valueB ?? 0;
  const max = Math.max(a, b, 0.01);
  const diff = b - a;
  const diffColor = diff > 0 ? "#39ff14" : diff < 0 ? "#ef4444" : "#888";

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between">
        <span className="text-[10px] font-mono text-muted-foreground">{label}</span>
        {valueA != null && valueB != null && (
          <span className="text-[9px] font-mono" style={{ color: diffColor }}>
            {diff > 0 ? "+" : ""}{(diff * 100).toFixed(2)}%
          </span>
        )}
      </div>
      {/* Bar A */}
      <div className="flex items-center gap-2">
        <span className="text-[8px] font-mono text-[#ff2d75] w-6 text-right">A</span>
        <div className="flex-1 h-2 bg-secondary rounded-full overflow-hidden">
          <div
            className="h-full bg-[#ff2d75] rounded-full transition-all"
            style={{ width: `${(a / max) * 100}%` }}
          />
        </div>
        <span className="text-[9px] font-mono text-white/70 w-12 text-right">
          {valueA != null ? (a * 100).toFixed(1) + "%" : "—"}
        </span>
      </div>
      {/* Bar B */}
      <div className="flex items-center gap-2">
        <span className="text-[8px] font-mono text-[#00f0ff] w-6 text-right">B</span>
        <div className="flex-1 h-2 bg-secondary rounded-full overflow-hidden">
          <div
            className="h-full bg-[#00f0ff] rounded-full transition-all"
            style={{ width: `${(b / max) * 100}%` }}
          />
        </div>
        <span className="text-[9px] font-mono text-white/70 w-12 text-right">
          {valueB != null ? (b * 100).toFixed(1) + "%" : "—"}
        </span>
      </div>
    </div>
  );
}

export function ExperimentComparePanel({ projectId }: { projectId: string }) {
  const [expIdA, setExpIdA] = useState<string>("");
  const [expIdB, setExpIdB] = useState<string>("");

  const { data: experiments } = useQuery({
    queryKey: ["experiments", projectId],
    queryFn: () => trainingApi.listExperiments(projectId),
  });

  const completedExps = experiments?.filter((e) => e.status === "completed") ?? [];
  const expA = completedExps.find((e) => e.id === expIdA);
  const expB = completedExps.find((e) => e.id === expIdB);

  const metricsA = (expA?.metrics ?? {}) as Record<string, number>;
  const metricsB = (expB?.metrics ?? {}) as Record<string, number>;

  // Collect all metric keys
  const allKeys = [...new Set([...Object.keys(metricsA), ...Object.keys(metricsB)])].filter(
    (k) => typeof metricsA[k] === "number" || typeof metricsB[k] === "number",
  );

  // Core metrics for radar chart
  const coreMetrics = ["val_accuracy", "val_f1", "val_precision", "val_recall"].filter(
    (k) => allKeys.includes(k),
  );

  const radarData = coreMetrics.map((k) => ({
    metric: k.replace("val_", ""),
    A: metricsA[k] != null ? metricsA[k] * 100 : 0,
    B: metricsB[k] != null ? metricsB[k] * 100 : 0,
  }));

  // All metrics for bar chart
  const barData = allKeys.slice(0, 8).map((k) => ({
    metric: k.replace("val_", "").replace("train_", "t_"),
    A: metricsA[k] != null ? Math.round(metricsA[k] * 10000) / 100 : 0,
    B: metricsB[k] != null ? Math.round(metricsB[k] * 10000) / 100 : 0,
  }));

  return (
    <div className="space-y-4">
      <h3 className="text-sm font-mono font-bold text-[var(--color-neon-magenta)]">
        实验对比
      </h3>

      {/* Experiment selectors */}
      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-[#ff2d75]" />
            <p className="text-[10px] font-mono text-muted-foreground">实验 A</p>
          </div>
          <Select value={expIdA} onValueChange={setExpIdA}>
            <SelectTrigger className="h-8 text-xs font-mono">
              <SelectValue placeholder="选择实验..." />
            </SelectTrigger>
            <SelectContent>
              {completedExps.map((exp) => (
                <SelectItem key={exp.id} value={exp.id} className="text-xs font-mono">
                  {exp.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <div className="flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-[#00f0ff]" />
            <p className="text-[10px] font-mono text-muted-foreground">实验 B</p>
          </div>
          <Select value={expIdB} onValueChange={setExpIdB}>
            <SelectTrigger className="h-8 text-xs font-mono">
              <SelectValue placeholder="选择实验..." />
            </SelectTrigger>
            <SelectContent>
              {completedExps.map((exp) => (
                <SelectItem key={exp.id} value={exp.id} className="text-xs font-mono">
                  {exp.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      {/* Comparison results */}
      {expA && expB && (
        <div className="space-y-4">
          {/* Header info */}
          <div className="grid grid-cols-2 gap-3">
            <div className="p-2 rounded-lg bg-secondary border border-[#ff2d75]/20">
              <p className="text-[10px] font-mono text-[#ff2d75] truncate">{expA.name}</p>
              <p className="text-[9px] font-mono text-muted-foreground">
                {(expA.hydra_config as Record<string, Record<string, string>>)?.model?.backbone ?? "—"}
              </p>
            </div>
            <div className="p-2 rounded-lg bg-secondary border border-[#00f0ff]/20">
              <p className="text-[10px] font-mono text-[#00f0ff] truncate">{expB.name}</p>
              <p className="text-[9px] font-mono text-muted-foreground">
                {(expB.hydra_config as Record<string, Record<string, string>>)?.model?.backbone ?? "—"}
              </p>
            </div>
          </div>

          {/* Radar chart */}
          {radarData.length >= 3 && (
            <div className="bg-secondary rounded-lg p-2 border border-border">
              <p className="text-[10px] font-mono text-muted-foreground mb-1">核心指标雷达图</p>
              <ResponsiveContainer width="100%" height={200}>
                <RadarChart data={radarData}>
                  <PolarGrid stroke="#333" />
                  <PolarAngleAxis
                    dataKey="metric"
                    tick={{ fill: "#999", fontSize: 9, fontFamily: "monospace" }}
                  />
                  <PolarRadiusAxis
                    domain={[0, 100]}
                    tick={{ fill: "#666", fontSize: 8 }}
                    tickCount={5}
                  />
                  <Radar name="A" dataKey="A" stroke="#ff2d75" fill="#ff2d75" fillOpacity={0.15} />
                  <Radar name="B" dataKey="B" stroke="#00f0ff" fill="#00f0ff" fillOpacity={0.15} />
                  <Legend
                    wrapperStyle={{ fontSize: 9, fontFamily: "monospace" }}
                  />
                </RadarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Bar chart */}
          {barData.length > 0 && (
            <div className="bg-secondary rounded-lg p-2 border border-border">
              <p className="text-[10px] font-mono text-muted-foreground mb-1">全部指标对比</p>
              <ResponsiveContainer width="100%" height={180}>
                <BarChart data={barData} barGap={2}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#333" />
                  <XAxis
                    dataKey="metric"
                    tick={{ fill: "#999", fontSize: 8, fontFamily: "monospace" }}
                    interval={0}
                    angle={-30}
                    textAnchor="end"
                    height={50}
                  />
                  <YAxis
                    tick={{ fill: "#666", fontSize: 8 }}
                    domain={[0, 100]}
                    width={30}
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: "var(--card)",
                      border: "1px solid var(--border)",
                      borderRadius: 8,
                      fontSize: 10,
                      fontFamily: "monospace",
                    }}
                    formatter={(value: number) => `${value.toFixed(1)}%`}
                  />
                  <Bar dataKey="A" fill="#ff2d75" radius={[2, 2, 0, 0]} maxBarSize={16} />
                  <Bar dataKey="B" fill="#00f0ff" radius={[2, 2, 0, 0]} maxBarSize={16} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Metric bars (detailed) */}
          <div className="space-y-3">
            {allKeys.map((key) => (
              <MetricBar
                key={key}
                label={key}
                valueA={metricsA[key] ?? null}
                valueB={metricsB[key] ?? null}
                nameA={expA.name}
                nameB={expB.name}
              />
            ))}
          </div>
        </div>
      )}

      {completedExps.length < 2 && (
        <p className="text-xs text-muted-foreground text-center py-6">
          至少需要 2 个已完成的实验才能对比
        </p>
      )}
    </div>
  );
}
