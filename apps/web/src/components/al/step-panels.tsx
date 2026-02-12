"use client";

import { useState, useEffect, useCallback } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Slider } from "@/components/ui/slider";
import {
  alApi,
  imagesApi,
  tasksApi,
  trainingApi,
  type ALStatusData,
  type DatasetData,
  type EvalMetricsData,
  type EvaluationRunData,
  type ExperimentData,
  type ExperimentSummaryItem,
  type ModelCheckpointData,
} from "@/lib/api";

// ============================================================================
// Shared: Task Progress Bar component
// ============================================================================

function TaskProgressBar({
  projectId,
  taskId,
  onComplete,
  label,
}: {
  projectId: string;
  taskId: string;
  onComplete: () => void;
  label?: string;
}) {
  const { data: taskStatus } = useQuery({
    queryKey: ["task-status", projectId, taskId],
    queryFn: () => tasksApi.getStatus(projectId, taskId),
    enabled: !!taskId,
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      if (state === "SUCCESS" || state === "FAILURE") return false;
      return 1500; // poll every 1.5s
    },
  });

  useEffect(() => {
    if (taskStatus?.state === "SUCCESS") {
      onComplete();
    }
  }, [taskStatus?.state, onComplete]);

  const progress = taskStatus?.meta?.progress ?? 0;
  const message = taskStatus?.meta?.message ?? "";
  const state = taskStatus?.state ?? "PENDING";
  const isFailed = state === "FAILURE";
  const isDone = state === "SUCCESS";

  return (
    <div className="space-y-2 p-3 border border-border rounded-lg bg-card/50">
      {label && (
        <p className="text-xs font-medium text-muted-foreground">{label}</p>
      )}
      <Progress
        value={isDone ? 100 : progress}
        className={`h-2 ${isFailed ? "[&>div]:bg-destructive" : isDone ? "[&>div]:bg-[var(--color-neon-green)]" : ""}`}
      />
      <div className="flex items-center justify-between">
        <p className="text-[11px] text-muted-foreground font-mono">
          {isFailed
            ? `❌ 失败: ${taskStatus?.error ?? "未知错误"}`
            : isDone
              ? "✓ 完成"
              : message || (state === "PENDING" ? "等待执行..." : "处理中...")}
        </p>
        <p className="text-[11px] text-muted-foreground font-mono tabular-nums">
          {isDone ? "100%" : `${progress}%`}
        </p>
      </div>
    </div>
  );
}

// ============================================================================
// Step 1: Import Data (unchanged)
// ============================================================================

interface ImportPanelProps {
  projectId: string;
  status: ALStatusData;
  onNext: () => void;
  activeTaskId: string | null;
  setActiveTaskId: (id: string | null) => void;
}

export function ImportPanel({ projectId, status, onNext, activeTaskId, setActiveTaskId }: ImportPanelProps) {
  const [importPath, setImportPath] = useState("");
  const [importName, setImportName] = useState("");
  const queryClient = useQueryClient();

  const importMutation = useMutation({
    mutationFn: () =>
      imagesApi.importData(projectId, {
        name: importName || "import",
        source_type: "directory",
        source_path: importPath,
        recursive: true,
      }),
    onSuccess: (data) => {
      if (data.task_id) {
        setActiveTaskId(data.task_id);
      } else {
        // Manual type or instant completion
        handleTaskComplete();
      }
    },
  });

  const handleTaskComplete = useCallback(() => {
    setActiveTaskId(null);
    queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
    queryClient.invalidateQueries({ queryKey: ["images", projectId] });
    queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
    queryClient.invalidateQueries({ queryKey: ["sources", projectId] });
  }, [queryClient, projectId, setActiveTaskId]);

  const imageCount = status.steps.import_data.count;
  const isRunning = !!activeTaskId || importMutation.isPending;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-foreground">导入数据</h3>
          <p className="text-sm text-muted-foreground mt-1">
            导入图像数据到项目中进行分类标注
          </p>
        </div>
        {imageCount > 0 && (
          <div className="text-right">
            <p className="text-2xl font-mono text-[var(--color-neon-cyan)]">{imageCount}</p>
            <p className="text-xs text-muted-foreground">张图像</p>
          </div>
        )}
      </div>

      <div className="grid gap-4 p-4 border border-border rounded-lg bg-card">
        <div className="grid grid-cols-[1fr_auto] gap-2">
          <div className="space-y-2">
            <Input
              placeholder="数据源名称 (可选)"
              value={importName}
              onChange={(e) => setImportName(e.target.value)}
              className="font-mono text-sm"
              disabled={isRunning}
            />
            <Input
              placeholder="图像目录路径，例如 /data/images/"
              value={importPath}
              onChange={(e) => setImportPath(e.target.value)}
              className="font-mono text-sm"
              disabled={isRunning}
            />
          </div>
          <Button
            onClick={() => importMutation.mutate()}
            disabled={!importPath || isRunning}
            className="self-end"
          >
            {isRunning ? "导入中..." : "扫描导入"}
          </Button>
        </div>

        {/* Progress bar for active import task */}
        {activeTaskId && (
          <TaskProgressBar
            projectId={projectId}
            taskId={activeTaskId}
            onComplete={handleTaskComplete}
            label="导入进度"
          />
        )}
      </div>

      {imageCount > 0 && !isRunning && (
        <div className="flex justify-end">
          <Button onClick={onNext} variant="default">
            下一步：构建测试集 →
          </Button>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// Step 2: Build & Annotate Test Set
// ============================================================================

interface BuildTestSetPanelProps {
  projectId: string;
  status: ALStatusData;
  onNext: () => void;
}

export function BuildTestSetPanel({ projectId, status, onNext }: BuildTestSetPanelProps) {
  const queryClient = useQueryClient();
  const [dsName, setDsName] = useState("");
  const [sampleCount, setSampleCount] = useState(100);
  const [strategy, setStrategy] = useState("random");

  const { data: datasets } = useQuery({
    queryKey: ["datasets", projectId],
    queryFn: () => trainingApi.listDatasets(projectId),
  });

  const testDatasets = datasets?.filter((d: DatasetData) => d.dataset_type === "test") ?? [];
  const hasTestDataset = testDatasets.length > 0;
  // Check if ALL test datasets have 0 images (empty — e.g. after data source deletion)
  const allTestDatasetsEmpty = hasTestDataset && testDatasets.every((d: DatasetData) => (d.image_count ?? 0) === 0);
  const testCount = status.steps.build_test.test_count;
  const totalImages = status.steps.build_test.total_images ?? 0;
  const labeledCount = status.steps.build_test.labeled_count;

  const createMutation = useMutation({
    mutationFn: () =>
      trainingApi.createDataset(projectId, {
        name: dsName || `test_${new Date().toISOString().slice(0, 10)}`,
        dataset_type: "test",
        sample_count: sampleCount,
        sample_strategy: strategy,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["datasets", projectId] });
      queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
      setDsName("");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (datasetId: string) => trainingApi.deleteDataset(projectId, datasetId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["datasets", projectId] });
      queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
    },
  });

  // Determine current sub-phase
  // If all test datasets are empty (0 images), treat as "sample" phase
  const phase: "sample" | "annotate" | "done" = (!hasTestDataset || allTestDatasetsEmpty)
    ? "sample"
    : status.steps.build_test.completed
      ? "done"
      : "annotate";

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-foreground">构建并标注测试集</h3>
          <p className="text-sm text-muted-foreground mt-1">
            {phase === "sample" && "从未标注池中采样图像创建测试集"}
            {phase === "annotate" && "测试集已创建，请完成标注"}
            {phase === "done" && "测试集标注完成"}
          </p>
        </div>
        <div className="flex gap-4">
          <div className="text-center">
            <p className={`text-lg font-mono ${hasTestDataset ? "text-[var(--color-neon-green)]" : "text-muted-foreground"}`}>
              {testCount}
            </p>
            <p className="text-xs text-muted-foreground">测试集</p>
          </div>
          {totalImages > 0 && (
            <div className="text-center">
              <p className="text-lg font-mono text-[var(--color-neon-cyan)]">
                {labeledCount}/{totalImages}
              </p>
              <p className="text-xs text-muted-foreground">已标注</p>
            </div>
          )}
        </div>
      </div>

      {/* Phase A: Sampling */}
      {phase === "sample" && (
        <div className="grid gap-4 p-4 border border-border rounded-lg bg-card">
          <h4 className="text-sm font-semibold text-muted-foreground">采样配置</h4>
          <div className="grid grid-cols-[1fr_auto_auto_auto] gap-2 items-end">
            <Input
              placeholder="测试集名称"
              value={dsName}
              onChange={(e) => setDsName(e.target.value)}
              className="font-mono text-sm"
            />
            <Select value={strategy} onValueChange={setStrategy}>
              <SelectTrigger className="w-32">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="random">随机采样</SelectItem>
                <SelectItem value="balanced">平衡采样</SelectItem>
                <SelectItem value="metadata">按元数据</SelectItem>
              </SelectContent>
            </Select>
            <Input
              type="number"
              value={sampleCount}
              onChange={(e) => setSampleCount(parseInt(e.target.value) || 50)}
              className="w-24 font-mono text-sm"
              placeholder="数量"
              min={10}
            />
            <Button
              onClick={() => createMutation.mutate()}
              disabled={createMutation.isPending}
            >
              {createMutation.isPending ? "采样中..." : "采样创建"}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            从未分配的图像池中采样指定数量的图像组成测试集
          </p>
        </div>
      )}

      {/* Existing test datasets */}
      {testDatasets.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-sm font-semibold text-muted-foreground">已有测试集</h4>
          {testDatasets.map((ds: DatasetData) => {
            const isEmpty = (ds.image_count ?? 0) === 0;
            return (
              <div
                key={ds.id}
                className={`flex items-center justify-between p-3 border rounded-lg bg-card ${isEmpty ? "border-destructive/30" : "border-border"}`}
              >
                <div className="flex items-center gap-3">
                  <span className="text-xs px-2 py-0.5 rounded-full bg-red-500/10 text-red-400 font-mono">
                    test
                  </span>
                  <span className="text-sm">{ds.name}</span>
                </div>
                <div className="flex items-center gap-3">
                  <span className={`text-sm font-mono ${isEmpty ? "text-destructive" : "text-muted-foreground"}`}>
                    {ds.image_count ?? 0} 张
                  </span>
                  {isEmpty ? (
                    <Button
                      size="sm"
                      variant="destructive"
                      onClick={() => deleteMutation.mutate(ds.id)}
                      disabled={deleteMutation.isPending}
                    >
                      {deleteMutation.isPending ? "删除中..." : "删除空数据集"}
                    </Button>
                  ) : (
                    <Link href={`/workbench/${projectId}?dataset=${ds.id}`}>
                      <Button size="sm" variant="outline">
                        标注此测试集
                      </Button>
                    </Link>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Phase B: Annotate prompt */}
      {phase === "annotate" && (
        <div className="p-4 border border-[var(--color-neon-yellow)]/30 rounded-lg bg-[var(--color-neon-yellow)]/5">
          <p className="text-sm text-[var(--color-neon-yellow)]">
            测试集已创建，请打开标注工作台完成全部标注后再进入下一步。
          </p>
        </div>
      )}

      {/* Phase C: Done */}
      {phase === "done" && (
        <div className="flex justify-end">
          <Button onClick={onNext} variant="default">
            下一步：构建训练集 →
          </Button>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// Step 3: Build & Annotate Train Set
// ============================================================================

interface BuildTrainSetPanelProps {
  projectId: string;
  status: ALStatusData;
  onNext: () => void;
}

export function BuildTrainSetPanel({ projectId, status, onNext }: BuildTrainSetPanelProps) {
  const queryClient = useQueryClient();
  const [dsName, setDsName] = useState("");
  const [sampleCount, setSampleCount] = useState(200);
  const [strategy, setStrategy] = useState("balanced");

  const { data: datasets } = useQuery({
    queryKey: ["datasets", projectId],
    queryFn: () => trainingApi.listDatasets(projectId),
  });

  const trainDatasets = datasets?.filter((d: DatasetData) => d.dataset_type === "train") ?? [];
  const hasTrainDataset = trainDatasets.length > 0;
  const allTrainDatasetsEmpty = hasTrainDataset && trainDatasets.every((d: DatasetData) => (d.image_count ?? 0) === 0);
  const trainCount = status.steps.build_train.train_count;
  const trainTotalImages = status.steps.build_train.total_images ?? 0;
  const labeledCount = status.steps.build_train.labeled_count;

  // Active AL queues (from Step 6 loop-back: both refine and expand)
  // Filter out queues with 0 items (stale / generation failures)
  const refineQueues = status.active_queues.filter(
    (q) => q.queue_type.startsWith("refine_") && q.total_items > 0
  );
  const expansionQueues = status.active_queues.filter(
    (q) => q.queue_type.startsWith("expand_") && q.total_items > 0
  );
  const allALQueues = [...refineQueues, ...expansionQueues];
  const hasALQueues = allALQueues.length > 0;

  const createMutation = useMutation({
    mutationFn: () =>
      trainingApi.createDataset(projectId, {
        name: dsName || `train_${new Date().toISOString().slice(0, 10)}`,
        dataset_type: "train",
        sample_count: sampleCount,
        sample_strategy: strategy,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["datasets", projectId] });
      queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
      setDsName("");
    },
  });

  const deleteTrainMutation = useMutation({
    mutationFn: (datasetId: string) => trainingApi.deleteDataset(projectId, datasetId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["datasets", projectId] });
      queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
    },
  });

  const phase: "sample" | "annotate" | "done" = (!hasTrainDataset || allTrainDatasetsEmpty)
    ? "sample"
    : status.steps.build_train.completed
      ? "done"
      : "annotate";

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-foreground">构建并标注训练集</h3>
          <p className="text-sm text-muted-foreground mt-1">
            {hasALQueues
              ? "AL 队列已生成，请处理队列并完成标注后再训练"
              : phase === "sample"
                ? "从未标注池中采样图像创建训练集"
                : phase === "annotate"
                  ? "训练集已创建，请完成标注"
                  : "训练集标注完成"}
          </p>
        </div>
        <div className="flex gap-4">
          <div className="text-center">
            <p className={`text-lg font-mono ${hasTrainDataset ? "text-[var(--color-neon-green)]" : "text-muted-foreground"}`}>
              {trainCount}
            </p>
            <p className="text-xs text-muted-foreground">训练集</p>
          </div>
          {trainTotalImages > 0 && (
            <div className="text-center">
              <p className="text-lg font-mono text-[var(--color-neon-cyan)]">
                {labeledCount}/{trainTotalImages}
              </p>
              <p className="text-xs text-muted-foreground">已标注</p>
            </div>
          )}
        </div>
      </div>

      {/* AL queues (from Step 6 loop-back: refine + expand) */}
      {refineQueues.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-sm font-semibold text-[var(--color-neon-yellow)]">
            精炼重标队列（迭代 #{status.current_iteration}）
          </h4>
          <p className="text-[10px] text-muted-foreground">
            低置信度或预测错误的样本，请核查并修正标注
          </p>
          {refineQueues.map((q) => (
            <div
              key={q.id}
              className="flex items-center justify-between p-3 border border-[var(--color-neon-yellow)]/30 rounded-lg bg-card"
            >
              <div className="flex items-center gap-3">
                <span className="text-xs px-2 py-0.5 rounded-full bg-[var(--color-neon-yellow)]/10 text-[var(--color-neon-yellow)] font-mono">
                  {q.queue_type.replace("refine_", "")}
                </span>
                <span className="text-sm font-medium">{q.name}</span>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-xs text-muted-foreground font-mono">
                  {q.completed_items}/{q.total_items}
                </span>
                <div className="w-24 h-1.5 bg-muted rounded-full overflow-hidden">
                  <div
                    className="h-full bg-[var(--color-neon-yellow)] rounded-full transition-all"
                    style={{ width: `${q.total_items > 0 ? (q.completed_items / q.total_items) * 100 : 0}%` }}
                  />
                </div>
                <Link href={`/workbench/${projectId}?queue=${q.id}`}>
                  <Button size="sm" variant="outline">
                    重标
                  </Button>
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}

      {expansionQueues.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-sm font-semibold text-[var(--color-neon-magenta)]">
            扩展采样队列（迭代 #{status.current_iteration}）
          </h4>
          <p className="text-[10px] text-muted-foreground">
            从未标注池中智能采样的新图像，请完成标注
          </p>
          {expansionQueues.map((q) => (
            <div
              key={q.id}
              className="flex items-center justify-between p-3 border border-[var(--color-neon-magenta)]/30 rounded-lg bg-card"
            >
              <div className="flex items-center gap-3">
                <span className="text-xs px-2 py-0.5 rounded-full bg-[var(--color-neon-magenta)]/10 text-[var(--color-neon-magenta)] font-mono">
                  {q.queue_type.replace("expand_", "")}
                </span>
                <span className="text-sm font-medium">{q.name}</span>
              </div>
              <div className="flex items-center gap-3">
                <span className="text-xs text-muted-foreground font-mono">
                  {q.completed_items}/{q.total_items}
                </span>
                <div className="w-24 h-1.5 bg-muted rounded-full overflow-hidden">
                  <div
                    className="h-full bg-[var(--color-neon-magenta)] rounded-full transition-all"
                    style={{ width: `${q.total_items > 0 ? (q.completed_items / q.total_items) * 100 : 0}%` }}
                  />
                </div>
                <Link href={`/workbench/${projectId}?queue=${q.id}`}>
                  <Button size="sm" variant="outline">
                    标注
                  </Button>
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Phase A: Sampling */}
      {phase === "sample" && !hasALQueues && (
        <div className="grid gap-4 p-4 border border-border rounded-lg bg-card">
          <h4 className="text-sm font-semibold text-muted-foreground">采样配置</h4>
          <div className="grid grid-cols-[1fr_auto_auto_auto] gap-2 items-end">
            <Input
              placeholder="训练集名称"
              value={dsName}
              onChange={(e) => setDsName(e.target.value)}
              className="font-mono text-sm"
            />
            <Select value={strategy} onValueChange={setStrategy}>
              <SelectTrigger className="w-32">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="random">随机采样</SelectItem>
                <SelectItem value="balanced">平衡采样</SelectItem>
                <SelectItem value="metadata">按元数据</SelectItem>
              </SelectContent>
            </Select>
            <Input
              type="number"
              value={sampleCount}
              onChange={(e) => setSampleCount(parseInt(e.target.value) || 100)}
              className="w-24 font-mono text-sm"
              placeholder="数量"
              min={20}
            />
            <Button
              onClick={() => createMutation.mutate()}
              disabled={createMutation.isPending}
            >
              {createMutation.isPending ? "采样中..." : "采样创建"}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">
            平衡采样会基于目录结构或已有元信息均匀抽取各类别图像
          </p>
        </div>
      )}

      {/* Existing train datasets */}
      {trainDatasets.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-sm font-semibold text-muted-foreground">已有训练集</h4>
          {trainDatasets.map((ds: DatasetData) => {
            const isEmpty = (ds.image_count ?? 0) === 0;
            return (
              <div
                key={ds.id}
                className={`flex items-center justify-between p-3 border rounded-lg bg-card ${isEmpty ? "border-destructive/30" : "border-border"}`}
              >
                <div className="flex items-center gap-3">
                  <span className="text-xs px-2 py-0.5 rounded-full bg-blue-500/10 text-blue-400 font-mono">
                    train
                  </span>
                  <span className="text-sm">{ds.name}</span>
                </div>
                <div className="flex items-center gap-3">
                  <span className={`text-sm font-mono ${isEmpty ? "text-destructive" : "text-muted-foreground"}`}>
                    {ds.image_count ?? 0} 张
                  </span>
                  {isEmpty ? (
                    <Button
                      size="sm"
                      variant="destructive"
                      onClick={() => deleteTrainMutation.mutate(ds.id)}
                      disabled={deleteTrainMutation.isPending}
                    >
                      {deleteTrainMutation.isPending ? "删除中..." : "删除空数据集"}
                    </Button>
                  ) : (
                    <Link href={`/workbench/${projectId}?dataset=${ds.id}`}>
                      <Button size="sm" variant="outline">
                        标注此训练集
                      </Button>
                    </Link>
                  )}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Phase B: Annotate prompt */}
      {phase === "annotate" && !hasALQueues && (
        <div className="p-4 border border-[var(--color-neon-yellow)]/30 rounded-lg bg-[var(--color-neon-yellow)]/5">
          <p className="text-sm text-[var(--color-neon-yellow)]">
            训练集已创建，请打开标注工作台完成全部标注后再进入下一步。
          </p>
        </div>
      )}

      {/* Class distribution (all labeled data so far — helps decide sampling strategy) */}
      {status.class_distribution.total_labeled > 0 && (
        <ClassDistributionChart
          distribution={status.class_distribution}
          title="当前标注分布（全项目）"
          subtitle="基于所有已标注图像，可参考此分布选择训练集采样策略"
        />
      )}

      {/* Phase C: Done */}
      {(phase === "done" || (hasTrainDataset && hasALQueues)) && (
        <div className="flex justify-end">
          <Button onClick={onNext} variant="default">
            下一步：训练模型 →
          </Button>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// Step 4: Train Model (mostly unchanged)
// ============================================================================

interface TrainPanelProps {
  projectId: string;
  status: ALStatusData;
  onNext: () => void;
}

export function TrainPanel({ projectId, status, onNext }: TrainPanelProps) {
  const queryClient = useQueryClient();
  const [trainDatasetId, setTrainDatasetId] = useState("");
  const [testDatasetId, setTestDatasetId] = useState("");
  const [valRatio, setValRatio] = useState(0.15);
  const [gpuCount, setGpuCount] = useState(1);
  const [activeTaskId, setActiveTaskId] = useState<string | null>(null);

  // Training config state
  const [backbone, setBackbone] = useState("mobilenet_v3_large");
  const [epochs, setEpochs] = useState(50);
  const [batchSize, setBatchSize] = useState(32);
  const [lr, setLr] = useState(0.001);

  const { data: datasets } = useQuery({
    queryKey: ["datasets", projectId],
    queryFn: () => trainingApi.listDatasets(projectId),
  });

  const { data: experiments } = useQuery({
    queryKey: ["experiments", projectId],
    queryFn: () => trainingApi.listExperiments(projectId),
  });

  // Check if there are pending AL queues (annotation not yet done)
  const pendingALQueues = status.active_queues.filter(
    (q) => (q.queue_type.startsWith("refine_") || q.queue_type.startsWith("expand_")) && q.completed_items < q.total_items
  );
  const hasPendingQueues = pendingALQueues.length > 0;

  // Poll task status
  const { data: taskStatus } = useQuery({
    queryKey: ["task-status", projectId, activeTaskId],
    queryFn: () => tasksApi.getStatus(projectId, activeTaskId!),
    enabled: !!activeTaskId,
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      if (state === "SUCCESS" || state === "FAILURE") return false;
      return 3000;
    },
  });

  // Handle task completion/failure
  useEffect(() => {
    if (!taskStatus) return;
    if (taskStatus.state === "SUCCESS") {
      queryClient.invalidateQueries({ queryKey: ["experiments", projectId] });
      queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
      const timer = setTimeout(() => setActiveTaskId(null), 2000);
      return () => clearTimeout(timer);
    }
  }, [taskStatus?.state, queryClient, projectId]);

  const trainMutation = useMutation({
    mutationFn: () =>
      trainingApi.startTraining(projectId, {
        config: {
          model: { backbone, pretrained: true, freeze_backbone: false },
          optimizer: { name: "adamw", lr, weight_decay: 0.01 },
          trainer: { epochs, batch_size: batchSize },
        },
        train_dataset_id: trainDatasetId,
        test_dataset_id: testDatasetId || undefined,
        val_ratio: valRatio,
        gpu_count: gpuCount,
      }),
    onSuccess: (data) => {
      setActiveTaskId(data.task_id);
      queryClient.invalidateQueries({ queryKey: ["experiments", projectId] });
    },
  });

  const trainDs = datasets?.filter((d: DatasetData) => d.dataset_type === "train") ?? [];
  const testDs = datasets?.filter((d: DatasetData) => d.dataset_type === "test") ?? [];

  const isTraining = taskStatus?.state === "PROGRESS" || taskStatus?.state === "STARTED";
  const isFailed = taskStatus?.state === "FAILURE";
  const isTaskDone = taskStatus?.state === "SUCCESS";
  const hasCompleted = (status.steps.train.count ?? 0) > 0;

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-foreground">训练模型</h3>
          <p className="text-sm text-muted-foreground mt-1">
            配置训练参数并启动训练
          </p>
        </div>
        <div className="text-right">
          <p className="text-2xl font-mono text-[var(--color-neon-cyan)]">{status.steps.train.count}</p>
          <p className="text-xs text-muted-foreground">已完成训练</p>
        </div>
      </div>

      {/* Pending AL queues notice — annotation should happen in Step 3 */}
      {hasPendingQueues && (
        <div className="p-4 border border-[var(--color-neon-yellow)]/30 rounded-lg bg-[var(--color-neon-yellow)]/5 space-y-2">
          <p className="text-sm text-[var(--color-neon-yellow)] font-medium">
            有 {pendingALQueues.length} 个标注队列尚未完成
          </p>
          <p className="text-xs text-muted-foreground">
            请先返回「构建并标注训练集」步骤完成队列标注，再开始训练。
          </p>
          <ul className="text-xs text-muted-foreground space-y-1">
            {pendingALQueues.map((q) => (
              <li key={q.id} className="font-mono">
                {q.name}: {q.completed_items}/{q.total_items} 已完成
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Training Config */}
      <div className="grid gap-4 p-4 border border-border rounded-lg bg-card">
        <h4 className="text-sm font-semibold text-muted-foreground">训练配置</h4>

        <div className="grid grid-cols-2 gap-4">
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">训练集</label>
            <Select value={trainDatasetId} onValueChange={setTrainDatasetId}>
              <SelectTrigger>
                <SelectValue placeholder="选择训练集" />
              </SelectTrigger>
              <SelectContent>
                {trainDs.map((d: DatasetData) => (
                  <SelectItem key={d.id} value={d.id}>
                    {d.name} ({d.image_count} 张)
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">测试集</label>
            <Select value={testDatasetId} onValueChange={setTestDatasetId}>
              <SelectTrigger>
                <SelectValue placeholder="选择测试集" />
              </SelectTrigger>
              <SelectContent>
                {testDs.map((d: DatasetData) => (
                  <SelectItem key={d.id} value={d.id}>
                    {d.name} ({d.image_count} 张)
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        </div>

        <div className="grid grid-cols-4 gap-4">
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">模型骨架</label>
            <Select value={backbone} onValueChange={setBackbone}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="mobilenet_v3_large">MobileNetV3-Large</SelectItem>
                <SelectItem value="mobilenet_v3_small">MobileNetV3-Small</SelectItem>
                <SelectItem value="mobilenet_v2">MobileNetV2</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">Epochs</label>
            <Input
              type="number"
              value={epochs}
              onChange={(e) => setEpochs(parseInt(e.target.value) || 50)}
              className="font-mono"
            />
          </div>
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">Batch Size</label>
            <Input
              type="number"
              value={batchSize}
              onChange={(e) => setBatchSize(parseInt(e.target.value) || 32)}
              className="font-mono"
            />
          </div>
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">Learning Rate</label>
            <Input
              type="number"
              step={0.0001}
              value={lr}
              onChange={(e) => setLr(parseFloat(e.target.value) || 0.001)}
              className="font-mono"
            />
          </div>
        </div>

        <div className="grid grid-cols-3 gap-4">
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">
              验证集比例: {Math.round(valRatio * 100)}%
            </label>
            <Slider
              value={[valRatio]}
              onValueChange={([v]) => setValRatio(v)}
              min={0.05}
              max={0.3}
              step={0.05}
            />
          </div>
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">GPU 数量</label>
            <Input
              type="number"
              value={gpuCount}
              onChange={(e) => setGpuCount(parseInt(e.target.value) || 1)}
              className="font-mono"
              min={1}
              max={8}
            />
          </div>
        </div>

        <div className="space-y-3">
          <div className="flex items-center gap-3">
            <Button
              onClick={() => trainMutation.mutate()}
              disabled={!trainDatasetId || trainMutation.isPending || isTraining}
            >
              {isTraining ? "训练中..." : trainMutation.isPending ? "提交中..." : "开始训练"}
            </Button>
            {isFailed && (
              <Button
                variant="outline"
                size="sm"
                className="text-destructive border-destructive/30"
                onClick={() => setActiveTaskId(null)}
              >
                清除错误
              </Button>
            )}
          </div>

          {/* Task progress / error display */}
          {activeTaskId && (
            <div className="space-y-2 p-3 border border-border rounded-lg bg-card/50">
              {isFailed ? (
                <div className="space-y-1">
                  <Progress value={100} className="h-2 [&>div]:bg-destructive" />
                  <p className="text-xs text-destructive font-mono">
                    训练失败: {taskStatus?.error ?? "未知错误"}
                  </p>
                </div>
              ) : isTaskDone ? (
                <div className="space-y-1">
                  <Progress value={100} className="h-2 [&>div]:bg-[var(--color-neon-green)]" />
                  <p className="text-xs text-[var(--color-neon-green)] font-mono">✓ 训练完成</p>
                </div>
              ) : (
                <div className="space-y-1">
                  <Progress value={taskStatus?.meta?.progress ?? 0} className="h-2" />
                  <div className="flex items-center justify-between">
                    <p className="text-xs text-muted-foreground font-mono">
                      {taskStatus?.meta?.message
                        ?? (taskStatus?.meta?.stage as string)
                        ?? (taskStatus?.state === "PENDING" ? "等待执行..." : "处理中...")}
                    </p>
                    <p className="text-xs text-muted-foreground font-mono tabular-nums">
                      {taskStatus?.meta?.progress ?? 0}%
                    </p>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>

      {/* Experiments history */}
      {experiments && experiments.length > 0 && (
        <div className="space-y-2">
          <h4 className="text-sm font-semibold text-muted-foreground">训练历史</h4>
          {experiments.slice(0, 5).map((exp: ExperimentData) => {
            const bestEpoch = exp.metrics?.best_epoch as Record<string, number> | undefined;
            const valAcc = bestEpoch?.val_accuracy;
            const valF1 = bestEpoch?.val_f1;
            const hasMetrics = exp.status === "completed" && (valAcc != null || valF1 != null);
            return (
              <div
                key={exp.id}
                className="flex items-center justify-between p-3 border border-border rounded-lg bg-card"
              >
                <div className="flex items-center gap-3">
                  <span
                    className={`w-2 h-2 rounded-full ${
                      exp.status === "completed"
                        ? "bg-[var(--color-neon-green)]"
                        : exp.status === "running"
                          ? "bg-[var(--color-neon-yellow)] animate-pulse"
                          : exp.status === "failed"
                            ? "bg-red-500"
                            : "bg-muted"
                    }`}
                  />
                  <span className="text-sm font-medium">{exp.name}</span>
                </div>
                <div className="flex items-center gap-3">
                  {hasMetrics && (
                    <div className="flex items-center gap-2 text-xs font-mono">
                      {valAcc != null && (
                        <span className="text-[var(--color-neon-cyan)]">
                          acc={(valAcc * 100).toFixed(1)}%
                        </span>
                      )}
                      {valF1 != null && (
                        <span className="text-[var(--color-neon-green)]">
                          f1={(valF1 * 100).toFixed(1)}%
                        </span>
                      )}
                    </div>
                  )}
                  <span className="text-xs text-muted-foreground font-mono">
                    {exp.status}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {hasCompleted && (
        <div className="flex justify-end">
          <Button onClick={onNext} variant="default">
            下一步：推理评估 →
          </Button>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// Step 5: Evaluate — Auto eval list + manual trigger + metrics dashboard
// ============================================================================

interface EvalPanelProps {
  projectId: string;
  status: ALStatusData;
  onNext: () => void;
}

export function EvalPanel({ projectId, status, onNext }: EvalPanelProps) {
  const queryClient = useQueryClient();
  // Filters
  const [filterCkptType, setFilterCkptType] = useState<string>("all");
  const [filterStatus, setFilterStatus] = useState<string>("all");
  const [filterDsType, setFilterDsType] = useState<string>("all");
  // Manual eval dialog
  const [showManualDialog, setShowManualDialog] = useState(false);
  const [manualCkptId, setManualCkptId] = useState("");
  const [manualDatasetId, setManualDatasetId] = useState("");
  // Detail expansion
  const [expandedRunId, setExpandedRunId] = useState<string | null>(null);

  // ── Data queries ──

  const { data: summary } = useQuery({
    queryKey: ["experiments-summary", projectId],
    queryFn: () => trainingApi.getExperimentsSummary(projectId, 10),
  });

  // Evaluation runs (persistent) — auto-refresh every 5s
  const { data: evalRuns = [], isLoading: evalRunsLoading } = useQuery({
    queryKey: ["evaluation-runs", projectId],
    queryFn: () => trainingApi.listEvaluations(projectId),
    refetchInterval: (query) => {
      const data = query.state.data;
      const hasActive = data?.some(
        (r: EvaluationRunData) => r.status === "pending" || r.status === "running"
      );
      return hasActive ? 5000 : 30000;
    },
  });

  // All checkpoints (for manual eval selector)
  const { data: allModels } = useQuery({
    queryKey: ["models", projectId, "all"],
    queryFn: () => trainingApi.listModels(projectId),
  });

  const { data: datasets } = useQuery({
    queryKey: ["datasets", projectId],
    queryFn: () => trainingApi.listDatasets(projectId),
  });

  // ── Mutations ──

  const createEvalMutation = useMutation({
    mutationFn: (params: { checkpoint_id: string; dataset_id: string }) =>
      trainingApi.createEvaluation(projectId, params),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["evaluation-runs", projectId] });
      setShowManualDialog(false);
      setManualCkptId("");
      setManualDatasetId("");
    },
  });

  const retryMutation = useMutation({
    mutationFn: (evalId: string) => trainingApi.retryEvaluation(projectId, evalId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["evaluation-runs", projectId] });
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (evalId: string) => trainingApi.deleteEvaluation(projectId, evalId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["evaluation-runs", projectId] });
      if (expandedRunId) setExpandedRunId(null);
    },
  });

  // ── Filtered runs ──

  const filteredRuns = evalRuns.filter((r: EvaluationRunData) => {
    if (filterCkptType !== "all" && r.checkpoint_type !== filterCkptType) return false;
    if (filterStatus !== "all" && r.status !== filterStatus) return false;
    if (filterDsType !== "all" && r.dataset_type !== filterDsType) return false;
    return true;
  });

  // ── Summary stats from latest completed evals ──

  const completedRuns = evalRuns.filter((r: EvaluationRunData) => r.status === "completed" && r.metrics);
  const latestTest = completedRuns.find((r: EvaluationRunData) => r.dataset_type === "test");
  const latestTrain = completedRuns.find((r: EvaluationRunData) => r.dataset_type === "train");

  const pendingOrRunning = evalRuns.filter(
    (r: EvaluationRunData) => r.status === "pending" || r.status === "running"
  ).length;
  const failedCount = evalRuns.filter((r: EvaluationRunData) => r.status === "failed").length;

  // Summary data
  const expSummaries = summary?.experiments ?? [];
  const hasSummary = expSummaries.length > 0;

  return (
    <div className="space-y-6">
      {/* ── Header ── */}
      <div className="flex items-center justify-between">
        <div>
          <h3 className="text-lg font-semibold text-foreground">评估中心</h3>
          <p className="text-sm text-muted-foreground mt-1">
            训练完成后自动评估，也可手动触发任意模型的评估
          </p>
        </div>
        <div className="text-right">
          <p className="text-2xl font-mono text-[var(--color-neon-cyan)]">{completedRuns.length}</p>
          <p className="text-xs text-muted-foreground">项评估完成</p>
        </div>
      </div>

      {/* ── Quick Stats Bar ── */}
      <div className="grid grid-cols-4 gap-3">
        <div className="p-3 rounded-lg border border-[var(--color-neon-cyan)]/20 bg-card text-center">
          <p className="text-lg font-mono text-[var(--color-neon-cyan)]">
            {latestTest?.metrics?.accuracy != null
              ? `${(latestTest.metrics.accuracy * 100).toFixed(1)}%`
              : "—"}
          </p>
          <p className="text-[10px] text-muted-foreground">Test Acc</p>
        </div>
        <div className="p-3 rounded-lg border border-[var(--color-neon-green)]/20 bg-card text-center">
          <p className="text-lg font-mono text-[var(--color-neon-green)]">
            {latestTest?.metrics?.f1_macro != null
              ? `${(latestTest.metrics.f1_macro * 100).toFixed(1)}%`
              : "—"}
          </p>
          <p className="text-[10px] text-muted-foreground">Test F1</p>
        </div>
        <div className="p-3 rounded-lg border border-[var(--color-neon-cyan)]/20 bg-card text-center">
          <p className="text-lg font-mono text-[var(--color-neon-cyan)]">
            {latestTrain?.metrics?.f1_macro != null
              ? `${(latestTrain.metrics.f1_macro * 100).toFixed(1)}%`
              : "—"}
          </p>
          <p className="text-[10px] text-muted-foreground">Train F1</p>
        </div>
        <div className="p-3 rounded-lg border border-border bg-card text-center">
          {pendingOrRunning > 0 ? (
            <>
              <p className="text-lg font-mono text-yellow-400 animate-pulse">{pendingOrRunning}</p>
              <p className="text-[10px] text-muted-foreground">进行中</p>
            </>
          ) : failedCount > 0 ? (
            <>
              <p className="text-lg font-mono text-destructive">{failedCount}</p>
              <p className="text-[10px] text-muted-foreground">失败</p>
            </>
          ) : (
            <>
              <p className="text-lg font-mono text-muted-foreground">{evalRuns.length}</p>
              <p className="text-[10px] text-muted-foreground">总评估数</p>
            </>
          )}
        </div>
      </div>

      {/* ======== Experiment Overview (kept from before) ======== */}
      {hasSummary && (
        <div className="grid gap-4 p-4 border border-[var(--color-neon-cyan)]/20 rounded-lg bg-card">
          <h4 className="text-sm font-semibold text-[var(--color-neon-cyan)]">
            实验效果概览
          </h4>
          {expSummaries.length >= 3 && <ExperimentTrendChart experiments={expSummaries} />}
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono">
              <thead>
                <tr className="border-b border-border">
                  <th className="text-left py-1.5 px-2 text-muted-foreground">实验</th>
                  <th className="text-left py-1.5 px-2 text-muted-foreground">数据集</th>
                  <th className="text-left py-1.5 px-2 text-muted-foreground">骨架</th>
                  <th className="text-right py-1.5 px-2 text-muted-foreground">Val Acc</th>
                  <th className="text-right py-1.5 px-2 text-muted-foreground">Val F1</th>
                  <th className="text-right py-1.5 px-2 text-muted-foreground">Test Acc</th>
                  <th className="text-right py-1.5 px-2 text-muted-foreground">Test F1</th>
                </tr>
              </thead>
              <tbody>
                {expSummaries.map((exp) => (
                  <tr key={exp.experiment_id} className="border-b border-border/50 hover:bg-secondary/50">
                    <td className="py-1.5 px-2 max-w-[140px] truncate" title={exp.name}>{exp.name}</td>
                    <td className="py-1.5 px-2 max-w-[100px] truncate text-muted-foreground" title={exp.dataset_name || "—"}>
                      {exp.dataset_name || "—"}
                    </td>
                    <td className="py-1.5 px-2 text-muted-foreground">{exp.backbone}</td>
                    <td className="py-1.5 px-2 text-right text-[var(--color-neon-cyan)]">
                      {exp.train_metrics?.val_accuracy != null
                        ? `${(exp.train_metrics.val_accuracy * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                    <td className="py-1.5 px-2 text-right text-[var(--color-neon-green)]">
                      {exp.train_metrics?.val_f1 != null
                        ? `${(exp.train_metrics.val_f1 * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                    <td className="py-1.5 px-2 text-right text-[var(--color-neon-cyan)]">
                      {exp.test_eval?.accuracy != null
                        ? `${(exp.test_eval.accuracy * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                    <td className="py-1.5 px-2 text-right text-[var(--color-neon-green)]">
                      {exp.test_eval?.f1_macro != null
                        ? `${(exp.test_eval.f1_macro * 100).toFixed(1)}%`
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {summary?.latest && (
            <LatestExperimentCard latest={summary.latest} previous={summary.previous} />
          )}
        </div>
      )}

      {/* ======== Evaluation Runs List ======== */}
      <div className="grid gap-4 p-4 border border-border rounded-lg bg-card">
        <div className="flex items-center justify-between">
          <h4 className="text-sm font-semibold text-muted-foreground">评估记录</h4>
          <Button
            size="sm"
            variant="outline"
            onClick={() => setShowManualDialog(true)}
          >
            + 手动评估
          </Button>
        </div>

        {/* Filters */}
        <div className="flex flex-wrap items-center gap-2">
          <Select value={filterCkptType} onValueChange={setFilterCkptType}>
            <SelectTrigger className="w-[120px] h-8 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部类型</SelectItem>
              <SelectItem value="best">best</SelectItem>
              <SelectItem value="last">last</SelectItem>
              <SelectItem value="epoch">epoch</SelectItem>
            </SelectContent>
          </Select>
          <Select value={filterStatus} onValueChange={setFilterStatus}>
            <SelectTrigger className="w-[120px] h-8 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部状态</SelectItem>
              <SelectItem value="completed">已完成</SelectItem>
              <SelectItem value="running">进行中</SelectItem>
              <SelectItem value="pending">等待中</SelectItem>
              <SelectItem value="failed">失败</SelectItem>
            </SelectContent>
          </Select>
          <Select value={filterDsType} onValueChange={setFilterDsType}>
            <SelectTrigger className="w-[120px] h-8 text-xs">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">全部数据</SelectItem>
              <SelectItem value="test">测试集</SelectItem>
              <SelectItem value="train">训练集</SelectItem>
            </SelectContent>
          </Select>
          <span className="text-xs text-muted-foreground ml-auto">
            {filteredRuns.length} / {evalRuns.length} 条记录
          </span>
        </div>

        {/* Runs list */}
        {evalRunsLoading ? (
          <p className="text-sm text-muted-foreground font-mono animate-pulse py-4 text-center">
            加载评估记录...
          </p>
        ) : filteredRuns.length === 0 ? (
          <p className="text-sm text-muted-foreground text-center py-6">
            {evalRuns.length === 0
              ? "暂无评估记录。训练完成后将自动触发评估，或点击「+ 手动评估」"
              : "没有匹配当前过滤条件的记录"}
          </p>
        ) : (
          <div className="space-y-2">
            {filteredRuns.map((run: EvaluationRunData) => (
              <EvalRunItem
                key={run.id}
                run={run}
                isExpanded={expandedRunId === run.id}
                onToggleExpand={() =>
                  setExpandedRunId(expandedRunId === run.id ? null : run.id)
                }
                onRetry={() => retryMutation.mutate(run.id)}
                onDelete={() => deleteMutation.mutate(run.id)}
                isRetrying={retryMutation.isPending}
              />
            ))}
          </div>
        )}
      </div>

      {/* ======== Manual Eval Dialog ======== */}
      {showManualDialog && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60">
          <div className="bg-card border border-border rounded-xl p-6 w-full max-w-md space-y-4 shadow-xl">
            <h4 className="text-sm font-semibold text-foreground">手动触发评估</h4>
            <p className="text-xs text-muted-foreground">
              选择一个模型检查点和数据集，系统将自动完成推理和评估。
            </p>

            <div className="space-y-2">
              <label className="text-xs text-muted-foreground">模型检查点</label>
              <Select value={manualCkptId} onValueChange={setManualCkptId}>
                <SelectTrigger>
                  <SelectValue placeholder="选择检查点" />
                </SelectTrigger>
                <SelectContent>
                  {allModels?.map((m: ModelCheckpointData) => (
                    <SelectItem key={m.id} value={m.id}>
                      <span className="font-mono text-xs">
                        {m.experiment_name || "?"} / {m.checkpoint_type}
                        {m.metrics && (m.metrics as Record<string, number>).val_f1 != null && (
                          ` (F1: ${((m.metrics as Record<string, number>).val_f1 * 100).toFixed(1)}%)`
                        )}
                      </span>
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-2">
              <label className="text-xs text-muted-foreground">数据集</label>
              <Select value={manualDatasetId} onValueChange={setManualDatasetId}>
                <SelectTrigger>
                  <SelectValue placeholder="选择数据集" />
                </SelectTrigger>
                <SelectContent>
                  {datasets?.map((d: DatasetData) => (
                    <SelectItem key={d.id} value={d.id}>
                      {d.name} ({d.dataset_type}, {d.image_count} 张)
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="flex justify-end gap-2 pt-2">
              <Button variant="ghost" size="sm" onClick={() => setShowManualDialog(false)}>
                取消
              </Button>
              <Button
                size="sm"
                disabled={!manualCkptId || !manualDatasetId || createEvalMutation.isPending}
                onClick={() =>
                  createEvalMutation.mutate({
                    checkpoint_id: manualCkptId,
                    dataset_id: manualDatasetId,
                  })
                }
              >
                {createEvalMutation.isPending ? "提交中..." : "开始评估"}
              </Button>
            </div>
          </div>
        </div>
      )}

      {status.steps.evaluate.completed && (
        <div className="flex justify-end">
          <Button onClick={onNext} variant="default">
            下一步：分析决策 →
          </Button>
        </div>
      )}
    </div>
  );
}

// ─── EvalRunItem: single evaluation run card ───

function EvalRunItem({
  run,
  isExpanded,
  onToggleExpand,
  onRetry,
  onDelete,
  isRetrying,
}: {
  run: EvaluationRunData;
  isExpanded: boolean;
  onToggleExpand: () => void;
  onRetry: () => void;
  onDelete: () => void;
  isRetrying: boolean;
}) {
  const statusConfig: Record<string, { color: string; label: string }> = {
    completed: { color: "text-[var(--color-neon-green)]", label: "完成" },
    running: { color: "text-yellow-400 animate-pulse", label: "运行中" },
    pending: { color: "text-muted-foreground animate-pulse", label: "等待中" },
    failed: { color: "text-destructive", label: "失败" },
  };
  const sc = statusConfig[run.status] ?? { color: "text-muted-foreground", label: run.status };

  return (
    <div className="border border-border rounded-lg overflow-hidden">
      {/* Summary row */}
      <div
        className="flex items-center gap-3 px-3 py-2 cursor-pointer hover:bg-secondary/30 transition-colors"
        onClick={run.status === "completed" ? onToggleExpand : undefined}
      >
        {/* Status dot */}
        <span className={`text-xs font-semibold shrink-0 w-14 ${sc.color}`}>
          {sc.label}
        </span>

        {/* Context */}
        <div className="flex-1 min-w-0">
          <p className="text-xs font-mono truncate">
            {run.experiment_name || "?"}
            <span className="text-muted-foreground"> / </span>
            <span className="text-[var(--color-neon-cyan)]">{run.checkpoint_type || "?"}</span>
            <span className="text-muted-foreground"> on </span>
            <span>{run.dataset_name || "?"}</span>
            <span className="text-muted-foreground">
              {" "}({run.dataset_type}
              {run.dataset_snapshot_version_tag
                ? ` ${run.dataset_snapshot_version_tag}`
                : run.dataset_version != null
                ? ` v${run.dataset_version}`
                : ""}
              )
            </span>
          </p>
        </div>

        {/* Metrics preview */}
        {run.status === "completed" && run.metrics && (
          <div className="flex gap-3 shrink-0 text-xs font-mono">
            <span className="text-[var(--color-neon-cyan)]">
              Acc {(run.metrics.accuracy * 100).toFixed(1)}%
            </span>
            <span className="text-[var(--color-neon-green)]">
              F1 {(run.metrics.f1_macro * 100).toFixed(1)}%
            </span>
          </div>
        )}

        {/* Triggered by badge */}
        <span className={`text-[10px] px-1.5 py-0.5 rounded shrink-0 ${
          run.triggered_by === "auto"
            ? "bg-[var(--color-neon-cyan)]/10 text-[var(--color-neon-cyan)]"
            : "bg-secondary text-muted-foreground"
        }`}>
          {run.triggered_by === "auto" ? "自动" : "手动"}
        </span>

        {/* Actions */}
        <div className="flex gap-1 shrink-0">
          {run.status === "failed" && (
            <Button
              variant="ghost"
              size="sm"
              className="h-6 px-2 text-xs text-yellow-400 hover:text-yellow-300"
              onClick={(e) => { e.stopPropagation(); onRetry(); }}
              disabled={isRetrying}
            >
              重试
            </Button>
          )}
          <Button
            variant="ghost"
            size="sm"
            className="h-6 px-2 text-xs text-destructive/60 hover:text-destructive"
            onClick={(e) => { e.stopPropagation(); onDelete(); }}
          >
            删除
          </Button>
        </div>
      </div>

      {/* Error message */}
      {run.status === "failed" && run.error_message && (
        <div className="px-3 py-2 border-t border-border bg-destructive/5">
          <p className="text-xs text-destructive font-mono break-all">
            {run.error_message}
          </p>
        </div>
      )}

      {/* Expanded detail (metrics dashboard) */}
      {isExpanded && run.status === "completed" && run.metrics && (
        <div className="border-t border-border p-4 bg-card/50">
          <MetricsDashboard metrics={run.metrics} />
        </div>
      )}
    </div>
  );
}

// ============================================================================
// Experiment Trend Chart (SVG sparkline for EvalPanel overview)
// ============================================================================

function ExperimentTrendChart({ experiments }: { experiments: ExperimentSummaryItem[] }) {
  // Reverse so oldest is on the left
  const data = [...experiments].reverse();
  const W = 400;
  const H = 80;
  const PAD = 24;

  const valF1s = data.map((e) => e.train_metrics?.val_f1 ?? null);
  const testF1s = data.map((e) => e.test_eval?.f1_macro ?? null);

  const allVals = [...valF1s, ...testF1s].filter((v): v is number => v != null);
  if (allVals.length === 0) return null;

  const minV = Math.min(...allVals) * 0.95;
  const maxV = Math.max(...allVals) * 1.05 || 1;
  const rangeV = maxV - minV || 0.01;

  const toX = (i: number) => PAD + (i / Math.max(data.length - 1, 1)) * (W - PAD * 2);
  const toY = (v: number) => H - PAD - ((v - minV) / rangeV) * (H - PAD * 2);

  const makePath = (values: (number | null)[]) => {
    const pts = values
      .map((v, i) => (v != null ? { x: toX(i), y: toY(v) } : null))
      .filter((p): p is { x: number; y: number } => p != null);
    if (pts.length < 2) return "";
    return pts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x} ${p.y}`).join(" ");
  };

  return (
    <div className="w-full">
      <p className="text-[10px] text-muted-foreground mb-1">
        F1 趋势 (
        <span className="text-[var(--color-neon-cyan)]">--- Val</span>
        {testF1s.some((v) => v != null) && (
          <span className="text-[var(--color-neon-green)]"> --- Test</span>
        )}
        )
      </p>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-20" preserveAspectRatio="none">
        {/* Grid lines */}
        {[0, 0.5, 1].map((frac) => {
          const y = H - PAD - frac * (H - PAD * 2);
          return (
            <line
              key={frac}
              x1={PAD}
              y1={y}
              x2={W - PAD}
              y2={y}
              stroke="currentColor"
              className="text-border"
              strokeWidth={0.5}
              strokeDasharray="4 4"
            />
          );
        })}
        {/* Val F1 line */}
        <path d={makePath(valF1s)} fill="none" stroke="var(--color-neon-cyan)" strokeWidth={2} />
        {/* Test F1 line */}
        <path d={makePath(testF1s)} fill="none" stroke="var(--color-neon-green)" strokeWidth={2} strokeDasharray="6 3" />
        {/* Data points */}
        {valF1s.map((v, i) =>
          v != null ? (
            <circle key={`v${i}`} cx={toX(i)} cy={toY(v)} r={3} fill="var(--color-neon-cyan)" />
          ) : null
        )}
        {testF1s.map((v, i) =>
          v != null ? (
            <circle key={`t${i}`} cx={toX(i)} cy={toY(v)} r={3} fill="var(--color-neon-green)" />
          ) : null
        )}
        {/* X-axis labels (experiment indices) */}
        {data.map((e, i) => (
          <text
            key={i}
            x={toX(i)}
            y={H - 4}
            textAnchor="middle"
            className="fill-muted-foreground"
            fontSize={8}
          >
            #{i + 1}
          </text>
        ))}
      </svg>
    </div>
  );
}

// ============================================================================
// Latest Experiment Card (for EvalPanel overview)
// ============================================================================

function LatestExperimentCard({
  latest,
  previous,
}: {
  latest: ExperimentSummaryItem;
  previous: ExperimentSummaryItem | null;
}) {
  const delta = (cur: number | null | undefined, prev: number | null | undefined) => {
    if (cur == null || prev == null) return null;
    return cur - prev;
  };

  const fmtDelta = (d: number | null) => {
    if (d == null) return null;
    const sign = d >= 0 ? "+" : "";
    return `${sign}${(d * 100).toFixed(1)}%`;
  };

  const DeltaBadge = ({ value }: { value: number | null }) => {
    if (value == null) return null;
    const color = value > 0
      ? "text-[var(--color-neon-green)]"
      : value < 0
        ? "text-destructive"
        : "text-muted-foreground";
    return <span className={`text-[10px] font-mono ${color}`}>{fmtDelta(value)}</span>;
  };

  const tm = latest.train_metrics;
  const te = latest.test_eval;
  const ptm = previous?.train_metrics;
  const pte = previous?.test_eval;

  return (
    <div className="p-3 border border-[var(--color-neon-cyan)]/20 rounded-lg bg-[var(--color-neon-cyan)]/5">
      <div className="flex items-center justify-between mb-2">
        <p className="text-xs font-semibold text-[var(--color-neon-cyan)]">
          最新实验: {latest.name}
        </p>
        <span className="text-[10px] text-muted-foreground font-mono">{latest.backbone}</span>
      </div>
      <div className="grid grid-cols-4 gap-3">
        <div className="text-center">
          <p className="text-[10px] text-muted-foreground">Val Acc</p>
          <p className="text-sm font-mono text-[var(--color-neon-cyan)]">
            {tm?.val_accuracy != null ? `${(tm.val_accuracy * 100).toFixed(1)}%` : "—"}
          </p>
          <DeltaBadge value={delta(tm?.val_accuracy, ptm?.val_accuracy)} />
        </div>
        <div className="text-center">
          <p className="text-[10px] text-muted-foreground">Val F1</p>
          <p className="text-sm font-mono text-[var(--color-neon-green)]">
            {tm?.val_f1 != null ? `${(tm.val_f1 * 100).toFixed(1)}%` : "—"}
          </p>
          <DeltaBadge value={delta(tm?.val_f1, ptm?.val_f1)} />
        </div>
        <div className="text-center">
          <p className="text-[10px] text-muted-foreground">Test Acc</p>
          <p className="text-sm font-mono text-[var(--color-neon-cyan)]">
            {te?.accuracy != null ? `${(te.accuracy * 100).toFixed(1)}%` : "—"}
          </p>
          <DeltaBadge value={delta(te?.accuracy, pte?.accuracy)} />
        </div>
        <div className="text-center">
          <p className="text-[10px] text-muted-foreground">Test F1</p>
          <p className="text-sm font-mono text-[var(--color-neon-green)]">
            {te?.f1_macro != null ? `${(te.f1_macro * 100).toFixed(1)}%` : "—"}
          </p>
          <DeltaBadge value={delta(te?.f1_macro, pte?.f1_macro)} />
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// Metrics Dashboard (inline in EvalPanel)
// ============================================================================

function MetricsDashboard({ metrics }: { metrics: EvalMetricsData }) {
  const cm = metrics.confusion_matrix;
  const maxVal = Math.max(...cm.matrix.flat(), 1);

  return (
    <div className="space-y-6">
      {/* Summary Cards */}
      <div className="grid grid-cols-4 gap-3">
        {[
          { label: "Accuracy", value: metrics.accuracy },
          { label: "Precision", value: metrics.precision_macro },
          { label: "Recall", value: metrics.recall_macro },
          { label: "F1", value: metrics.f1_macro },
        ].map((m) => (
          <div key={m.label} className="p-3 border border-border rounded-lg text-center">
            <p className="text-xs text-muted-foreground font-mono">{m.label}</p>
            <p className="text-xl font-mono text-[var(--color-neon-cyan)] mt-1">
              {(m.value * 100).toFixed(1)}%
            </p>
          </div>
        ))}
      </div>

      {/* Per-class metrics table */}
      <div>
        <h5 className="text-xs font-semibold text-muted-foreground mb-2">Per-Class 指标</h5>
        <div className="overflow-x-auto">
          <table className="w-full text-xs font-mono">
            <thead>
              <tr className="border-b border-border">
                <th className="text-left py-1.5 px-2 text-muted-foreground">类别</th>
                <th className="text-right py-1.5 px-2 text-muted-foreground">Precision</th>
                <th className="text-right py-1.5 px-2 text-muted-foreground">Recall</th>
                <th className="text-right py-1.5 px-2 text-muted-foreground">F1</th>
                <th className="text-right py-1.5 px-2 text-muted-foreground">Support</th>
              </tr>
            </thead>
            <tbody>
              {metrics.per_class.map((cls) => (
                <tr key={cls.label} className="border-b border-border/50 hover:bg-secondary/50">
                  <td className="py-1.5 px-2">{cls.label}</td>
                  <td className="py-1.5 px-2 text-right">{(cls.precision * 100).toFixed(1)}%</td>
                  <td className="py-1.5 px-2 text-right">{(cls.recall * 100).toFixed(1)}%</td>
                  <td className="py-1.5 px-2 text-right text-[var(--color-neon-cyan)]">
                    {(cls.f1 * 100).toFixed(1)}%
                  </td>
                  <td className="py-1.5 px-2 text-right text-muted-foreground">{cls.support}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* Confusion Matrix Heatmap */}
      {cm.labels.length > 0 && (
        <div>
          <h5 className="text-xs font-semibold text-muted-foreground mb-2">混淆矩阵</h5>
          <div className="overflow-x-auto">
            <div className="inline-block">
              {/* Header row */}
              <div className="flex">
                <div className="w-16 h-6" /> {/* spacer */}
                {cm.labels.map((l) => (
                  <div
                    key={l}
                    className="w-12 h-6 flex items-center justify-center text-[10px] font-mono text-muted-foreground truncate"
                    title={l}
                  >
                    {l.slice(0, 5)}
                  </div>
                ))}
              </div>
              {/* Matrix rows */}
              {cm.matrix.map((row, ri) => (
                <div key={cm.labels[ri]} className="flex">
                  <div className="w-16 h-10 flex items-center justify-end pr-2 text-[10px] font-mono text-muted-foreground truncate">
                    {cm.labels[ri]}
                  </div>
                  {row.map((val, ci) => {
                    const intensity = val / maxVal;
                    const isDiag = ri === ci;
                    return (
                      <div
                        key={ci}
                        className="w-12 h-10 flex items-center justify-center text-[10px] font-mono border border-border/30"
                        style={{
                          backgroundColor: isDiag
                            ? `rgba(0, 240, 255, ${intensity * 0.4})`
                            : val > 0
                              ? `rgba(255, 45, 117, ${intensity * 0.3})`
                              : "transparent",
                        }}
                        title={`${cm.labels[ri]} → ${cm.labels[ci]}: ${val}`}
                      >
                        {val}
                      </div>
                    );
                  })}
                </div>
              ))}
              <div className="mt-1 text-[10px] text-muted-foreground">
                行 = 真实标签，列 = 预测标签
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

// ============================================================================
// Step 6: Decision (Refine or Expand) -- updated loop targets
// ============================================================================

interface DecisionPanelProps {
  projectId: string;
  status: ALStatusData;
  onGoToStep: (step: number) => void;
}

export function DecisionPanel({ projectId, status, onGoToStep }: DecisionPanelProps) {
  const queryClient = useQueryClient();
  const [selectedModelId, setSelectedModelId] = useState("");
  const [selectedTrainDatasetId, setSelectedTrainDatasetId] = useState("");
  const [expandSamples, setExpandSamples] = useState(200);
  const [refineTaskId, setRefineTaskId] = useState<string | null>(null);

  // Experiment summary for metrics-driven decision
  const { data: summary } = useQuery({
    queryKey: ["experiments-summary", projectId],
    queryFn: () => trainingApi.getExperimentsSummary(projectId, 10),
  });

  // 决策阶段只需 best checkpoints
  const { data: models } = useQuery({
    queryKey: ["models", projectId, "best"],
    queryFn: () => trainingApi.listModels(projectId, { checkpointType: "best" }),
  });

  const { data: datasets } = useQuery({
    queryKey: ["datasets", projectId],
    queryFn: () => trainingApi.listDatasets(projectId),
  });

  // Refine mutation now launches a Celery task (inference + queue generation)
  const refineMutation = useMutation({
    mutationFn: () =>
      alApi.createRefineQueues(projectId, {
        model_id: selectedModelId,
        train_dataset_id: selectedTrainDatasetId,
      }),
    onSuccess: (data) => {
      setRefineTaskId(data.task_id);
    },
  });

  const handleRefineTaskComplete = useCallback(() => {
    setRefineTaskId(null);
    queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
    onGoToStep(3); // Refine: go to annotate step (queues shown there)
  }, [queryClient, projectId, onGoToStep]);

  const expandMutation = useMutation({
    mutationFn: () =>
      alApi.createExpansionQueues(projectId, {
        n_total_samples: expandSamples,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
      onGoToStep(3); // Expand: go to annotate step (queues shown there)
    },
  });

  const classDist = status.class_distribution;
  const trainDs = datasets?.filter((d: DatasetData) => d.dataset_type === "train") ?? [];
  const nextIteration = (status.current_iteration || 0) + 1;

  // Auto-select latest model and first train dataset
  useEffect(() => {
    if (models && models.length > 0 && !selectedModelId) {
      setSelectedModelId(models[0].id);
    }
  }, [models, selectedModelId]);

  useEffect(() => {
    if (trainDs.length > 0 && !selectedTrainDatasetId) {
      setSelectedTrainDatasetId(trainDs[0].id);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datasets, selectedTrainDatasetId]);

  // Extract latest/previous from summary
  const latest = summary?.latest ?? null;
  const previous = summary?.previous ?? null;

  // Determine suggestion based on test F1 (prefer test eval, fall back to val)
  const latestF1 = latest?.test_eval?.f1_macro ?? latest?.train_metrics?.val_f1 ?? null;
  const previousF1 = previous?.test_eval?.f1_macro ?? previous?.train_metrics?.val_f1 ?? null;
  const deltaF1 = latestF1 != null && previousF1 != null ? latestF1 - previousF1 : null;

  let suggestion: { text: string; color: string } | null = null;
  if (latestF1 != null) {
    if (latestF1 < 0.7) {
      suggestion = {
        text: "模型效果较差 (F1 < 70%)，建议精炼训练集：检查并修正标注质量",
        color: "text-destructive",
      };
    } else if (latestF1 >= 0.9) {
      suggestion = {
        text: "模型效果良好 (F1 >= 90%)，可考虑扩展训练集进一步提升泛化能力，或结束 AL 循环",
        color: "text-[var(--color-neon-green)]",
      };
    } else {
      suggestion = {
        text: "模型效果一般，建议先精炼低置信样本，再适当扩展训练集",
        color: "text-[var(--color-neon-yellow)]",
      };
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h3 className="text-lg font-semibold text-foreground">分析与决策</h3>
        <p className="text-sm text-muted-foreground mt-1">
          根据模型表现决定：精炼当前训练集还是扩展训练集
        </p>
      </div>

      {/* Metrics summary section */}
      {latest && (
        <div className="p-4 border border-[var(--color-neon-cyan)]/20 rounded-lg bg-card space-y-4">
          <h4 className="text-sm font-semibold text-[var(--color-neon-cyan)]">
            模型表现摘要
          </h4>

          {/* Latest experiment metrics */}
          <div className="grid grid-cols-2 gap-4">
            {/* Training metrics */}
            <div className="space-y-2">
              <p className="text-[10px] text-muted-foreground font-semibold uppercase tracking-wider">
                训练集 (验证)
              </p>
              <div className="grid grid-cols-2 gap-2">
                {[
                  { label: "Accuracy", cur: latest.train_metrics?.val_accuracy, prev: previous?.train_metrics?.val_accuracy },
                  { label: "F1", cur: latest.train_metrics?.val_f1, prev: previous?.train_metrics?.val_f1 },
                ].map((m) => (
                  <div key={m.label} className="p-2 border border-border rounded text-center">
                    <p className="text-[10px] text-muted-foreground">{m.label}</p>
                    <p className="text-lg font-mono text-[var(--color-neon-cyan)]">
                      {m.cur != null ? `${(m.cur * 100).toFixed(1)}%` : "—"}
                    </p>
                    {m.cur != null && m.prev != null && (
                      <p className={`text-[10px] font-mono ${(m.cur - m.prev) >= 0 ? "text-[var(--color-neon-green)]" : "text-destructive"}`}>
                        {(m.cur - m.prev) >= 0 ? "+" : ""}{((m.cur - m.prev) * 100).toFixed(1)}%
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>

            {/* Test metrics */}
            <div className="space-y-2">
              <p className="text-[10px] text-muted-foreground font-semibold uppercase tracking-wider">
                测试集
              </p>
              {latest.test_eval ? (
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { label: "Accuracy", cur: latest.test_eval.accuracy, prev: previous?.test_eval?.accuracy },
                    { label: "F1", cur: latest.test_eval.f1_macro, prev: previous?.test_eval?.f1_macro },
                    { label: "Precision", cur: latest.test_eval.precision_macro, prev: previous?.test_eval?.precision_macro },
                    { label: "Recall", cur: latest.test_eval.recall_macro, prev: previous?.test_eval?.recall_macro },
                  ].map((m) => (
                    <div key={m.label} className="p-2 border border-border rounded text-center">
                      <p className="text-[10px] text-muted-foreground">{m.label}</p>
                      <p className="text-lg font-mono text-[var(--color-neon-cyan)]">
                        {m.cur != null ? `${(m.cur * 100).toFixed(1)}%` : "—"}
                      </p>
                      {m.cur != null && m.prev != null && (
                        <p className={`text-[10px] font-mono ${(m.cur - m.prev) >= 0 ? "text-[var(--color-neon-green)]" : "text-destructive"}`}>
                          {(m.cur - m.prev) >= 0 ? "+" : ""}{((m.cur - m.prev) * 100).toFixed(1)}%
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              ) : (
                <div className="p-3 border border-border rounded text-center">
                  <p className="text-xs text-muted-foreground">
                    暂无测试集评估数据，请先在推理评估步骤对测试集进行推理
                  </p>
                </div>
              )}
            </div>
          </div>

          {/* Iteration delta summary */}
          {previous && (
            <div className="p-2 bg-secondary/50 rounded text-xs text-muted-foreground">
              对比上轮实验 ({previous.name})：
              {deltaF1 != null && (
                <span className={`font-mono ml-1 ${deltaF1 >= 0 ? "text-[var(--color-neon-green)]" : "text-destructive"}`}>
                  F1 {deltaF1 >= 0 ? "+" : ""}{(deltaF1 * 100).toFixed(1)}%
                </span>
              )}
            </div>
          )}

          {/* AI suggestion */}
          {suggestion && (
            <div className={`p-3 border border-border rounded ${suggestion.color} text-sm font-medium`}>
              {suggestion.text}
            </div>
          )}
        </div>
      )}

      {/* Class distribution */}
      <ClassDistributionChart distribution={classDist} />

      {/* Decision cards */}
      <div className="grid grid-cols-2 gap-4">
        {/* Refine Card */}
        <div className="p-4 border border-[var(--color-neon-yellow)]/30 rounded-lg bg-card space-y-3">
          <h4 className="font-semibold text-[var(--color-neon-yellow)]">
            精炼（重标训练集）
          </h4>
          <p className="text-xs text-muted-foreground">
            训练集效果不满意？生成重标队列，修正标注错误和低置信样本，然后重新训练。
          </p>
          <div className="p-2 bg-secondary/50 rounded text-xs text-muted-foreground">
            精炼路径：Step 6 → Step 3（重标队列标注）→ Step 4（重新训练）
            <br />
            将进入第 {nextIteration} 轮迭代
          </div>
          <div className="space-y-2">
            <Select value={selectedModelId} onValueChange={setSelectedModelId}>
              <SelectTrigger>
                <SelectValue placeholder="选择 Best 模型" />
              </SelectTrigger>
              <SelectContent>
                {models?.map((m: ModelCheckpointData) => (
                  <SelectItem key={m.id} value={m.id}>
                    <span className="font-mono text-xs">
                      {m.experiment_name || "?"} — {m.checkpoint_type}
                      {m.metrics && (m.metrics as Record<string, number>).val_f1 != null && (
                        ` (F1: ${((m.metrics as Record<string, number>).val_f1 * 100).toFixed(1)}%)`
                      )}
                    </span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Select value={selectedTrainDatasetId} onValueChange={setSelectedTrainDatasetId}>
              <SelectTrigger>
                <SelectValue placeholder="选择训练集" />
              </SelectTrigger>
              <SelectContent>
                {trainDs.map((d: DatasetData) => (
                  <SelectItem key={d.id} value={d.id}>
                    {d.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          {refineTaskId ? (
            <TaskProgressBar
              projectId={projectId}
              taskId={refineTaskId}
              onComplete={handleRefineTaskComplete}
              label="精炼队列生成（含训练集推理）"
            />
          ) : (
            <Button
              onClick={() => refineMutation.mutate()}
              disabled={!selectedModelId || !selectedTrainDatasetId || refineMutation.isPending}
              className="w-full"
            >
              {refineMutation.isPending ? "提交中..." : "生成精炼队列 → 标注"}
            </Button>
          )}
        </div>

        {/* Expand Card */}
        <div className="p-4 border border-[var(--color-neon-magenta)]/30 rounded-lg bg-card space-y-3">
          <h4 className="font-semibold text-[var(--color-neon-magenta)]">
            扩展（加数据）
          </h4>
          <p className="text-xs text-muted-foreground">
            训练集效果达标？从未标注池中智能采样新数据，标注后并入训练集，再训练。
          </p>
          <div className="p-2 bg-secondary/50 rounded text-xs text-muted-foreground">
            扩展路径：Step 6 → Step 3（新采样标注）→ Step 4（训练）
            <br />
            将进入第 {nextIteration} 轮迭代
          </div>
          {classDist.is_severely_imbalanced && (
            <div className="p-2 bg-[var(--color-neon-yellow)]/5 border border-[var(--color-neon-yellow)]/20 rounded text-xs text-[var(--color-neon-yellow)]">
              检测到严重类别不平衡 (比率: {classDist.imbalance_ratio})，将优先平衡采样
            </div>
          )}
          <div className="space-y-2">
            <label className="text-xs text-muted-foreground">采样数量</label>
            <Input
              type="number"
              value={expandSamples}
              onChange={(e) => setExpandSamples(parseInt(e.target.value) || 100)}
              className="font-mono"
              min={50}
            />
          </div>
          <Button
            onClick={() => expandMutation.mutate()}
            disabled={expandMutation.isPending}
            variant="outline"
            className="w-full"
          >
            {expandMutation.isPending ? "采样中..." : "生成扩展队列 → 标注"}
          </Button>
        </div>
      </div>
    </div>
  );
}

// ============================================================================
// Shared: Class Distribution Chart
// ============================================================================

function ClassDistributionChart({
  distribution,
  title = "类别分布",
  subtitle,
}: {
  distribution: ALStatusData["class_distribution"];
  title?: string;
  subtitle?: string;
}) {
  const labels = Object.entries(distribution.labels);
  const maxCount = Math.max(...labels.map(([, v]) => v.count), 1);

  return (
    <div className="p-4 border border-border rounded-lg bg-card space-y-3">
      <div className="flex items-center justify-between">
        <div>
          <h4 className="text-sm font-semibold text-muted-foreground">{title}</h4>
          {subtitle && <p className="text-[10px] text-muted-foreground/70 mt-0.5">{subtitle}</p>}
        </div>
        {distribution.is_severely_imbalanced && (
          <span className="text-xs text-[var(--color-neon-yellow)]">
            不平衡 ({distribution.imbalance_ratio})
          </span>
        )}
      </div>
      <div className="space-y-2">
        {labels.map(([name, info]) => (
          <div key={name} className="flex items-center gap-3">
            <span className="text-xs font-mono w-20 truncate text-right">{name}</span>
            <div className="flex-1 h-4 bg-muted rounded overflow-hidden">
              <div
                className="h-full bg-[var(--color-neon-cyan)]/60 rounded"
                style={{ width: `${(info.count / maxCount) * 100}%` }}
              />
            </div>
            <span className="text-xs font-mono w-16 text-muted-foreground">
              {info.count} ({(info.ratio * 100).toFixed(1)}%)
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
