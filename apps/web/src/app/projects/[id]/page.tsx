"use client";

import { use, useState, useRef, useEffect, useMemo } from "react";
import { useRouter } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { NavBar } from "@/components/nav-bar";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label as UILabel } from "@/components/ui/label";
import { Separator } from "@/components/ui/separator";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter,
  DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import { Progress } from "@/components/ui/progress";
import {
  projectsApi, imagesApi, trainingApi, annotationsApi, dedupApi, tasksApi, lineageApi, opsApi,
  type Label, type DatasetData, type ExperimentData, type ModelCheckpointData,
  type DedupGroup, type DedupGroupDetail, type SourceDeleteImpact, type TaskStatus,
  type RegisteredModelData, type LineageDAG, type SnapshotDiffData, type DatasetSnapshotData,
  type ConfigTemplateData, type DatasetHealthData,
} from "@/lib/api";
import Link from "next/link";
import { LineageDagView } from "@/components/lineage/lineage-dag";
import { SnapshotDiffPanel } from "@/components/lineage/snapshot-diff";
import { ExperimentComparePanel } from "@/components/lineage/experiment-compare";

const taskTypeLabels: Record<string, string> = {
  binary: "二分类",
  multiclass: "多分类",
  multilabel: "多标签",
};

const PRESET_COLORS = [
  "#00f0ff", "#ff2d75", "#39ff14", "#ffb800", "#a855f7",
  "#ef4444", "#3b82f6", "#14b8a6", "#f97316", "#ec4899",
  "#6366f1", "#84cc16", "#06b6d4", "#f43f5e", "#8b5cf6",
];

/* ============================================================
 * 1. AddLabelDialog - 添加标签弹窗
 * ============================================================ */
function AddLabelDialog({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [color, setColor] = useState(PRESET_COLORS[0]);
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: () => projectsApi.createLabel(projectId, { name, color }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["project", projectId, "labels"] });
      queryClient.invalidateQueries({ queryKey: ["project", projectId] });
      setOpen(false);
      setName("");
      setColor(PRESET_COLORS[Math.floor(Math.random() * PRESET_COLORS.length)]);
    },
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline" className="font-mono border-[var(--color-neon-cyan)]/30 text-[var(--color-neon-cyan)]">
          + 添加标签
        </Button>
      </DialogTrigger>
      <DialogContent className="glass max-w-sm">
        <DialogHeader>
          <DialogTitle className="text-[var(--color-neon-cyan)] font-mono">添加标签</DialogTitle>
          <DialogDescription>为项目添加新的分类标签</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-2">
            <UILabel className="text-xs">标签名称</UILabel>
            <Input
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="例如: 正常、异常、猫、狗..."
              className="font-mono text-sm"
              onKeyDown={(e) => { if (e.key === "Enter" && name.trim()) mutation.mutate(); }}
            />
          </div>
          <div className="space-y-2">
            <UILabel className="text-xs">标签颜色</UILabel>
            <div className="flex flex-wrap gap-2">
              {PRESET_COLORS.map((c) => (
                <button
                  key={c}
                  onClick={() => setColor(c)}
                  className={`w-7 h-7 rounded-md transition-all ${
                    color === c ? "ring-2 ring-white ring-offset-2 ring-offset-background scale-110" : "hover:scale-105"
                  }`}
                  style={{ backgroundColor: c }}
                />
              ))}
            </div>
            <div className="flex items-center gap-2 mt-2">
              <UILabel className="text-xs text-muted-foreground">自定义:</UILabel>
              <Input
                type="color"
                value={color}
                onChange={(e) => setColor(e.target.value)}
                className="w-10 h-8 p-0 border-0 cursor-pointer"
              />
              <span className="text-xs font-mono text-muted-foreground">{color}</span>
            </div>
          </div>
          <div className="flex items-center gap-3 p-3 rounded bg-secondary">
            <div className="w-5 h-5 rounded" style={{ backgroundColor: color }} />
            <span className="font-mono text-sm">{name || "预览"}</span>
          </div>
          {mutation.isError && (
            <p className="text-destructive text-xs">添加失败: {(mutation.error as Error).message}</p>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" size="sm" onClick={() => setOpen(false)}>取消</Button>
          <Button
            size="sm"
            onClick={() => mutation.mutate()}
            disabled={!name.trim() || mutation.isPending}
            className="bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)]/80 font-mono"
          >
            {mutation.isPending ? "添加中..." : "添加"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ============================================================
 * 2. LabelList - 标签列表（拖拽排序 + 启禁用 + 删除）
 * ============================================================ */
import {
  DndContext,
  closestCenter,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import {
  arrayMove,
  SortableContext,
  sortableKeyboardCoordinates,
  useSortable,
  verticalListSortingStrategy,
} from "@dnd-kit/sortable";
import { CSS } from "@dnd-kit/utilities";

function SortableLabelItem({
  label,
  idx,
  projectId,
  onToggle,
  onDelete,
}: {
  label: Label;
  idx: number;
  projectId: string;
  onToggle: () => void;
  onDelete: () => void;
}) {
  const {
    attributes,
    listeners,
    setNodeRef,
    transform,
    transition,
    isDragging,
  } = useSortable({ id: label.id });

  const style = {
    transform: CSS.Transform.toString(transform),
    transition,
    zIndex: isDragging ? 10 : undefined,
  };

  return (
    <div
      ref={setNodeRef}
      style={style}
      className={`flex items-center gap-2 p-2.5 rounded bg-secondary group transition-opacity ${
        !label.is_active ? "opacity-50" : ""
      } ${isDragging ? "shadow-lg ring-1 ring-[var(--color-neon-cyan)]/40" : ""}`}
    >
      {/* 拖拽手柄 */}
      <button
        {...attributes}
        {...listeners}
        className="cursor-grab active:cursor-grabbing text-muted-foreground/40 hover:text-muted-foreground transition-colors touch-none"
        title="拖拽排序"
      >
        <svg width="14" height="14" viewBox="0 0 14 14" fill="currentColor">
          <rect x="3" y="2" width="2" height="2" rx="0.5" />
          <rect x="8" y="2" width="2" height="2" rx="0.5" />
          <rect x="3" y="6" width="2" height="2" rx="0.5" />
          <rect x="8" y="6" width="2" height="2" rx="0.5" />
          <rect x="3" y="10" width="2" height="2" rx="0.5" />
          <rect x="8" y="10" width="2" height="2" rx="0.5" />
        </svg>
      </button>

      {/* 颜色 + 名称 */}
      <div className="w-4 h-4 rounded shrink-0" style={{ backgroundColor: label.color }} />
      <span className="font-mono text-sm flex-1">{label.name}</span>

      {/* 快捷键提示 */}
      <kbd className="text-[10px] font-mono text-muted-foreground bg-background px-1.5 py-0.5 rounded border border-border">
        {idx + 1}
      </kbd>

      {/* 启禁用按钮 */}
      <button
        onClick={onToggle}
        className={`text-xs font-mono px-2 py-0.5 rounded border transition-all ${
          label.is_active
            ? "border-[var(--color-neon-green)]/30 text-[var(--color-neon-green)] hover:bg-[var(--color-neon-green)]/10"
            : "border-muted-foreground/30 text-muted-foreground hover:bg-secondary"
        }`}
      >
        {label.is_active ? "启用" : "禁用"}
      </button>

      {/* 删除 */}
      <button
        onClick={onDelete}
        className="text-xs text-muted-foreground/40 hover:text-destructive transition-colors opacity-0 group-hover:opacity-100"
      >
        删除
      </button>
    </div>
  );
}

function LabelList({ labels, projectId }: { labels: Label[]; projectId: string }) {
  const queryClient = useQueryClient();
  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey: ["project", projectId, "labels"] });
    queryClient.invalidateQueries({ queryKey: ["project", projectId] });
  };

  const toggleMutation = useMutation({
    mutationFn: ({ labelId, is_active }: { labelId: string; is_active: boolean }) =>
      projectsApi.updateLabel(projectId, labelId, { is_active }),
    onSuccess: invalidate,
  });

  const deleteMutation = useMutation({
    mutationFn: (labelId: string) => projectsApi.deleteLabel(projectId, labelId),
    onSuccess: invalidate,
  });

  const reorderMutation = useMutation({
    mutationFn: (ids: string[]) => projectsApi.reorderLabels(projectId, ids),
    onSuccess: invalidate,
  });

  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 5 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  const handleDragEnd = (event: DragEndEvent) => {
    const { active, over } = event;
    if (!over || active.id === over.id) return;

    const oldIndex = labels.findIndex((l) => l.id === active.id);
    const newIndex = labels.findIndex((l) => l.id === over.id);
    const newOrder = arrayMove(labels.map((l) => l.id), oldIndex, newIndex);
    reorderMutation.mutate(newOrder);
  };

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
      <SortableContext items={labels.map((l) => l.id)} strategy={verticalListSortingStrategy}>
        <div className="space-y-1.5">
          {labels.map((label, idx) => (
            <SortableLabelItem
              key={label.id}
              label={label}
              idx={idx}
              projectId={projectId}
              onToggle={() => toggleMutation.mutate({ labelId: label.id, is_active: !label.is_active })}
              onDelete={() => {
                if (confirm(`确定删除标签「${label.name}」？已有的标注数据不会被删除。`))
                  deleteMutation.mutate(label.id);
              }}
            />
          ))}
        </div>
      </SortableContext>
    </DndContext>
  );
}

/* ============================================================
 * 3. CreateDatasetDialog - 创建数据集弹窗
 * ============================================================ */
function CreateDatasetDialog({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [type, setType] = useState("train");
  const [sampleCount, setSampleCount] = useState(500);
  const [createdId, setCreatedId] = useState<string | null>(null);
  const queryClient = useQueryClient();
  const router = useRouter();

  const mutation = useMutation({
    mutationFn: () => trainingApi.createDataset(projectId, {
      name: name || `${type}_${new Date().toLocaleDateString("zh-CN")}`,
      dataset_type: type,
      sample_count: sampleCount,
      sample_strategy: "random",
    }),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["datasets", projectId] });
      setCreatedId(data.id);
    },
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline" className="font-mono border-[var(--color-neon-cyan)]/30 text-[var(--color-neon-cyan)]">
          + 创建数据集
        </Button>
      </DialogTrigger>
      <DialogContent className="glass max-w-sm">
        <DialogHeader>
          <DialogTitle className="text-[var(--color-neon-cyan)] font-mono">创建数据集</DialogTitle>
          <DialogDescription>从未标注池中抽样创建数据集</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-2">
            <UILabel className="text-xs">数据集名称</UILabel>
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="留空自动生成" className="font-mono text-sm" />
          </div>
          <div className="space-y-2">
            <UILabel className="text-xs">类型</UILabel>
            <div className="flex gap-2">
              {[
                { value: "train", label: "训练集" },
                { value: "test", label: "测试集" },
              ].map((opt) => (
                <button
                  key={opt.value}
                  onClick={() => setType(opt.value)}
                  className={`px-3 py-1.5 rounded text-xs font-mono border transition-all ${
                    type === opt.value
                      ? "border-[var(--color-neon-cyan)] text-[var(--color-neon-cyan)] bg-[var(--color-neon-cyan)]/10"
                      : "border-border text-muted-foreground hover:border-muted-foreground"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
          <div className="space-y-2">
            <UILabel className="text-xs">抽样数量</UILabel>
            <Input
              type="number" min={10} max={10000} value={sampleCount}
              onChange={(e) => { const v = parseInt(e.target.value); setSampleCount(Number.isNaN(v) ? 10 : Math.max(10, v)); }}
              className="font-mono text-sm w-32"
            />
          </div>
          {mutation.isError && (
            <p className="text-destructive text-xs">创建失败: {(mutation.error as Error).message}</p>
          )}
          {createdId && (
            <div className="rounded bg-[var(--color-neon-green)]/10 border border-[var(--color-neon-green)]/30 p-3 space-y-2">
              <p className="text-[var(--color-neon-green)] text-xs font-mono">数据集创建成功!</p>
              <Button
                size="sm"
                onClick={() => router.push(`/workbench/${projectId}?dataset=${createdId}`)}
                className="w-full bg-[var(--color-neon-magenta)] text-black hover:bg-[var(--color-neon-magenta)]/80 font-mono text-xs"
              >
                前往标注工作台标注此数据集 →
              </Button>
            </div>
          )}
        </div>
        <DialogFooter>
          {createdId ? (
            <Button variant="outline" size="sm" onClick={() => { setOpen(false); setCreatedId(null); setName(""); }}>
              关闭
            </Button>
          ) : (
            <>
              <Button variant="outline" size="sm" onClick={() => setOpen(false)}>取消</Button>
              <Button
                size="sm" onClick={() => mutation.mutate()} disabled={mutation.isPending}
                className="bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)]/80 font-mono"
              >
                {mutation.isPending ? "创建中..." : "创建"}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ============================================================
 * 4. 主页面 - AL-Centric 布局
 * ============================================================ */
import { ALStepper } from "@/components/al/al-stepper";
import {
  ImportPanel,
  BuildTestSetPanel,
  BuildTrainSetPanel,
  TrainPanel,
  EvalPanel,
  DecisionPanel,
} from "@/components/al/step-panels";
import { alApi, type ALStatusData } from "@/lib/api";

export default function ProjectDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const [activeStep, setActiveStep] = useState<number | null>(null);
  const [sideTab, setSideTab] = useState<string>("overview");
  const [showDag, setShowDag] = useState(false);

  // Lifted task IDs — persist across tab/step switches
  const [importTaskId, setImportTaskId] = useState<string | null>(null);
  const [dedupTaskId, setDedupTaskId] = useState<string | null>(null);
  const [dedupTaskLabel, setDedupTaskLabel] = useState<string>("");
  const [dedupMode, setDedupMode] = useState<"hash" | "embedding">("hash");

  // 核心数据
  const { data: project, isLoading } = useQuery({
    queryKey: ["project", id],
    queryFn: () => projectsApi.get(id),
  });
  const { data: labels } = useQuery({
    queryKey: ["project", id, "labels"],
    queryFn: () => projectsApi.listLabels(id),
    enabled: !!project,
  });
  const { data: stats } = useQuery({
    queryKey: ["image-stats", id],
    queryFn: () => imagesApi.getStats(id),
    enabled: !!project,
  });
  const { data: datasets } = useQuery({
    queryKey: ["datasets", id],
    queryFn: () => trainingApi.listDatasets(id),
    enabled: !!project,
  });
  const { data: experiments } = useQuery({
    queryKey: ["experiments", id],
    queryFn: () => trainingApi.listExperiments(id),
    enabled: !!project,
  });
  const { data: models } = useQuery({
    queryKey: ["models", id],
    queryFn: () => trainingApi.listModels(id),
    enabled: !!project,
  });
  const { data: sources } = useQuery({
    queryKey: ["sources", id],
    queryFn: () => imagesApi.listSources(id),
    enabled: !!project,
  });

  // Lineage DAG (P3)
  const { data: lineageDag } = useQuery({
    queryKey: ["lineage", id],
    queryFn: () => lineageApi.getLineage(id),
    enabled: !!project && showDag,
  });

  // AL status (core driver)
  const { data: alStatus } = useQuery({
    queryKey: ["al-status", id],
    queryFn: () => alApi.getStatus(id),
    enabled: !!project,
    refetchInterval: 10000,
  });

  // Current step: user override takes priority, backend auto-inferred as fallback
  const inferredStep = alStatus?.current_step ?? 1;
  const currentStep = activeStep ?? inferredStep;

  // Auto-clear user override when backend advances (so user sees the new step on next poll)
  // This only triggers when activeStep was set programmatically (via "下一步"), not manually
  const prevInferredRef = useRef(inferredStep);
  useEffect(() => {
    if (prevInferredRef.current !== inferredStep && activeStep !== null && activeStep <= prevInferredRef.current) {
      // Backend advanced — clear the override so user sees the new step
      setActiveStep(null);
    }
    prevInferredRef.current = inferredStep;
  }, [inferredStep, activeStep]);

  if (isLoading) {
    return (<><NavBar /><main className="container mx-auto px-6 py-8"><div className="text-center py-20 text-muted-foreground font-mono">加载中...</div></main></>);
  }
  if (!project) {
    return (<><NavBar /><main className="container mx-auto px-6 py-8"><div className="text-center py-20 text-muted-foreground font-mono">项目不存在</div></main></>);
  }

  // Build a default AL status for rendering before API responds
  const status: ALStatusData = alStatus ?? {
    current_step: 1,
    current_iteration: 0,
    session_id: null,
    steps: {
      import_data: { completed: false, count: 0 },
      build_test: { completed: false, test_count: 0, total_images: 0, labeled_count: 0 },
      build_train: { completed: false, train_count: 0, total_images: 0, labeled_count: 0 },
      train: { completed: false, count: 0 },
      evaluate: { completed: false, count: 0 },
      decide: { completed: false },
    },
    active_queues: [],
    class_distribution: { labels: {}, total_labeled: 0, imbalance_ratio: 0, is_severely_imbalanced: false },
  };

  const handleStepClick = (step: number) => setActiveStep(step);
  const handleNext = () => setActiveStep((currentStep % 6) + 1);
  const handleGoToStep = (step: number) => setActiveStep(step);

  return (
    <>
      <NavBar />
      <main className="container mx-auto px-6 py-6 space-y-6 max-w-6xl">
        {/* Project header (compact) */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <h1 className="text-lg font-mono font-bold text-[var(--color-neon-cyan)]">{project.name}</h1>
            <Badge variant="outline" className="border-[var(--color-neon-cyan)]/30 text-[var(--color-neon-cyan)] text-xs">
              {taskTypeLabels[project.task_type]}
            </Badge>
            {stats && (
              <span className="text-xs font-mono text-muted-foreground">
                {stats.total} 张 | {stats.labeled} 已标注
              </span>
            )}
          </div>
          {status.current_iteration > 0 && (
            <Badge variant="outline" className="border-[var(--color-neon-yellow)]/30 text-[var(--color-neon-yellow)] font-mono">
              迭代 #{status.current_iteration}
            </Badge>
          )}
        </div>

        {/* AL Stepper — permanently visible */}
        <div className="px-6 pt-5 pb-3 border border-border rounded-lg bg-card/50 relative overflow-visible">
          <ALStepper
            status={status}
            currentStep={currentStep}
            onStepClick={handleStepClick}
          />
        </div>

        {/* P3: Collapsible Lineage DAG */}
        <div className="border border-border rounded-lg bg-card/50 overflow-hidden">
          <button
            onClick={() => setShowDag(!showDag)}
            className="w-full flex items-center justify-between px-4 py-2.5 hover:bg-secondary/50 transition-colors"
          >
            <div className="flex items-center gap-2">
              <span className="text-xs font-mono font-bold text-[var(--color-neon-yellow)]">
                数据谱系 DAG
              </span>
              {lineageDag && (
                <span className="text-[9px] font-mono text-muted-foreground">
                  {lineageDag.nodes.length} 节点 · {lineageDag.edges.length} 连接
                </span>
              )}
            </div>
            <span className="text-muted-foreground text-xs font-mono">
              {showDag ? "▲ 收起" : "▼ 展开"}
            </span>
          </button>
          {showDag && (
            <div className="h-[500px] border-t border-border">
              {lineageDag ? (
                <LineageDagView dag={lineageDag} />
              ) : (
                <div className="flex items-center justify-center h-full text-muted-foreground font-mono text-sm animate-pulse">
                  加载谱系数据...
                </div>
              )}
            </div>
          )}
        </div>

        {/* Main content area: StepPanel + SideTabs */}
        <div className="grid grid-cols-[1fr_280px] gap-6">
          {/* Step Panel (main content) */}
          <div className="min-h-[400px]">
            {currentStep === 1 && (
              <ImportPanel
                projectId={id}
                status={status}
                onNext={handleNext}
                activeTaskId={importTaskId}
                setActiveTaskId={setImportTaskId}
              />
            )}
            {currentStep === 2 && (
              <BuildTestSetPanel projectId={id} status={status} onNext={handleNext} />
            )}
            {currentStep === 3 && (
              <BuildTrainSetPanel projectId={id} status={status} onNext={handleNext} />
            )}
            {currentStep === 4 && (
              <TrainPanel projectId={id} status={status} onNext={handleNext} />
            )}
            {currentStep === 5 && (
              <EvalPanel projectId={id} status={status} onNext={handleNext} />
            )}
            {currentStep === 6 && (
              <DecisionPanel projectId={id} status={status} onGoToStep={handleGoToStep} />
            )}
          </div>

          {/* Side Tabs (secondary tools) */}
          <div className="space-y-3">
            <div className="flex flex-wrap gap-1">
              {[
                { key: "overview", label: "概览" },
                { key: "labels", label: "标签" },
                { key: "dedup", label: "去重" },
                { key: "health", label: "健康" },
                { key: "models", label: "模型" },
                { key: "templates", label: "模板" },
                { key: "eval", label: "评估" },
                { key: "compare", label: "对比" },
                { key: "lineage", label: "谱系" },
              ].map((tab) => (
                <button
                  key={tab.key}
                  onClick={() => setSideTab(tab.key)}
                  className={`px-2.5 py-1 text-xs font-mono rounded transition-colors ${
                    sideTab === tab.key
                      ? "bg-[var(--color-neon-cyan)]/10 text-[var(--color-neon-cyan)] border border-[var(--color-neon-cyan)]/30"
                      : "text-muted-foreground hover:text-foreground border border-transparent"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="border border-border rounded-lg bg-card p-3 min-h-[300px]">
              {sideTab === "overview" && (
                <SideOverview stats={stats} labels={labels} sources={sources} projectId={id} />
              )}
              {sideTab === "labels" && (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h4 className="text-xs font-semibold text-muted-foreground">标签管理</h4>
                    <AddLabelDialog projectId={id} />
                  </div>
                  {labels && labels.length > 0 ? (
                    <LabelList labels={labels} projectId={id} />
                  ) : (
                    <p className="text-xs text-muted-foreground text-center py-4">暂无标签</p>
                  )}
                </div>
              )}
              {sideTab === "dedup" && (
                <DedupPanel
                  projectId={id}
                  activeTaskId={dedupTaskId}
                  setActiveTaskId={setDedupTaskId}
                  activeTaskLabel={dedupTaskLabel}
                  setActiveTaskLabel={setDedupTaskLabel}
                  dedupMode={dedupMode}
                  setDedupMode={setDedupMode}
                />
              )}
              {sideTab === "health" && (
                <DatasetHealthPanel projectId={id} datasets={datasets} />
              )}
              {sideTab === "models" && (
                <UnifiedModelPanel projectId={id} models={models} />
              )}
              {sideTab === "eval" && (
                <SideEvalPanel projectId={id} experiments={experiments} models={models} />
              )}
              {sideTab === "templates" && (
                <ConfigTemplatesPanel projectId={id} />
              )}
              {sideTab === "compare" && (
                <ExperimentComparePanel projectId={id} />
              )}
              {sideTab === "lineage" && (
                <LineagePanel projectId={id} />
              )}
            </div>
          </div>
        </div>
      </main>
    </>
  );
}

/* ============================================================
 * Side Overview (compact stats panel)
 * ============================================================ */
function SideOverview({
  stats,
  labels,
  sources,
  projectId,
}: {
  stats: { total: number; unlabeled: number; labeled: number; ignored: number; in_pool: number; in_datasets: number } | undefined;
  labels: Label[] | undefined;
  sources: { id: string; name: string; total_images: number; status: string }[] | undefined;
  projectId: string;
}) {
  return (
    <div className="space-y-4">
      <h4 className="text-xs font-semibold text-muted-foreground">数据概览</h4>
      {stats ? (
        <div className="grid grid-cols-2 gap-2">
          <div className="p-2 rounded bg-secondary text-center">
            <p className="text-lg font-mono text-[var(--color-neon-cyan)]">{stats.total}</p>
            <p className="text-[10px] text-muted-foreground">总图像</p>
          </div>
          <div className="p-2 rounded bg-secondary text-center">
            <p className="text-lg font-mono text-[var(--color-neon-green)]">{stats.labeled}</p>
            <p className="text-[10px] text-muted-foreground">已标注</p>
          </div>
          <div className="p-2 rounded bg-secondary text-center">
            <p className="text-lg font-mono text-[var(--color-neon-yellow)]">{stats.in_pool ?? stats.unlabeled}</p>
            <p className="text-[10px] text-muted-foreground">未标注池</p>
          </div>
          <div className="p-2 rounded bg-secondary text-center">
            <p className="text-lg font-mono">{stats.in_datasets ?? 0}</p>
            <p className="text-[10px] text-muted-foreground">已入数据集</p>
          </div>
        </div>
      ) : (
        <p className="text-xs text-muted-foreground text-center py-4">加载中...</p>
      )}

      {/* Progress bar */}
      {stats && stats.total > 0 && (
        <div>
          <div className="flex items-center justify-between mb-1">
            <span className="text-[10px] text-muted-foreground">标注进度</span>
            <span className="text-[10px] font-mono text-[var(--color-neon-green)]">
              {((stats.labeled / stats.total) * 100).toFixed(1)}%
            </span>
          </div>
          <div className="h-1.5 rounded-full bg-secondary overflow-hidden">
            <div
              className="h-full bg-[var(--color-neon-green)] transition-all"
              style={{ width: `${(stats.labeled / stats.total) * 100}%` }}
            />
          </div>
        </div>
      )}

      {/* Labels count */}
      <div className="flex items-center justify-between text-xs">
        <span className="text-muted-foreground">标签</span>
        <span className="font-mono">{labels?.length ?? 0} 个</span>
      </div>

      {/* Data sources */}
      {sources && sources.length > 0 && (
        <SourceList sources={sources} projectId={projectId} />
      )}

      {/* Quick links */}
      <div className="pt-2 border-t border-border">
        <Link href={`/projects/${projectId}/images`}>
          <Button size="sm" variant="outline" className="w-full text-xs font-mono h-7">
            浏览全部图像 →
          </Button>
        </Link>
      </div>
    </div>
  );
}

/* ============================================================
 * 5a. SourceList - 数据源列表（含批量清理空数据源）
 * ============================================================ */
function SourceList({
  sources,
  projectId,
}: {
  sources: { id: string; name: string; total_images: number; status: string }[];
  projectId: string;
}) {
  const queryClient = useQueryClient();
  const emptySources = sources.filter((s) => s.total_images === 0);

  const cleanupMutation = useMutation({
    mutationFn: () => imagesApi.cleanupEmptySources(projectId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sources", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
    },
  });

  return (
    <div className="space-y-1">
      <div className="flex items-center justify-between">
        <span className="text-[10px] text-muted-foreground">数据源</span>
        {emptySources.length > 0 && (
          <button
            onClick={() => cleanupMutation.mutate()}
            disabled={cleanupMutation.isPending}
            className="text-[9px] text-destructive/70 hover:text-destructive transition-colors font-mono"
          >
            {cleanupMutation.isPending ? "清理中..." : `清理 ${emptySources.length} 个空源`}
          </button>
        )}
      </div>
      {sources.map((s) => (
        <SourceItem key={s.id} source={s} projectId={projectId} />
      ))}
    </div>
  );
}

/* ============================================================
 * 5b. SourceItem - 数据源行（含删除 + 影响预览）
 * ============================================================ */
function SourceItem({
  source,
  projectId,
}: {
  source: { id: string; name: string; total_images: number; status: string };
  projectId: string;
}) {
  const [showConfirm, setShowConfirm] = useState(false);
  const [impact, setImpact] = useState<SourceDeleteImpact | null>(null);
  const [loadingImpact, setLoadingImpact] = useState(false);
  const queryClient = useQueryClient();

  const deleteMutation = useMutation({
    mutationFn: () => imagesApi.deleteSource(projectId, source.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["sources", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
      queryClient.invalidateQueries({ queryKey: ["images", projectId] });
      queryClient.invalidateQueries({ queryKey: ["al-status", projectId] });
      queryClient.invalidateQueries({ queryKey: ["datasets", projectId] });
      queryClient.invalidateQueries({ queryKey: ["dedup-groups", projectId] });
      setShowConfirm(false);
      setImpact(null);
    },
  });

  const handleDeleteClick = async () => {
    setLoadingImpact(true);
    try {
      const data = await imagesApi.previewSourceDeleteImpact(projectId, source.id);
      setImpact(data);
      setShowConfirm(true);
    } catch {
      setShowConfirm(true);
    } finally {
      setLoadingImpact(false);
    }
  };

  return (
    <>
      <div className={`flex items-center justify-between text-[10px] p-1.5 rounded bg-secondary group ${source.total_images === 0 ? "opacity-50" : ""}`}>
        <span className="font-mono truncate max-w-[110px]">{source.name}</span>
        <div className="flex items-center gap-1.5">
          <span className={source.total_images === 0 ? "text-destructive/70" : "text-muted-foreground"}>{source.total_images} 张</span>
          <button
            onClick={handleDeleteClick}
            disabled={loadingImpact}
            className="text-muted-foreground/30 hover:text-destructive transition-colors opacity-0 group-hover:opacity-100"
            title="删除此数据源"
          >
            {loadingImpact ? "..." : "×"}
          </button>
        </div>
      </div>

      {/* Impact preview + confirm dialog */}
      {showConfirm && (
        <Dialog open={showConfirm} onOpenChange={setShowConfirm}>
          <DialogContent className="glass max-w-sm">
            <DialogHeader>
              <DialogTitle className="text-destructive font-mono">
                删除数据源
              </DialogTitle>
              <DialogDescription>
                确定要删除「{source.name}」及其所有关联图像吗？此操作不可撤销。
              </DialogDescription>
            </DialogHeader>

            {impact && (
              <div className="space-y-3 py-2">
                {/* Impact summary */}
                <div className="grid grid-cols-3 gap-2 text-center">
                  <div className="p-2 rounded bg-secondary">
                    <p className="text-lg font-mono text-destructive">{impact.image_count}</p>
                    <p className="text-[10px] text-muted-foreground">图像</p>
                  </div>
                  <div className="p-2 rounded bg-secondary">
                    <p className="text-lg font-mono text-[var(--color-neon-yellow)]">{impact.annotation_count}</p>
                    <p className="text-[10px] text-muted-foreground">标注</p>
                  </div>
                  <div className="p-2 rounded bg-secondary">
                    <p className="text-lg font-mono text-muted-foreground">{impact.prediction_count}</p>
                    <p className="text-[10px] text-muted-foreground">预测</p>
                  </div>
                </div>

                {/* Affected datasets */}
                {impact.affected_datasets.length > 0 && (
                  <div className="p-2 rounded bg-destructive/5 border border-destructive/20">
                    <p className="text-xs font-semibold text-destructive mb-1">受影响的数据集</p>
                    {impact.affected_datasets.map((ds) => (
                      <div key={ds.id} className="flex items-center justify-between text-[10px]">
                        <span className="font-mono">{ds.name} ({ds.dataset_type})</span>
                        <span className="text-destructive">-{ds.affected_image_count} 张</span>
                      </div>
                    ))}
                  </div>
                )}

                {impact.safe_to_delete && (
                  <p className="text-xs text-[var(--color-neon-green)]">
                    此数据源无标注和预测记录，可安全删除。
                  </p>
                )}

                {!impact.safe_to_delete && (
                  <p className="text-xs text-[var(--color-neon-yellow)]">
                    此数据源有关联标注/预测/数据集，删除后将全部丢失。
                  </p>
                )}
              </div>
            )}

            {deleteMutation.isError && (
              <p className="text-destructive text-xs">
                删除失败: {(deleteMutation.error as Error).message}
              </p>
            )}

            <DialogFooter>
              <Button variant="outline" size="sm" onClick={() => setShowConfirm(false)}>
                取消
              </Button>
              <Button
                size="sm"
                variant="destructive"
                onClick={() => deleteMutation.mutate()}
                disabled={deleteMutation.isPending}
              >
                {deleteMutation.isPending ? "删除中..." : `确认删除 (${impact?.image_count ?? "?"} 张图像)`}
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </>
  );
}

/* ============================================================
 * 6. DatasetList - 数据集列表（支持删除）
 * ============================================================ */
function DatasetList({ datasets, projectId }: { datasets: DatasetData[]; projectId: string }) {
  const queryClient = useQueryClient();
  const deleteMutation = useMutation({
    mutationFn: (datasetId: string) => trainingApi.deleteDataset(projectId, datasetId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["datasets", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
    },
  });

  return (
    <div className="space-y-2">
      {datasets.map((ds) => (
        <div key={ds.id} className="flex items-center justify-between p-3 rounded bg-secondary group">
          <div className="flex items-center gap-3">
            <Badge variant="outline" className={`text-xs ${
              ds.dataset_type === "train" ? "border-[var(--color-neon-cyan)]/30 text-[var(--color-neon-cyan)]" :
              ds.dataset_type === "test" ? "border-[var(--color-neon-magenta)]/30 text-[var(--color-neon-magenta)]" :
              "border-muted-foreground/30"
            }`}>
              {ds.dataset_type === "train" ? "训练" : ds.dataset_type === "test" ? "测试" : ds.dataset_type === "val" ? "验证" : "池"}
            </Badge>
            <span className="font-mono text-sm">{ds.name}</span>
          </div>
          <div className="flex items-center gap-2">
            <span className="text-xs text-muted-foreground font-mono">{ds.image_count} 张</span>
            <span className="text-xs text-muted-foreground font-mono">v{ds.version}</span>
            <Link href={`/workbench/${projectId}?dataset=${ds.id}`}>
              <Button size="sm" variant="outline" className="text-xs font-mono h-7 border-[var(--color-neon-magenta)]/30 text-[var(--color-neon-magenta)] opacity-0 group-hover:opacity-100 transition-opacity">
                标注 →
              </Button>
            </Link>
            <button
              onClick={() => {
                if (confirm(`确定删除数据集「${ds.name}」？\n图像将放回未标注池，不会被物理删除。`))
                  deleteMutation.mutate(ds.id);
              }}
              className="text-xs text-muted-foreground/30 hover:text-destructive transition-colors opacity-0 group-hover:opacity-100"
            >
              删除
            </button>
          </div>
        </div>
      ))}
      <p className="text-[10px] text-muted-foreground/50 pt-2">
        删除数据集后，图像自动放回未标注池
      </p>
    </div>
  );
}

/* ============================================================
 * 6. ImagePreviewStrip - 数据 Tab 中的紧凑图像预览
 * ============================================================ */
function ImagePreviewStrip({ projectId }: { projectId: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ["images-preview", projectId],
    queryFn: () => imagesApi.listImages(projectId, { page: 1, page_size: 12 }),
  });

  if (isLoading) {
    return (
      <div className="grid grid-cols-4 sm:grid-cols-6 md:grid-cols-8 lg:grid-cols-12 gap-1.5">
        {Array.from({ length: 12 }).map((_, i) => (
          <div key={i} className="aspect-square rounded-md bg-secondary animate-pulse" />
        ))}
      </div>
    );
  }

  if (!data || data.items.length === 0) return null;

  const statusDot: Record<string, string> = {
    unlabeled: "bg-[var(--color-neon-yellow)]",
    labeled: "bg-[var(--color-neon-green)]",
    ignored: "bg-muted-foreground",
  };

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 sm:grid-cols-6 md:grid-cols-8 lg:grid-cols-12 gap-1.5">
        {data.items.map((img) => (
          <div key={img.id} className="relative aspect-square rounded-md overflow-hidden bg-secondary border border-border/40">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img
              src={imagesApi.imageFileUrl(projectId, img.id)}
              alt={img.filename}
              className="w-full h-full object-cover"
              loading="lazy"
            />
            <div className={`absolute top-1 right-1 w-1.5 h-1.5 rounded-full ${statusDot[img.status] || statusDot.unlabeled}`} />
          </div>
        ))}
      </div>
      {data.total > 12 && (
        <p className="text-center text-[10px] font-mono text-muted-foreground">
          显示前 12 张，共 {data.total.toLocaleString()} 张
        </p>
      )}
    </div>
  );
}

/* ============================================================
 * 6. StatCard - 数据统计卡片
 * ============================================================ */
function StatCard({ label, value, color, icon, sub }: {
  label: string;
  value: number;
  color: string;
  icon: string;
  sub?: string;
}) {
  return (
    <div
      className="rounded-lg p-3 border transition-colors"
      style={{
        borderColor: `color-mix(in srgb, ${color} 20%, transparent)`,
        background: `color-mix(in srgb, ${color} 3%, var(--secondary))`,
      }}
    >
      <div className="flex items-center justify-between mb-1">
        <span className="text-[10px] font-mono text-muted-foreground">{label}</span>
        <span className="text-sm opacity-40">{icon}</span>
      </div>
      <div className="flex items-baseline gap-2">
        <span className="text-xl font-mono font-bold" style={{ color }}>{value.toLocaleString()}</span>
        {sub && <span className="text-[10px] font-mono text-muted-foreground">{sub}</span>}
      </div>
    </div>
  );
}

/* ============================================================
 * 6. DedupPanel - 去重面板（Hash + Embedding 双模式）
 * ============================================================ */
function DedupPanel({
  projectId,
  activeTaskId,
  setActiveTaskId,
  activeTaskLabel,
  setActiveTaskLabel,
  dedupMode,
  setDedupMode,
}: {
  projectId: string;
  activeTaskId: string | null;
  setActiveTaskId: (id: string | null) => void;
  activeTaskLabel: string;
  setActiveTaskLabel: (label: string) => void;
  dedupMode: "hash" | "embedding";
  setDedupMode: (mode: "hash" | "embedding") => void;
}) {
  const queryClient = useQueryClient();
  const [hashType, setHashType] = useState("phash");
  const [maxDistance, setMaxDistance] = useState(6);
  const [embThreshold, setEmbThreshold] = useState(0.92);
  const [selectedGroupId, setSelectedGroupId] = useState<string | null>(null);

  // Dedup status (hash/embedding computed counts)
  const { data: dedupStatus } = useQuery({
    queryKey: ["dedup-status", projectId],
    queryFn: () => dedupApi.getStatus(projectId),
  });

  const { data: groups, isLoading: groupsLoading } = useQuery({
    queryKey: ["dedup-groups", projectId],
    queryFn: () => dedupApi.listGroups(projectId),
  });
  const { data: groupDetail } = useQuery({
    queryKey: ["dedup-group-detail", projectId, selectedGroupId],
    queryFn: () => dedupApi.getGroupDetail(projectId, selectedGroupId!),
    enabled: !!selectedGroupId,
  });

  // Poll active task
  const { data: taskStatus } = useQuery({
    queryKey: ["task-status", projectId, activeTaskId],
    queryFn: () => tasksApi.getStatus(projectId, activeTaskId!),
    enabled: !!activeTaskId,
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      if (state === "SUCCESS" || state === "FAILURE") return false;
      return 1500;
    },
  });

  // Handle task completion
  useEffect(() => {
    if (taskStatus?.state === "SUCCESS") {
      // Don't clear immediately — keep showing the "completed" state for a moment
      const timer = setTimeout(() => {
        setActiveTaskId(null);
        setActiveTaskLabel("");
      }, 2000);
      queryClient.invalidateQueries({ queryKey: ["dedup-groups", projectId] });
      queryClient.invalidateQueries({ queryKey: ["dedup-status", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
      return () => clearTimeout(timer);
    }
  }, [taskStatus?.state, queryClient, projectId, setActiveTaskId, setActiveTaskLabel]);

  const computeHashMutation = useMutation({
    mutationFn: () => dedupApi.computeHashes(projectId, [hashType, "dhash"]),
    onSuccess: (data) => { setActiveTaskId(data.task_id); setActiveTaskLabel("计算 Hash"); },
  });
  const scanHashMutation = useMutation({
    mutationFn: () => dedupApi.scanHashDuplicates(projectId, hashType, maxDistance),
    onSuccess: (data) => { setActiveTaskId(data.task_id); setActiveTaskLabel("扫描重复"); },
  });
  const computeEmbMutation = useMutation({
    mutationFn: () => dedupApi.computeEmbeddings(projectId),
    onSuccess: (data) => { setActiveTaskId(data.task_id); setActiveTaskLabel("提取特征"); },
  });
  const scanEmbMutation = useMutation({
    mutationFn: () => dedupApi.scanEmbeddingDuplicates(projectId, "ViT-B-32", embThreshold),
    onSuccess: (data) => { setActiveTaskId(data.task_id); setActiveTaskLabel("搜索近重复"); },
  });
  const resolveMutation = useMutation({
    mutationFn: ({ groupId, keepImageId, action }: { groupId: string; keepImageId: string; action: "ignore" | "delete" }) =>
      dedupApi.resolveGroup(projectId, groupId, keepImageId, action),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["dedup-groups", projectId] });
      queryClient.invalidateQueries({ queryKey: ["image-stats", projectId] });
      setSelectedGroupId(null);
    },
  });

  const computeMutation = dedupMode === "hash" ? computeHashMutation : computeEmbMutation;
  const scanMutation = dedupMode === "hash" ? scanHashMutation : scanEmbMutation;
  const isTaskRunning = !!activeTaskId && taskStatus?.state !== "SUCCESS" && taskStatus?.state !== "FAILURE";
  const isAnyPending = computeMutation.isPending || scanMutation.isPending || isTaskRunning;

  const pendingGroups = groups?.filter((g) => g.status === "pending") ?? [];
  const resolvedGroups = groups?.filter((g) => g.status === "resolved") ?? [];
  const pendingHash = pendingGroups.filter((g) => g.group_type === "hash");
  const pendingEmb = pendingGroups.filter((g) => g.group_type === "embedding");

  const taskProgress = taskStatus?.meta?.progress ?? 0;
  const taskMessage = taskStatus?.meta?.message ?? "";
  const taskFailed = taskStatus?.state === "FAILURE";

  return (
    <div className="space-y-3">
      {/* Compact mode toggle */}
      <div className="flex items-center bg-secondary rounded-md p-0.5 gap-0.5">
        <button
          onClick={() => setDedupMode("hash")}
          disabled={isTaskRunning}
          className={`flex-1 px-2 py-1 rounded text-[10px] font-mono transition-all text-center ${
            dedupMode === "hash" ? "bg-background text-[var(--color-neon-cyan)] shadow-sm" : "text-muted-foreground"
          }`}
        >
          Hash
        </button>
        <button
          onClick={() => setDedupMode("embedding")}
          disabled={isTaskRunning}
          className={`flex-1 px-2 py-1 rounded text-[10px] font-mono transition-all text-center ${
            dedupMode === "embedding" ? "bg-background text-[var(--color-neon-magenta)] shadow-sm" : "text-muted-foreground"
          }`}
        >
          Embedding
        </button>
      </div>

      {/* Parameters */}
      {dedupMode === "hash" ? (
        <div className="space-y-2">
          <div className="flex gap-1">
            {["phash", "dhash", "ahash"].map((h) => (
              <button
                key={h}
                onClick={() => setHashType(h)}
                disabled={isTaskRunning}
                className={`px-2 py-0.5 rounded text-[10px] font-mono border transition-all ${
                  hashType === h
                    ? "border-[var(--color-neon-cyan)] text-[var(--color-neon-cyan)] bg-[var(--color-neon-cyan)]/10"
                    : "border-border text-muted-foreground"
                }`}
              >
                {h}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[10px] text-muted-foreground shrink-0">距离</span>
            <Input
              type="number" min={0} max={32} value={maxDistance}
              onChange={(e) => { const v = parseInt(e.target.value); setMaxDistance(Number.isNaN(v) ? 0 : v); }}
              className="font-mono text-xs w-14 h-7 px-1.5"
              disabled={isTaskRunning}
            />
          </div>
        </div>
      ) : (
        <div className="space-y-2">
          <p className="text-[10px] font-mono text-[var(--color-neon-magenta)]">CLIP ViT-B/32</p>
          <div className="flex items-center gap-2">
            <span className="text-[10px] text-muted-foreground shrink-0">阈值</span>
            <Input
              type="number" min={0.5} max={1.0} step={0.01} value={embThreshold}
              onChange={(e) => { const v = parseFloat(e.target.value); setEmbThreshold(Number.isNaN(v) ? 0.5 : v); }}
              className="font-mono text-xs w-16 h-7 px-1.5"
              disabled={isTaskRunning}
            />
          </div>
        </div>
      )}

      {/* Feature status indicator */}
      {dedupStatus && dedupStatus.total_images > 0 && (() => {
        const computed = dedupMode === "hash" ? dedupStatus.hash_computed : dedupStatus.embedding_computed;
        const total = dedupStatus.total_images;
        const ratio = computed / total;
        const isFullyComputed = computed >= total;
        const label = dedupMode === "hash" ? "Hash" : "特征";
        return (
          <div className={`flex items-center gap-1.5 px-2 py-1.5 rounded-md text-[10px] font-mono border ${
            isFullyComputed
              ? "border-[var(--color-neon-green)]/30 bg-[var(--color-neon-green)]/5 text-[var(--color-neon-green)]"
              : computed > 0
                ? "border-[var(--color-neon-yellow)]/30 bg-[var(--color-neon-yellow)]/5 text-[var(--color-neon-yellow)]"
                : "border-border bg-secondary text-muted-foreground"
          }`}>
            <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${
              isFullyComputed ? "bg-[var(--color-neon-green)]" : computed > 0 ? "bg-[var(--color-neon-yellow)]" : "bg-muted-foreground"
            }`} />
            <span>
              {isFullyComputed
                ? `✓ ${label}已就绪 (${computed}张)`
                : computed > 0
                  ? `${label}部分就绪 ${computed}/${total}`
                  : `${label}未计算`}
            </span>
            {!isFullyComputed && computed > 0 && (
              <span className="text-muted-foreground ml-auto">{Math.round(ratio * 100)}%</span>
            )}
          </div>
        );
      })()}

      {/* Action buttons (stacked) */}
      <div className="flex flex-col gap-1.5">
        <Button
          size="sm" variant="outline"
          className="w-full font-mono text-[10px] h-7"
          onClick={() => computeMutation.mutate()}
          disabled={isAnyPending}
        >
          {computeMutation.isPending
            ? "提交中..."
            : dedupMode === "hash" ? "① 计算 Hash" : "① 提取特征"}
        </Button>
        <Button
          size="sm"
          className={`w-full font-mono text-[10px] h-7 text-black ${
            dedupMode === "hash"
              ? "bg-[var(--color-neon-cyan)] hover:bg-[var(--color-neon-cyan)]/80"
              : "bg-[var(--color-neon-magenta)] hover:bg-[var(--color-neon-magenta)]/80"
          }`}
          onClick={() => scanMutation.mutate()}
          disabled={isAnyPending}
        >
          {scanMutation.isPending
            ? "提交中..."
            : dedupMode === "hash" ? "② 扫描重复" : "② 搜索近重复"}
        </Button>
      </div>

      {/* Task progress bar */}
      {activeTaskId && (
        <div className="space-y-1.5 p-2 border border-border rounded-lg bg-card/50">
          <p className="text-[10px] font-medium text-muted-foreground">{activeTaskLabel}</p>
          <Progress
            value={taskFailed ? 100 : taskProgress}
            className={`h-1.5 ${taskFailed ? "[&>div]:bg-destructive" : taskStatus?.state === "SUCCESS" ? "[&>div]:bg-[var(--color-neon-green)]" : ""}`}
          />
          <div className="flex items-center justify-between">
            <p className="text-[9px] text-muted-foreground font-mono truncate mr-2">
              {taskFailed
                ? `失败: ${taskStatus?.error ?? "未知错误"}`
                : taskMessage || (taskStatus?.state === "PENDING" ? "等待执行..." : "处理中...")}
            </p>
            <p className="text-[9px] text-muted-foreground font-mono tabular-nums shrink-0">
              {taskProgress}%
            </p>
          </div>
        </div>
      )}

      {/* Error messages */}
      {(computeMutation.isError || scanMutation.isError) && (
        <p className="text-[10px] text-destructive truncate">
          {((computeMutation.error || scanMutation.error) as Error)?.message}
        </p>
      )}

      {/* Stats */}
      {groups && groups.length > 0 && (
        <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
          <span className="text-[var(--color-neon-cyan)]">H:{pendingHash.length}</span>
          <span className="text-[var(--color-neon-magenta)]">E:{pendingEmb.length}</span>
          <span className="text-[var(--color-neon-green)]">✓{resolvedGroups.length}</span>
        </div>
      )}

      {/* Group list */}
      {groupsLoading ? (
        <p className="text-[10px] text-muted-foreground font-mono animate-pulse">加载中...</p>
      ) : pendingGroups.length > 0 ? (
        <div className="space-y-1 max-h-[200px] overflow-y-auto">
          {pendingGroups.map((g) => (
            <button
              key={g.id}
              onClick={() => setSelectedGroupId(g.id)}
              className={`w-full text-left p-1.5 rounded text-[10px] font-mono transition-all flex items-center gap-1.5 ${
                selectedGroupId === g.id
                  ? "bg-[var(--color-neon-cyan)]/10 border border-[var(--color-neon-cyan)]/30"
                  : "bg-secondary hover:bg-secondary/80 border border-transparent"
              }`}
            >
              <span className={`w-1.5 h-1.5 rounded-full shrink-0 ${
                g.group_type === "embedding" ? "bg-[var(--color-neon-magenta)]" : "bg-[var(--color-neon-cyan)]"
              }`} />
              <span className="truncate">{g.id.slice(0, 8)}</span>
            </button>
          ))}
        </div>
      ) : (
        <p className="text-[10px] text-muted-foreground text-center py-2">暂无待处理组</p>
      )}

      {/* Group detail (inline) */}
      {groupDetail && (
        <div className="space-y-2 pt-2 border-t border-border">
          <p className="text-[10px] font-semibold text-muted-foreground">重复组详情</p>
          <div className="grid grid-cols-2 gap-1.5">
            {groupDetail.members.map((m) => (
              <div key={m.image_id}>
                <div className="aspect-square rounded overflow-hidden bg-secondary border border-border">
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={imagesApi.imageFileUrl(projectId, m.image_id)}
                    alt={m.filename}
                    className="w-full h-full object-cover"
                    loading="lazy"
                  />
                </div>
                <p className="text-[8px] font-mono text-muted-foreground truncate mt-0.5">{m.filename}</p>
                <Button
                  size="sm" variant="outline"
                  className="text-[8px] h-5 px-1.5 mt-0.5 w-full font-mono border-[var(--color-neon-green)]/30 text-[var(--color-neon-green)]"
                  onClick={() => resolveMutation.mutate({
                    groupId: selectedGroupId!,
                    keepImageId: m.image_id,
                    action: "ignore",
                  })}
                  disabled={resolveMutation.isPending}
                >
                  保留
                </Button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/* ============================================================
 * 7. SideEvalPanel - 侧栏评估标签页（跨实验对比）
 * ============================================================ */
function SideEvalPanel({
  projectId,
  experiments,
  models,
}: {
  projectId: string;
  experiments: ExperimentData[] | undefined;
  models: ModelCheckpointData[] | undefined;
}) {
  const completedExps = experiments?.filter((e) => e.status === "completed") ?? [];

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-semibold text-muted-foreground">评估概览</h4>
        <span className="text-[9px] text-muted-foreground font-mono">详见 Step 5</span>
      </div>

      {completedExps.length > 0 ? (
        <div className="space-y-1.5">
          {completedExps.slice(0, 6).map((exp) => (
            <div key={exp.id} className="p-2 rounded bg-secondary space-y-1">
              <div className="flex items-center justify-between">
                <span className="text-[10px] font-mono truncate max-w-[140px]">{exp.name}</span>
                <span className="text-[10px] text-[var(--color-neon-green)] font-mono">done</span>
              </div>
              {exp.metrics && (
                <div className="flex flex-wrap gap-x-3 gap-y-0.5">
                  {Object.entries(exp.metrics).slice(0, 4).map(([k, v]) => (
                    <span key={k} className="text-[9px] font-mono text-muted-foreground">
                      {k}: <span className="text-[var(--color-neon-cyan)]">
                        {typeof v === "number" ? (v < 1 ? (v * 100).toFixed(1) + "%" : v.toFixed(2)) : String(v)}
                      </span>
                    </span>
                  ))}
                </div>
              )}
            </div>
          ))}
        </div>
      ) : (
        <p className="text-xs text-muted-foreground text-center py-6">
          完成训练并推理后才能查看评估结果
        </p>
      )}

      {/* Model count summary */}
      <div className="flex items-center justify-between text-xs pt-2 border-t border-border">
        <span className="text-muted-foreground">Best 检查点</span>
        <span className="font-mono">{models?.filter((m) => m.checkpoint_type === "best").length ?? 0} 个</span>
      </div>
    </div>
  );
}

/* ============================================================
 * 7b. UnifiedModelPanel - 统一模型管理面板
 * 合并原 ModelsPanel + ModelRegistryPanel，
 * 包含生命周期统计条、sub-tab 切换、内嵌注册操作
 * ============================================================ */
function UnifiedModelPanel({
  projectId,
  models,
}: {
  projectId: string;
  models: ModelCheckpointData[] | undefined;
}) {
  const queryClient = useQueryClient();
  const [subView, setSubView] = useState<"checkpoints" | "registry">("checkpoints");
  const [typeFilter, setTypeFilter] = useState<string>("all");

  // --- 内嵌注册弹窗状态 ---
  const [regOpen, setRegOpen] = useState(false);
  const [regName, setRegName] = useState("");
  const [regDesc, setRegDesc] = useState("");
  const [regCkptId, setRegCkptId] = useState("");

  // --- 数据 ---
  const { data: registeredModels, isLoading: registryLoading } = useQuery({
    queryKey: ["registry", projectId],
    queryFn: () => lineageApi.listRegisteredModels(projectId),
  });

  const registerMutation = useMutation({
    mutationFn: () => lineageApi.registerModelVersion(projectId, {
      name: regName,
      description: regDesc || undefined,
      checkpoint_id: regCkptId,
    }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["registry", projectId] });
      queryClient.invalidateQueries({ queryKey: ["models", projectId] });
      setRegOpen(false);
      setRegName("");
      setRegDesc("");
      setRegCkptId("");
    },
  });

  const promoteMutation = useMutation({
    mutationFn: ({ modelId, versionId, stage }: { modelId: string; versionId: string; stage: string }) =>
      lineageApi.promoteVersion(projectId, modelId, versionId, { stage }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["registry", projectId] });
      queryClient.invalidateQueries({ queryKey: ["models", projectId] });
    },
  });

  // --- 生命周期统计 ---
  const lifecycleCounts = useMemo(() => {
    if (!models) return { discovered: 0, registered: 0, champion: 0, total: 0 };
    const discovered = models.filter((m) => m.lifecycle_stage === "discovered").length;
    const registered = models.filter((m) => m.lifecycle_stage === "registered").length;
    const champion = models.filter((m) => m.lifecycle_stage === "champion").length;
    return { discovered, registered, champion, total: models.length };
  }, [models]);

  // --- 按实验分组（检查点视图） ---
  const grouped = useMemo(() => {
    if (!models) return [];
    const filtered = typeFilter === "all" ? models : models.filter((m) => m.checkpoint_type === typeFilter);
    const map = new Map<string, { expName: string; expStatus: string | null; dsName: string | null; items: ModelCheckpointData[] }>();
    for (const m of filtered) {
      const key = m.experiment_id;
      if (!map.has(key)) {
        map.set(key, {
          expName: m.experiment_name || "Unknown Experiment",
          expStatus: m.experiment_status,
          dsName: m.dataset_name,
          items: [],
        });
      }
      map.get(key)!.items.push(m);
    }
    return Array.from(map.entries());
  }, [models, typeFilter]);

  // --- 建立 checkpoint_id → 上下文 的映射，给注册表视图用 ---
  const ckptContextMap = useMemo(() => {
    const map = new Map<string, { name: string | null; expName: string | null; dsName: string | null; type: string }>();
    if (models) {
      for (const m of models) {
        map.set(m.id, { name: m.name, expName: m.experiment_name, dsName: m.dataset_name, type: m.checkpoint_type });
      }
    }
    return map;
  }, [models]);

  // 点击检查点卡片上的「注册」按钮
  const handleRegisterClick = (ckptId: string) => {
    setRegCkptId(ckptId);
    setRegName("");
    setRegDesc("");
    setRegOpen(true);
  };

  return (
    <div className="space-y-3">
      {/* ─── 标题 + 发现按钮 ─── */}
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-semibold text-muted-foreground">模型管理</h4>
        <DiscoverModelsButton projectId={projectId} />
      </div>

      {/* ─── 生命周期统计条 ─── */}
      <div className="flex items-center gap-1 text-[10px] font-mono">
        <span className="text-muted-foreground">discovered</span>
        <span className="font-bold text-foreground">{lifecycleCounts.discovered}</span>
        <span className="text-muted-foreground mx-0.5">&rarr;</span>
        <span className="text-[var(--color-neon-cyan)]">registered</span>
        <span className="font-bold text-foreground">{lifecycleCounts.registered}</span>
        <span className="text-muted-foreground mx-0.5">&rarr;</span>
        <span className="text-yellow-400">production</span>
        <span className="font-bold text-foreground">{lifecycleCounts.champion}</span>
      </div>

      {/* ─── Sub-tab 切换 ─── */}
      <div className="flex gap-1 border-b border-border pb-1.5">
        {([
          { key: "checkpoints" as const, label: "检查点" },
          { key: "registry" as const, label: "注册表" },
        ]).map((tab) => (
          <button
            key={tab.key}
            onClick={() => setSubView(tab.key)}
            className={`text-[10px] font-mono px-2 py-0.5 rounded-t transition-colors ${
              subView === tab.key
                ? "bg-[var(--color-neon-cyan)]/10 text-[var(--color-neon-cyan)] border border-[var(--color-neon-cyan)]/30 border-b-0"
                : "text-muted-foreground hover:text-foreground border border-transparent"
            }`}
          >
            {tab.label}
            {tab.key === "registry" && registeredModels ? ` (${registeredModels.length})` : ""}
          </button>
        ))}
      </div>

      {/* ════════════════════════════════════════
       *  Sub-view 1: 检查点视图
       * ════════════════════════════════════════ */}
      {subView === "checkpoints" && (
        <div className="space-y-2">
          {/* 类型过滤 */}
          <div className="flex gap-1">
            {["all", "best", "last"].map((t) => (
              <button
                key={t}
                onClick={() => setTypeFilter(t)}
                className={`text-[10px] font-mono px-2 py-0.5 rounded transition-colors ${
                  typeFilter === t
                    ? "bg-[var(--color-neon-cyan)]/10 text-[var(--color-neon-cyan)] border border-[var(--color-neon-cyan)]/30"
                    : "text-muted-foreground hover:text-foreground border border-transparent"
                }`}
              >
                {t === "all" ? "全部" : t}
              </button>
            ))}
          </div>

          {grouped.length > 0 ? (
            <div className="space-y-2">
              {grouped.map(([expId, group]) => (
                <div key={expId} className="space-y-1">
                  {/* 实验头 */}
                  <div className="flex items-center gap-1.5 text-[10px]">
                    <span className="font-mono font-bold text-foreground truncate max-w-[140px]" title={group.expName}>
                      {group.expName}
                    </span>
                    {group.expStatus && (
                      <Badge variant="outline" className={`text-[8px] px-1 py-0 ${
                        group.expStatus === "completed" ? "border-[var(--color-neon-green)]/30 text-[var(--color-neon-green)]" :
                        group.expStatus === "external" ? "border-purple-400/30 text-purple-400" :
                        "border-border"
                      }`}>
                        {group.expStatus}
                      </Badge>
                    )}
                    {group.dsName && (
                      <span className="text-muted-foreground truncate max-w-[100px]" title={group.dsName}>
                        &larr; {group.dsName}
                      </span>
                    )}
                  </div>
                  {/* Checkpoint 卡片 */}
                  {group.items.map((m) => (
                    <div key={m.id} className="p-2 rounded bg-secondary text-xs space-y-1 ml-2 border-l-2 border-border">
                      <div className="flex items-center justify-between">
                        <div className="flex items-center gap-1.5">
                          <Badge variant="outline" className={`text-[10px] ${
                            m.checkpoint_type === "best" ? "border-[var(--color-neon-green)]/30 text-[var(--color-neon-green)]" : "border-border"
                          }`}>
                            {m.checkpoint_type}
                          </Badge>
                          {/* 生命周期状态 badge + 内嵌操作 */}
                          {m.lifecycle_stage === "champion" && (
                            <span className="text-[9px] text-yellow-400 font-mono font-bold">★ champion</span>
                          )}
                          {m.lifecycle_stage === "registered" && (
                            <Badge variant="outline" className="text-[8px] px-1 py-0 border-[var(--color-neon-cyan)]/30 text-[var(--color-neon-cyan)]">
                              registered
                            </Badge>
                          )}
                        </div>
                        {/* 操作按钮：仅 discovered 显示注册入口 */}
                        {m.lifecycle_stage === "discovered" && (
                          <button
                            onClick={() => handleRegisterClick(m.id)}
                            className="text-[9px] font-mono text-[var(--color-neon-cyan)] hover:underline whitespace-nowrap"
                          >
                            注册 &rarr;
                          </button>
                        )}
                      </div>
                      <div className="font-mono text-foreground truncate text-[10px]" title={m.name || m.file_path}>
                        {m.name || m.file_path.split("/").pop()}
                      </div>
                      {m.metrics && (
                        <div className="flex gap-2 text-muted-foreground text-[10px]">
                          {(m.metrics as Record<string, number>).val_f1 != null && (
                            <span>F1: {((m.metrics as Record<string, number>).val_f1 * 100).toFixed(1)}%</span>
                          )}
                          {(m.metrics as Record<string, number>).val_accuracy != null && (
                            <span>Acc: {((m.metrics as Record<string, number>).val_accuracy * 100).toFixed(1)}%</span>
                          )}
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-muted-foreground text-center py-4">暂无模型</p>
          )}
        </div>
      )}

      {/* ════════════════════════════════════════
       *  Sub-view 2: 注册表视图
       * ════════════════════════════════════════ */}
      {subView === "registry" && (
        <div className="space-y-2">
          {registryLoading ? (
            <p className="text-[10px] text-muted-foreground text-center py-4 font-mono animate-pulse">加载中...</p>
          ) : registeredModels && registeredModels.length > 0 ? (
            <div className="space-y-2">
              {registeredModels.map((rm) => (
                <div key={rm.id} className="p-2 rounded bg-secondary space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-mono font-bold text-foreground">{rm.name}</span>
                    <span className="text-[9px] text-muted-foreground">{rm.versions.length} 版本</span>
                  </div>
                  {rm.description && (
                    <p className="text-[10px] text-muted-foreground">{rm.description}</p>
                  )}
                  <div className="space-y-1">
                    {rm.versions.map((v) => {
                      const ctx = ckptContextMap.get(v.checkpoint_id);
                      return (
                        <div key={v.id} className="text-[10px] p-1.5 rounded bg-background/50 space-y-0.5">
                          <div className="flex items-center justify-between">
                            <div className="flex items-center gap-1.5">
                              <span className="font-mono font-bold">v{v.version}</span>
                              <Badge variant="outline" className={`text-[8px] px-1 py-0 ${
                                v.stage === "production" ? "border-yellow-400/30 text-yellow-400" :
                                v.stage === "archived" ? "border-muted-foreground/30 text-muted-foreground" :
                                "border-[var(--color-neon-cyan)]/30 text-[var(--color-neon-cyan)]"
                              }`}>
                                {v.stage}
                              </Badge>
                              {rm.champion_version_id === v.id && (
                                <span className="text-[8px] text-yellow-400 font-mono">★</span>
                              )}
                            </div>
                            <div className="flex items-center gap-1">
                              {v.stage === "staging" && (
                                <button
                                  onClick={() => promoteMutation.mutate({ modelId: rm.id, versionId: v.id, stage: "production" })}
                                  disabled={promoteMutation.isPending}
                                  className="text-[8px] font-mono text-[var(--color-neon-green)] hover:underline"
                                >
                                  升级
                                </button>
                              )}
                              {v.stage === "production" && rm.champion_version_id !== v.id && (
                                <button
                                  onClick={() => promoteMutation.mutate({ modelId: rm.id, versionId: v.id, stage: "archived" })}
                                  disabled={promoteMutation.isPending}
                                  className="text-[8px] font-mono text-muted-foreground hover:underline"
                                >
                                  归档
                                </button>
                              )}
                            </div>
                          </div>
                          {/* 版本来源上下文 */}
                          {ctx && (
                            <div className="flex items-center gap-1.5 text-[9px] text-muted-foreground pl-0.5">
                              {ctx.expName && <span title={ctx.expName}>实验: {ctx.expName}</span>}
                              {ctx.dsName && <span>&middot; {ctx.dsName}</span>}
                              {ctx.type && <span>&middot; {ctx.type}</span>}
                            </div>
                          )}
                          {/* 版本指标 */}
                          {v.metrics && (
                            <div className="flex gap-2 text-[9px] text-muted-foreground pl-0.5">
                              {(v.metrics as Record<string, number>).val_f1 != null && (
                                <span>F1: {((v.metrics as Record<string, number>).val_f1 * 100).toFixed(1)}%</span>
                              )}
                              {(v.metrics as Record<string, number>).val_accuracy != null && (
                                <span>Acc: {((v.metrics as Record<string, number>).val_accuracy * 100).toFixed(1)}%</span>
                              )}
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-xs text-muted-foreground text-center py-4">
              暂无注册模型 — 在检查点视图中点击「注册」开始
            </p>
          )}
        </div>
      )}

      {/* ─── 内嵌注册弹窗（从检查点卡片触发） ─── */}
      <Dialog open={regOpen} onOpenChange={setRegOpen}>
        <DialogContent className="glass max-w-sm">
          <DialogHeader>
            <DialogTitle className="text-[var(--color-neon-cyan)] font-mono">注册模型版本</DialogTitle>
            <DialogDescription>
              将此 checkpoint 注册到模型注册表，分配名称和版本
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-3 py-2">
            {/* 显示选中的 checkpoint 上下文 */}
            {regCkptId && (() => {
              const ctx = ckptContextMap.get(regCkptId);
              return ctx ? (
                <div className="p-2 rounded bg-secondary text-[10px] font-mono space-y-0.5">
                  <div className="text-foreground truncate">{ctx.name || regCkptId}</div>
                  <div className="flex items-center gap-2 text-muted-foreground">
                    {ctx.expName && <span>实验: {ctx.expName}</span>}
                    {ctx.dsName && <span>&middot; {ctx.dsName}</span>}
                    <span>&middot; {ctx.type}</span>
                  </div>
                </div>
              ) : null;
            })()}
            <div className="space-y-1">
              <UILabel className="text-xs">模型名称</UILabel>
              <Input
                value={regName}
                onChange={(e) => setRegName(e.target.value)}
                placeholder="例: cat-dog-classifier"
                className="font-mono text-sm"
              />
              <p className="text-[9px] text-muted-foreground">已有同名模型将自动递增版本号</p>
            </div>
            <div className="space-y-1">
              <UILabel className="text-xs">描述 (可选)</UILabel>
              <Input
                value={regDesc}
                onChange={(e) => setRegDesc(e.target.value)}
                placeholder="模型用途简介"
                className="text-sm"
              />
            </div>
            {registerMutation.isError && (
              <p className="text-destructive text-xs">注册失败: {(registerMutation.error as Error).message}</p>
            )}
          </div>
          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setRegOpen(false)}>取消</Button>
            <Button
              size="sm"
              onClick={() => registerMutation.mutate()}
              disabled={!regName.trim() || !regCkptId || registerMutation.isPending}
              className="bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)]/80 font-mono"
            >
              {registerMutation.isPending ? "注册中..." : "注册"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}

/* ============================================================
 * 9. LineagePanel - 谱系摘要 + 快照对比入口
 * ============================================================ */
function LineagePanel({ projectId }: { projectId: string }) {
  const [subView, setSubView] = useState<"summary" | "snapshot-diff">("summary");

  const { data: lineage, isLoading } = useQuery({
    queryKey: ["lineage", projectId],
    queryFn: () => lineageApi.getLineage(projectId),
  });

  const { data: datasets } = useQuery({
    queryKey: ["datasets", projectId],
    queryFn: () => trainingApi.listDatasets(projectId),
  });

  const [selectedDatasetId, setSelectedDatasetId] = useState<string>("");

  const typeColors: Record<string, string> = {
    dataset: "text-[var(--color-neon-cyan)]",
    snapshot: "text-[var(--color-neon-yellow)]",
    experiment: "text-[var(--color-neon-magenta)]",
    checkpoint: "text-[var(--color-neon-green)]",
    registered_model: "text-yellow-400",
  };

  const typeLabels: Record<string, string> = {
    dataset: "数据集",
    snapshot: "快照",
    experiment: "实验",
    checkpoint: "模型",
    registered_model: "注册模型",
  };

  return (
    <div className="space-y-3">
      {/* Sub-view toggle */}
      <div className="flex items-center bg-secondary rounded-md p-0.5 gap-0.5">
        <button
          onClick={() => setSubView("summary")}
          className={`flex-1 px-2 py-1 rounded text-[10px] font-mono transition-all text-center ${
            subView === "summary" ? "bg-background text-[var(--color-neon-yellow)] shadow-sm" : "text-muted-foreground"
          }`}
        >
          谱系摘要
        </button>
        <button
          onClick={() => setSubView("snapshot-diff")}
          className={`flex-1 px-2 py-1 rounded text-[10px] font-mono transition-all text-center ${
            subView === "snapshot-diff" ? "bg-background text-[var(--color-neon-yellow)] shadow-sm" : "text-muted-foreground"
          }`}
        >
          快照对比
        </button>
      </div>

      {subView === "summary" && (
        <>
          <p className="text-[9px] text-muted-foreground font-mono">
            点击页面顶部「数据谱系 DAG ▼」展开交互式图
          </p>

          {isLoading ? (
            <p className="text-[10px] text-muted-foreground text-center py-4 font-mono animate-pulse">加载谱系...</p>
          ) : !lineage || lineage.nodes.length === 0 ? (
            <p className="text-xs text-muted-foreground text-center py-4">暂无谱系数据</p>
          ) : (
            <>
              {/* Summary stats */}
              <div className="flex flex-wrap gap-1.5">
                {(() => {
                  const groups: Record<string, number> = {};
                  for (const node of lineage.nodes) {
                    groups[node.type] = (groups[node.type] ?? 0) + 1;
                  }
                  return Object.entries(groups).map(([type, count]) => (
                    <span key={type} className={`text-[10px] font-mono px-1.5 py-0.5 rounded bg-secondary ${typeColors[type] || "text-foreground"}`}>
                      {typeLabels[type] || type}: {count}
                    </span>
                  ));
                })()}
              </div>

              {/* Compact topological list */}
              <div className="space-y-1.5 max-h-[300px] overflow-y-auto">
                {["dataset", "snapshot", "experiment", "checkpoint", "registered_model"].map((type) => {
                  const nodes = lineage.nodes.filter((n) => n.type === type);
                  if (nodes.length === 0) return null;
                  return (
                    <div key={type}>
                      <p className={`text-[10px] font-semibold font-mono mb-0.5 ${typeColors[type]}`}>
                        {typeLabels[type]} ({nodes.length})
                      </p>
                      <div className="space-y-0.5">
                        {nodes.map((node) => {
                          const inEdges = lineage.edges.filter((e) => e.target === node.id);
                          return (
                            <div key={node.id} className="p-1 rounded bg-secondary/60 text-[10px] font-mono">
                              <span className={typeColors[type]}>{node.label}</span>
                              {inEdges.length > 0 && (
                                <span className="text-muted-foreground ml-1.5">
                                  ← {inEdges.map((e) => {
                                    const src = lineage.nodes.find((n) => n.id === e.source);
                                    return src?.label || e.source.slice(0, 8);
                                  }).join(", ")}
                                </span>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </>
      )}

      {subView === "snapshot-diff" && (
        <div className="space-y-3">
          <div className="space-y-1">
            <p className="text-[10px] font-mono text-muted-foreground">选择数据集</p>
            <div className="space-y-1 max-h-[100px] overflow-y-auto">
              {datasets?.map((ds) => (
                <button
                  key={ds.id}
                  onClick={() => setSelectedDatasetId(ds.id)}
                  className={`w-full text-left p-1.5 rounded text-[10px] font-mono transition-all ${
                    selectedDatasetId === ds.id
                      ? "bg-[var(--color-neon-yellow)]/10 border border-[var(--color-neon-yellow)]/30"
                      : "bg-secondary hover:bg-secondary/80 border border-transparent"
                  }`}
                >
                  {ds.name} ({ds.dataset_type})
                </button>
              ))}
            </div>
          </div>
          {selectedDatasetId && (
            <SnapshotDiffPanel projectId={projectId} datasetId={selectedDatasetId} />
          )}
        </div>
      )}
    </div>
  );
}

/* ============================================================
 * 10. DatasetHealthPanel - 数据集健康检查面板
 * ============================================================ */
function DatasetHealthPanel({
  projectId,
  datasets,
}: {
  projectId: string;
  datasets: DatasetData[] | undefined;
}) {
  const [selectedDsId, setSelectedDsId] = useState<string>("");

  const { data: health, isLoading } = useQuery({
    queryKey: ["dataset-health", projectId, selectedDsId],
    queryFn: () => opsApi.datasetHealth(projectId, selectedDsId),
    enabled: !!selectedDsId,
  });

  const scoreColor = (score: number) =>
    score >= 80 ? "text-[var(--color-neon-green)]" :
    score >= 50 ? "text-[var(--color-neon-yellow)]" :
    "text-red-400";

  return (
    <div className="space-y-3">
      <h4 className="text-xs font-semibold text-muted-foreground">数据集健康检查</h4>

      <div className="space-y-1 max-h-[100px] overflow-y-auto">
        {datasets?.map((ds) => (
          <button
            key={ds.id}
            onClick={() => setSelectedDsId(ds.id)}
            className={`w-full text-left p-1.5 rounded text-[10px] font-mono transition-all ${
              selectedDsId === ds.id
                ? "bg-[var(--color-neon-green)]/10 border border-[var(--color-neon-green)]/30"
                : "bg-secondary hover:bg-secondary/80 border border-transparent"
            }`}
          >
            {ds.name} ({ds.dataset_type}, {ds.image_count} 张)
          </button>
        ))}
      </div>

      {isLoading && (
        <p className="text-[10px] text-muted-foreground text-center py-4 animate-pulse font-mono">检查中...</p>
      )}

      {health && (
        <div className="space-y-3">
          {/* Quality Score */}
          <div className="text-center p-3 rounded-lg bg-secondary border border-border">
            <p className={`text-3xl font-mono font-bold ${scoreColor(health.quality_score)}`}>
              {health.quality_score}
            </p>
            <p className="text-[10px] text-muted-foreground">健康评分</p>
          </div>

          {/* Key metrics */}
          <div className="grid grid-cols-2 gap-1.5">
            <div className="p-2 rounded bg-secondary text-center">
              <p className="text-sm font-mono text-[var(--color-neon-cyan)]">{health.labeled_count}</p>
              <p className="text-[9px] text-muted-foreground">已标注</p>
            </div>
            <div className="p-2 rounded bg-secondary text-center">
              <p className="text-sm font-mono text-[var(--color-neon-yellow)]">{health.unlabeled_count}</p>
              <p className="text-[9px] text-muted-foreground">未标注</p>
            </div>
            <div className="p-2 rounded bg-secondary text-center">
              <p className="text-sm font-mono">{(health.annotation_coverage * 100).toFixed(0)}%</p>
              <p className="text-[9px] text-muted-foreground">覆盖率</p>
            </div>
            <div className="p-2 rounded bg-secondary text-center">
              <p className="text-sm font-mono">{health.imbalance_ratio.toFixed(1)}:1</p>
              <p className="text-[9px] text-muted-foreground">不平衡比</p>
            </div>
          </div>

          {/* Class distribution */}
          {Object.keys(health.class_distribution).length > 0 && (
            <div className="space-y-1">
              <p className="text-[10px] font-mono text-muted-foreground">类别分布</p>
              {Object.entries(health.class_distribution).map(([cls, cnt]) => {
                const pct = health.total_images > 0 ? (cnt / health.labeled_count) * 100 : 0;
                return (
                  <div key={cls} className="flex items-center gap-2 text-[10px] font-mono">
                    <span className="w-16 truncate text-foreground">{cls}</span>
                    <div className="flex-1 h-1.5 bg-secondary rounded-full overflow-hidden">
                      <div className="h-full bg-[var(--color-neon-cyan)] rounded-full" style={{ width: `${pct}%` }} />
                    </div>
                    <span className="w-8 text-right text-muted-foreground">{cnt}</span>
                  </div>
                );
              })}
            </div>
          )}

          {/* Issues */}
          <div className="space-y-1">
            {health.issues.map((issue, i) => (
              <div
                key={i}
                className={`text-[10px] font-mono p-1.5 rounded ${
                  issue.includes("良好") ? "bg-[var(--color-neon-green)]/10 text-[var(--color-neon-green)]" :
                  issue.includes("严重") ? "bg-red-400/10 text-red-400" :
                  "bg-[var(--color-neon-yellow)]/10 text-[var(--color-neon-yellow)]"
                }`}
              >
                {issue}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/* ============================================================
 * 11. ConfigTemplatesPanel - 配置模板管理面板
 * ============================================================ */
function ConfigTemplatesPanel({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");

  const { data: templates, isLoading } = useQuery({
    queryKey: ["config-templates", projectId],
    queryFn: () => opsApi.listTemplates(projectId),
  });

  const { data: experiments } = useQuery({
    queryKey: ["experiments", projectId],
    queryFn: () => trainingApi.listExperiments(projectId),
  });

  const fromExpMutation = useMutation({
    mutationFn: ({ expId, name }: { expId: string; name: string }) =>
      opsApi.createTemplateFromExperiment(projectId, expId, name),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["config-templates", projectId] });
      setShowCreate(false);
      setNewName("");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => opsApi.deleteTemplate(projectId, id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["config-templates", projectId] }),
  });

  const setDefaultMutation = useMutation({
    mutationFn: (id: string) => opsApi.updateTemplate(projectId, id, { is_default: true }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["config-templates", projectId] }),
  });

  const completedExps = experiments?.filter((e) => e.status === "completed") ?? [];

  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between">
        <h4 className="text-xs font-semibold text-muted-foreground">配置模板</h4>
        <Button
          size="sm" variant="outline"
          className="font-mono text-[10px] h-6 border-[var(--color-neon-cyan)]/30 text-[var(--color-neon-cyan)]"
          onClick={() => setShowCreate(!showCreate)}
        >
          {showCreate ? "取消" : "+ 新建"}
        </Button>
      </div>

      {/* Create from experiment */}
      {showCreate && (
        <div className="space-y-2 p-2 rounded bg-secondary border border-border">
          <p className="text-[10px] font-mono text-muted-foreground">从已完成实验提取配置</p>
          <Input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder="模板名称"
            className="text-xs font-mono h-7"
          />
          <div className="space-y-1 max-h-[120px] overflow-y-auto">
            {completedExps.map((exp) => (
              <button
                key={exp.id}
                onClick={() => {
                  if (newName.trim()) {
                    fromExpMutation.mutate({ expId: exp.id, name: newName });
                  }
                }}
                disabled={!newName.trim() || fromExpMutation.isPending}
                className="w-full text-left p-1.5 rounded text-[10px] font-mono bg-background/50 hover:bg-background transition-colors disabled:opacity-50"
              >
                <span className="text-foreground">{exp.name}</span>
                <span className="text-muted-foreground ml-1">
                  ({(exp.hydra_config as Record<string, Record<string, string>>)?.model?.backbone ?? "?"})
                </span>
              </button>
            ))}
          </div>
          {fromExpMutation.isError && (
            <p className="text-destructive text-[10px]">{(fromExpMutation.error as Error).message}</p>
          )}
        </div>
      )}

      {/* Template list */}
      {isLoading ? (
        <p className="text-[10px] text-muted-foreground text-center py-4 animate-pulse font-mono">加载中...</p>
      ) : templates && templates.length > 0 ? (
        <div className="space-y-1.5">
          {templates.map((t) => (
            <div key={t.id} className="p-2 rounded bg-secondary text-[10px] font-mono space-y-1 group">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5">
                  <span className="text-foreground font-bold">{t.name}</span>
                  {t.is_default && (
                    <Badge variant="outline" className="text-[8px] px-1 py-0 border-[var(--color-neon-green)]/30 text-[var(--color-neon-green)]">
                      默认
                    </Badge>
                  )}
                </div>
                <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
                  {!t.is_default && (
                    <button
                      onClick={() => setDefaultMutation.mutate(t.id)}
                      className="text-[8px] text-[var(--color-neon-cyan)] hover:underline"
                    >
                      设为默认
                    </button>
                  )}
                  <button
                    onClick={() => {
                      if (confirm(`删除模板「${t.name}」？`)) deleteMutation.mutate(t.id);
                    }}
                    className="text-[8px] text-muted-foreground hover:text-destructive"
                  >
                    删除
                  </button>
                </div>
              </div>
              {t.description && (
                <p className="text-muted-foreground">{t.description}</p>
              )}
              {/* Show key config values */}
              {(() => {
                const model = t.config.model as Record<string, unknown> | undefined;
                const training = t.config.training as Record<string, unknown> | undefined;
                return (
                  <div className="flex flex-wrap gap-1.5 text-muted-foreground">
                    {model && <span>{String(model.backbone ?? "?")}</span>}
                    {training && (
                      <>
                        <span>ep:{String(training.epochs ?? "?")}</span>
                        <span>bs:{String(training.batch_size ?? "?")}</span>
                      </>
                    )}
                  </div>
                );
              })()}
            </div>
          ))}
        </div>
      ) : (
        <p className="text-xs text-muted-foreground text-center py-4">
          暂无模板 — 训练完成后可提取配置为模板
        </p>
      )}
    </div>
  );
}

/* ============================================================
 * 12. DiscoverModelsButton - 发现模型按钮
 * ============================================================ */
function DiscoverModelsButton({ projectId }: { projectId: string }) {
  const [open, setOpen] = useState(false);
  const [outputDir, setOutputDir] = useState("");
  const queryClient = useQueryClient();

  const mutation = useMutation({
    mutationFn: () => trainingApi.discoverModels(projectId, outputDir),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["models", projectId] });
      setOpen(false);
    },
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button size="sm" variant="outline" className="font-mono border-[var(--color-neon-cyan)]/30 text-[var(--color-neon-cyan)]">
          发现模型
        </Button>
      </DialogTrigger>
      <DialogContent className="glass max-w-sm">
        <DialogHeader>
          <DialogTitle className="text-[var(--color-neon-cyan)] font-mono">发现模型</DialogTitle>
          <DialogDescription>扫描输出目录中的模型检查点</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-2">
          <div className="space-y-2">
            <UILabel className="text-xs">训练输出目录</UILabel>
            <Input
              value={outputDir}
              onChange={(e) => setOutputDir(e.target.value)}
              placeholder="/path/to/outputs/experiment_name"
              className="font-mono text-sm"
            />
          </div>
          {mutation.isError && (
            <p className="text-destructive text-xs">扫描失败: {(mutation.error as Error).message}</p>
          )}
          {mutation.isSuccess && (
            <p className="text-[var(--color-neon-green)] text-xs font-mono">
              发现 {(mutation.data as any)?.discovered || 0} 个检查点
            </p>
          )}
        </div>
        <DialogFooter>
          <Button variant="outline" size="sm" onClick={() => setOpen(false)}>取消</Button>
          <Button
            size="sm" onClick={() => mutation.mutate()} disabled={!outputDir || mutation.isPending}
            className="bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)]/80 font-mono"
          >
            {mutation.isPending ? "扫描中..." : "开始扫描"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
