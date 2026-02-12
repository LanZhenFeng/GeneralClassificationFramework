"use client";

import { useCallback, useMemo } from "react";
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  Position,
  MarkerType,
  type Node,
  type Edge,
  Handle,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { Badge } from "@/components/ui/badge";
import type { LineageDAG } from "@/lib/api";

/* ============================================================
 * Custom Node Components
 * ============================================================ */

const NODE_COLORS: Record<string, { bg: string; border: string; text: string }> = {
  dataset:          { bg: "#0e2a3a", border: "#00f0ff", text: "#00f0ff" },
  snapshot:         { bg: "#2a2a0e", border: "#ffb800", text: "#ffb800" },
  experiment:       { bg: "#2a0e2a", border: "#ff2d75", text: "#ff2d75" },
  checkpoint:       { bg: "#0e2a0e", border: "#39ff14", text: "#39ff14" },
  registered_model: { bg: "#2a2a0e", border: "#facc15", text: "#facc15" },
};

const TYPE_LABELS: Record<string, string> = {
  dataset: "数据集",
  snapshot: "快照",
  experiment: "实验",
  checkpoint: "模型",
  registered_model: "注册模型",
};

function DatasetNode({ data }: { data: Record<string, unknown> }) {
  const colors = NODE_COLORS.dataset;
  return (
    <div
      className="rounded-lg px-3 py-2 min-w-[140px] border-2 shadow-lg"
      style={{ backgroundColor: colors.bg, borderColor: colors.border }}
    >
      <Handle type="target" position={Position.Top} className="!bg-[#00f0ff] !w-2 !h-2" />
      <div className="flex items-center gap-1.5 mb-1">
        <span className="text-[9px] font-mono uppercase tracking-wider" style={{ color: colors.text }}>
          数据集
        </span>
        {data.dataset_type && (
          <Badge variant="outline" className="text-[8px] px-1 py-0 border-[#00f0ff]/30 text-[#00f0ff]">
            {data.dataset_type as string}
          </Badge>
        )}
      </div>
      <p className="text-xs font-mono font-bold text-white truncate max-w-[160px]">
        {data.label as string}
      </p>
      {data.version != null && (
        <p className="text-[9px] font-mono text-white/50">v{data.version as number}</p>
      )}
      <Handle type="source" position={Position.Bottom} className="!bg-[#00f0ff] !w-2 !h-2" />
    </div>
  );
}

function SnapshotNode({ data }: { data: Record<string, unknown> }) {
  const colors = NODE_COLORS.snapshot;
  return (
    <div
      className="rounded-lg px-3 py-2 min-w-[120px] border-2 shadow-lg"
      style={{ backgroundColor: colors.bg, borderColor: colors.border }}
    >
      <Handle type="target" position={Position.Top} className="!bg-[#ffb800] !w-2 !h-2" />
      <span className="text-[9px] font-mono uppercase tracking-wider" style={{ color: colors.text }}>
        快照
      </span>
      <p className="text-xs font-mono font-bold text-white truncate max-w-[140px]">
        {data.label as string}
      </p>
      <div className="flex gap-2 text-[9px] font-mono text-white/50 mt-0.5">
        {data.total_images != null && <span>{data.total_images as number} 张</span>}
        {(data.train_count as number) > 0 && (
          <span>T:{data.train_count as number} V:{data.val_count as number}</span>
        )}
      </div>
      <Handle type="source" position={Position.Bottom} className="!bg-[#ffb800] !w-2 !h-2" />
    </div>
  );
}

function ExperimentNode({ data }: { data: Record<string, unknown> }) {
  const colors = NODE_COLORS.experiment;
  const status = data.status as string;
  const statusColor =
    status === "completed" ? "#39ff14" :
    status === "failed" ? "#ef4444" :
    status === "running" ? "#00f0ff" : "#888";

  return (
    <div
      className="rounded-lg px-3 py-2 min-w-[140px] border-2 shadow-lg"
      style={{ backgroundColor: colors.bg, borderColor: colors.border }}
    >
      <Handle type="target" position={Position.Top} className="!bg-[#ff2d75] !w-2 !h-2" />
      <div className="flex items-center gap-1.5 mb-1">
        <span className="text-[9px] font-mono uppercase tracking-wider" style={{ color: colors.text }}>
          实验
        </span>
        <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: statusColor }} />
      </div>
      <p className="text-xs font-mono font-bold text-white truncate max-w-[160px]">
        {data.label as string}
      </p>
      {data.backbone && (
        <p className="text-[9px] font-mono text-white/50">{data.backbone as string}</p>
      )}
      <Handle type="source" position={Position.Bottom} className="!bg-[#ff2d75] !w-2 !h-2" />
    </div>
  );
}

function CheckpointNode({ data }: { data: Record<string, unknown> }) {
  const colors = NODE_COLORS.checkpoint;
  const lifecycle = data.lifecycle_stage as string;

  return (
    <div
      className="rounded-lg px-3 py-2 min-w-[120px] border-2 shadow-lg"
      style={{ backgroundColor: colors.bg, borderColor: colors.border }}
    >
      <Handle type="target" position={Position.Top} className="!bg-[#39ff14] !w-2 !h-2" />
      <div className="flex items-center gap-1.5 mb-1">
        <span className="text-[9px] font-mono uppercase tracking-wider" style={{ color: colors.text }}>
          模型
        </span>
        {lifecycle && lifecycle !== "discovered" && (
          <Badge variant="outline" className={`text-[8px] px-1 py-0 ${
            lifecycle === "champion" ? "border-yellow-400/30 text-yellow-400" :
            lifecycle === "registered" ? "border-[#00f0ff]/30 text-[#00f0ff]" :
            "border-white/20 text-white/50"
          }`}>
            {lifecycle}
          </Badge>
        )}
      </div>
      <p className="text-xs font-mono font-bold text-white truncate max-w-[140px]">
        {data.label as string}
      </p>
      {data.checkpoint_type && (
        <p className="text-[9px] font-mono text-white/50">{data.checkpoint_type as string}</p>
      )}
      <Handle type="source" position={Position.Bottom} className="!bg-[#39ff14] !w-2 !h-2" />
    </div>
  );
}

function RegisteredModelNode({ data }: { data: Record<string, unknown> }) {
  const colors = NODE_COLORS.registered_model;
  return (
    <div
      className="rounded-lg px-3 py-2 min-w-[130px] border-2 shadow-lg"
      style={{ backgroundColor: colors.bg, borderColor: colors.border }}
    >
      <Handle type="target" position={Position.Top} className="!bg-[#facc15] !w-2 !h-2" />
      <span className="text-[9px] font-mono uppercase tracking-wider" style={{ color: colors.text }}>
        注册模型
      </span>
      <p className="text-xs font-mono font-bold text-white truncate max-w-[140px]">
        {data.label as string}
      </p>
      {data.champion_version_id && (
        <p className="text-[9px] font-mono text-yellow-400/70">★ has champion</p>
      )}
      <Handle type="source" position={Position.Bottom} className="!bg-[#facc15] !w-2 !h-2" />
    </div>
  );
}

const nodeTypes = {
  dataset: DatasetNode,
  snapshot: SnapshotNode,
  experiment: ExperimentNode,
  checkpoint: CheckpointNode,
  registered_model: RegisteredModelNode,
};

/* ============================================================
 * Layout: Simple layered layout (top → bottom by type)
 * ============================================================ */

const LAYER_ORDER = ["dataset", "snapshot", "experiment", "checkpoint", "registered_model"];
const LAYER_Y: Record<string, number> = {
  dataset: 0,
  snapshot: 160,
  experiment: 320,
  checkpoint: 480,
  registered_model: 640,
};

function buildFlowData(dag: LineageDAG): { nodes: Node[]; edges: Edge[] } {
  // Group nodes by type, then assign x positions within each layer
  const byType: Record<string, typeof dag.nodes> = {};
  for (const n of dag.nodes) {
    if (!byType[n.type]) byType[n.type] = [];
    byType[n.type].push(n);
  }

  const flowNodes: Node[] = [];
  for (const type of LAYER_ORDER) {
    const group = byType[type] ?? [];
    const totalWidth = group.length * 200;
    const startX = -totalWidth / 2;
    group.forEach((n, i) => {
      flowNodes.push({
        id: n.id,
        type: n.type,
        position: { x: startX + i * 200, y: LAYER_Y[type] ?? 0 },
        data: { ...n },
      });
    });
  }

  const EDGE_COLORS: Record<string, string> = {
    snapshot_of: "#ffb800",
    trained_on: "#ff2d75",
    tested_on: "#ff2d75",
    snapshot_used: "#ffb800",
    produced: "#39ff14",
    registered_as: "#facc15",
    parent: "#00f0ff",
  };

  const flowEdges: Edge[] = dag.edges.map((e, i) => ({
    id: `e-${i}`,
    source: e.source,
    target: e.target,
    type: "smoothstep",
    animated: e.type === "snapshot_used" || e.type === "trained_on",
    style: { stroke: EDGE_COLORS[e.type] ?? "#555", strokeWidth: 1.5 },
    markerEnd: { type: MarkerType.ArrowClosed, color: EDGE_COLORS[e.type] ?? "#555", width: 12, height: 12 },
    label: e.type === "tested_on" ? "测试" : e.type === "trained_on" ? "训练" : undefined,
    labelStyle: { fill: "#999", fontSize: 9, fontFamily: "monospace" },
  }));

  return { nodes: flowNodes, edges: flowEdges };
}

/* ============================================================
 * Main Component
 * ============================================================ */

export function LineageDagView({ dag }: { dag: LineageDAG }) {
  const { nodes: initialNodes, edges: initialEdges } = useMemo(
    () => buildFlowData(dag),
    [dag],
  );

  const [nodes, , onNodesChange] = useNodesState(initialNodes);
  const [edges, , onEdgesChange] = useEdgesState(initialEdges);

  if (dag.nodes.length === 0) {
    return (
      <div className="flex items-center justify-center h-full text-muted-foreground font-mono text-sm">
        暂无谱系数据 — 完成数据导入和训练后将自动生成
      </div>
    );
  }

  return (
    <div className="w-full h-full bg-background rounded-lg border border-border overflow-hidden">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        nodeTypes={nodeTypes}
        fitView
        fitViewOptions={{ padding: 0.3 }}
        minZoom={0.2}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
        className="!bg-background"
      >
        <Background color="#333" gap={20} size={1} />
        <Controls
          className="!bg-card !border-border !rounded-lg !shadow-lg [&>button]:!bg-card [&>button]:!border-border [&>button]:!text-foreground [&>button:hover]:!bg-secondary"
        />
        <MiniMap
          className="!bg-card !border-border !rounded-lg"
          nodeColor={(node) => NODE_COLORS[node.type ?? "dataset"]?.border ?? "#555"}
          maskColor="rgba(0,0,0,0.6)"
        />
      </ReactFlow>

      {/* Legend */}
      <div className="absolute bottom-3 left-3 flex flex-wrap gap-2 p-2 bg-card/80 backdrop-blur rounded-lg border border-border">
        {LAYER_ORDER.map((type) => (
          <div key={type} className="flex items-center gap-1">
            <span
              className="w-2.5 h-2.5 rounded-sm"
              style={{ backgroundColor: NODE_COLORS[type].border }}
            />
            <span className="text-[9px] font-mono text-muted-foreground">
              {TYPE_LABELS[type]}
            </span>
          </div>
        ))}
      </div>
    </div>
  );
}
