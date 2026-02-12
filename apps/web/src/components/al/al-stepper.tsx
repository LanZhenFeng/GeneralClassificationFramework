"use client";

import { useEffect, useRef, useState } from "react";
import { motion, AnimatePresence } from "motion/react";
import { Check, RotateCcw, Zap, Lock } from "lucide-react";
import type { ALStatusData } from "@/lib/api";
import { cn } from "@/lib/utils";

const STEPS = [
  { key: "import_data", num: 1, label: "导入数据", desc: "导入图像到项目", phase: "setup" as const },
  { key: "build_test", num: 2, label: "测试集", desc: "采样并标注测试集", phase: "setup" as const },
  { key: "build_train", num: 3, label: "训练集", desc: "采样并标注训练集", phase: "loop" as const },
  { key: "train", num: 4, label: "训练模型", desc: "配置并训练分类模型", phase: "loop" as const },
  { key: "evaluate", num: 5, label: "推理评估", desc: "推理 + 指标分析", phase: "loop" as const },
  { key: "decide", num: 6, label: "分析决策", desc: "精炼或扩展", phase: "loop" as const },
] as const;

const FORCED_FIRST_TIME = new Set([1, 2, 3, 4]);

type StepState = "completed" | "current" | "needs-redo" | "pending" | "locked" | "actioned";

interface ALStepperProps {
  status: ALStatusData;
  currentStep: number;
  onStepClick: (step: number) => void;
}

function getStepState(
  step: (typeof STEPS)[number],
  status: ALStatusData,
  currentStep: number,
): StepState {
  const isFirstIteration = status.current_iteration === 0;
  const stepData = status.steps[step.key as keyof typeof status.steps];
  const backendStep = status.current_step ?? 1;

  // Locked?
  if (isFirstIteration && FORCED_FIRST_TIME.has(step.num) && step.num > backendStep) {
    return "locked";
  }

  // Is this the current active step?
  if (currentStep === step.num) return "current";

  // Setup steps (1-2): use cumulative completed
  if (step.phase === "setup") {
    return stepData.completed ? "completed" : "pending";
  }

  // Decision step (6): special handling
  if (step.num === 6) {
    // If we've moved past step 6 (looped back), and queues exist
    if (status.active_queues.length > 0 && currentStep < 6) return "actioned";
    if (currentStep > 6) return "actioned"; // shouldn't happen but safe
    return "pending";
  }

  // Loop steps (3-5): use current_step position within this cycle
  if (currentStep > step.num) {
    // Current step is past this step in this cycle
    return "completed";
  }

  // Previously completed but current_step hasn't passed it yet in this cycle
  if (stepData.completed && currentStep < step.num) {
    // If we're in a later iteration OR queues exist (meaning we looped back)
    if (status.current_iteration > 0 || status.active_queues.length > 0) {
      return "needs-redo";
    }
  }

  return "pending";
}

// Step node colors per state
const stateStyles: Record<StepState, {
  border: string; bg: string; text: string; shadow: string; icon: "check" | "redo" | "zap" | "lock" | "num";
}> = {
  completed: {
    border: "border-[var(--color-neon-green)]",
    bg: "bg-[var(--color-neon-green)]/10",
    text: "text-[var(--color-neon-green)]",
    shadow: "shadow-[0_0_12px_rgba(57,255,20,0.25)]",
    icon: "check",
  },
  current: {
    border: "border-[var(--color-neon-cyan)]",
    bg: "bg-[var(--color-neon-cyan)]/15",
    text: "text-[var(--color-neon-cyan)]",
    shadow: "shadow-[0_0_20px_rgba(0,240,255,0.35)]",
    icon: "num",
  },
  "needs-redo": {
    border: "border-[var(--color-neon-yellow)]/60",
    bg: "bg-[var(--color-neon-yellow)]/5",
    text: "text-[var(--color-neon-yellow)]",
    shadow: "shadow-[0_0_8px_rgba(240,255,0,0.15)]",
    icon: "redo",
  },
  pending: {
    border: "border-border",
    bg: "bg-card",
    text: "text-muted-foreground",
    shadow: "",
    icon: "num",
  },
  locked: {
    border: "border-muted",
    bg: "bg-muted/20",
    text: "text-muted-foreground/50",
    shadow: "",
    icon: "lock",
  },
  actioned: {
    border: "border-[var(--color-neon-magenta)]/60",
    bg: "bg-[var(--color-neon-magenta)]/10",
    text: "text-[var(--color-neon-magenta)]",
    shadow: "shadow-[0_0_12px_rgba(255,0,255,0.2)]",
    icon: "zap",
  },
};

function StepIcon({ state, num }: { state: StepState; num: number }) {
  const style = stateStyles[state];
  switch (style.icon) {
    case "check":
      return <Check className="w-4 h-4" strokeWidth={3} />;
    case "redo":
      return <RotateCcw className="w-3.5 h-3.5" strokeWidth={2.5} />;
    case "zap":
      return <Zap className="w-4 h-4" strokeWidth={2.5} />;
    case "lock":
      return <Lock className="w-3.5 h-3.5" />;
    default:
      return <span className="text-sm font-bold">{num}</span>;
  }
}

export function ALStepper({ status, currentStep, onStepClick }: ALStepperProps) {
  const isFirstIteration = status.current_iteration === 0;
  const showLoop = currentStep >= 4 || status.current_iteration > 0 || status.active_queues.length > 0;

  const containerRef = useRef<HTMLDivElement>(null);
  const [nodePositions, setNodePositions] = useState<{ x: number; y: number }[]>([]);
  const nodeRefs = useRef<(HTMLButtonElement | null)[]>([]);

  // Measure node center positions for SVG traces
  useEffect(() => {
    if (!containerRef.current) return;
    const update = () => {
      const containerRect = containerRef.current!.getBoundingClientRect();
      const positions = nodeRefs.current.map((el) => {
        if (!el) return { x: 0, y: 0 };
        const rect = el.getBoundingClientRect();
        return {
          x: rect.left - containerRect.left + rect.width / 2,
          y: rect.top - containerRect.top + rect.height / 2,
        };
      });
      setNodePositions(positions);
    };
    update();
    const observer = new ResizeObserver(update);
    observer.observe(containerRef.current);
    return () => observer.disconnect();
  }, []);

  const step3Pos = nodePositions[2]; // index 2 = step 3
  const step6Pos = nodePositions[5]; // index 5 = step 6
  const hasPositions = step3Pos && step6Pos && step3Pos.x > 0;

  // Orthogonal path: Step 6 → down → left → up → Step 3
  // Pure straight lines with minimal corner radius
  const buildOrthogonalPath = (yOffset: number) => {
    if (!hasPositions) return "";
    const x1 = step6Pos.x;
    const x2 = step3Pos.x;
    const topY = step6Pos.y + 24; // Start below node 6
    const endY = step3Pos.y + 24;   // End below node 3
    
    const horizontalY = topY + 30 + yOffset; // Horizontal line Y position
    const r = 8; // Corner radius

    // Path:
    // 1. Move to start
    // 2. Line down to turn start
    // 3. Arc to horizontal
    // 4. Line left to turn start
    // 5. Arc to up
    // 6. Line up to end
    
    return [
      `M ${x1} ${topY}`,
      `L ${x1} ${horizontalY - r}`,
      `Q ${x1} ${horizontalY} ${x1 - r} ${horizontalY}`,
      `L ${x2 + r} ${horizontalY}`,
      `Q ${x2} ${horizontalY} ${x2} ${horizontalY - r}`,
      `L ${x2} ${endY}`
    ].join(" ");
  };

  const refineTracePath = buildOrthogonalPath(0);
  const expandTracePath = buildOrthogonalPath(14); // 14px gap

  return (
    <div ref={containerRef} className="w-full relative select-none pt-2">
      {/* Iteration Badge - Always visible */}
      <div className="absolute -top-2 right-0 z-20">
        <div className="flex items-center gap-1.5 px-2.5 py-1 rounded-md border border-[var(--color-neon-yellow)]/30 bg-[var(--color-neon-yellow)]/5">
          <RotateCcw className="w-3 h-3 text-[var(--color-neon-yellow)]" />
          <span className="text-[11px] font-mono font-bold text-[var(--color-neon-yellow)]">
            迭代 #{status.current_iteration}
          </span>
        </div>
      </div>

      {/* Step Nodes Row */}
      <div className="relative flex items-start justify-between px-2 mt-6">
        {/* Connection Trace (horizontal) */}
        <svg className="absolute top-5 left-0 w-full h-2 pointer-events-none z-0 overflow-visible">
          {nodePositions.length >= 6 && nodePositions[0].x > 0 && (
            <>
              {/* Background trace */}
              <line
                x1={nodePositions[0].x}
                y1={5}
                x2={nodePositions[5].x}
                y2={5}
                stroke="var(--border)"
                strokeWidth={2}
                strokeLinecap="round"
              />
              {/* Active progress trace */}
              <motion.line
                x1={nodePositions[0].x}
                y1={5}
                x2={nodePositions[Math.min(currentStep - 1, 5)].x}
                y2={5}
                stroke="var(--color-neon-cyan)"
                strokeWidth={2}
                strokeLinecap="round"
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ duration: 0.6, ease: "easeInOut" }}
              />
              {/* Phase divider (between step 2 and 3) - subtle visual separation */}
              {nodePositions[1].x > 0 && nodePositions[2].x > 0 && (
                <line
                  x1={(nodePositions[1].x + nodePositions[2].x) / 2}
                  y1={-4}
                  x2={(nodePositions[1].x + nodePositions[2].x) / 2}
                  y2={14}
                  stroke="var(--border)"
                  strokeWidth={1}
                  strokeDasharray="2 3"
                  opacity={0.5}
                />
              )}
            </>
          )}
        </svg>

        {STEPS.map((step, index) => {
          const state = getStepState(step, status, currentStep);
          const style = stateStyles[state];
          const isAccessible = state !== "locked";
          const isDecision = step.num === 6;

          return (
            <div key={step.key} className="flex-1 flex flex-col items-center relative z-10">
              <motion.button
                ref={(el) => { nodeRefs.current[index] = el; }}
                onClick={() => isAccessible && onStepClick(step.num)}
                disabled={!isAccessible}
                className={cn(
                  "w-11 h-11 flex items-center justify-center font-mono relative z-20",
                  "border-2 backdrop-blur-sm transition-all duration-300",
                  isDecision ? "rounded-lg rotate-45" : "rounded-full",
                  style.border, style.bg, style.text, style.shadow,
                  isAccessible && "cursor-pointer",
                )}
                whileHover={isAccessible ? { scale: 1.12 } : {}}
                whileTap={isAccessible ? { scale: 0.94 } : {}}
              >
                <span className={isDecision ? "-rotate-45" : ""}>
                  <StepIcon state={state} num={step.num} />
                </span>

                {/* Active pulse */}
                {state === "current" && (
                  <span className={cn(
                    "absolute inset-0 border border-[var(--color-neon-cyan)]/50 animate-ping",
                    isDecision ? "rounded-lg" : "rounded-full",
                  )} />
                )}

                {/* Needs-redo pulse (slower) */}
                {state === "needs-redo" && (
                  <motion.span
                    className={cn(
                      "absolute inset-0 border border-[var(--color-neon-yellow)]/40",
                      isDecision ? "rounded-lg" : "rounded-full",
                    )}
                    animate={{ opacity: [0.2, 0.6, 0.2] }}
                    transition={{ duration: 2, repeat: Infinity }}
                  />
                )}
              </motion.button>

              {/* Label */}
              <div className="mt-2.5 text-center">
                <p className={cn(
                  "text-[11px] font-mono font-semibold transition-colors",
                  state === "current" ? "text-[var(--color-neon-cyan)]"
                    : state === "completed" ? "text-[var(--color-neon-green)]"
                    : state === "needs-redo" ? "text-[var(--color-neon-yellow)]"
                    : state === "actioned" ? "text-[var(--color-neon-magenta)]"
                    : "text-muted-foreground"
                )}>
                  {step.label}
                </p>
                {state === "needs-redo" && (
                  <p className="text-[9px] text-[var(--color-neon-yellow)]/70 font-mono mt-0.5">
                    待重做
                  </p>
                )}
              </div>
            </div>
          );
        })}
      </div>

      {/* Feedback Loop Lines (Clean Orthogonal) */}
      <AnimatePresence>
        {showLoop && hasPositions && (
          <motion.div
            className="absolute top-0 left-0 w-full h-full pointer-events-none z-0"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.4 }}
          >
            <svg className="w-full h-full overflow-visible">
              <defs>
                {/* Arrowheads */}
                <marker id="arrow-refine" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
                  <path d="M0,0 L0,6 L8,3 z" fill="var(--color-neon-yellow)" opacity="0.7" />
                </marker>
                <marker id="arrow-expand" markerWidth="8" markerHeight="6" refX="7" refY="3" orient="auto">
                  <path d="M0,0 L0,6 L8,3 z" fill="var(--color-neon-magenta)" opacity="0.7" />
                </marker>
              </defs>

              {/* Refine trace (yellow) */}
              <g>
                <path
                  d={refineTracePath}
                  fill="none"
                  stroke="var(--color-neon-yellow)"
                  strokeWidth={1.5}
                  strokeDasharray="4 4"
                  opacity={0.6}
                  markerEnd="url(#arrow-refine)"
                  className="animate-[dash_30s_linear_infinite]"
                />
              </g>
              {/* Refine label */}
              {(() => {
                const midX = (step3Pos.x + step6Pos.x) / 2;
                const labelY = step6Pos.y + 24 + 30 - 4; // Center of horizontal line
                return (
                  <text
                    x={midX}
                    y={labelY}
                    textAnchor="middle"
                    fill="var(--color-neon-yellow)"
                    fontSize="9"
                    fontFamily="monospace"
                    opacity={0.8}
                    className="bg-background"
                  >
                    精炼 Refine
                  </text>
                );
              })()}

              {/* Expand trace (magenta) */}
              <g>
                <path
                  d={expandTracePath}
                  fill="none"
                  stroke="var(--color-neon-magenta)"
                  strokeWidth={1.5}
                  strokeDasharray="4 4"
                  opacity={0.5}
                  markerEnd="url(#arrow-expand)"
                  className="animate-[dash_40s_linear_infinite]"
                />
              </g>
              {/* Expand label */}
              {(() => {
                const midX = (step3Pos.x + step6Pos.x) / 2;
                const labelY = step6Pos.y + 24 + 30 + 14 + 10; // Center of lower horizontal line
                return (
                  <text
                    x={midX}
                    y={labelY}
                    textAnchor="middle"
                    fill="var(--color-neon-magenta)"
                    fontSize="9"
                    fontFamily="monospace"
                    opacity={0.7}
                  >
                    扩展 Expand
                  </text>
                );
              })()}
            </svg>
          </motion.div>
        )}
      </AnimatePresence>

      <style jsx global>{`
        @keyframes dash {
          to { stroke-dashoffset: -100; }
        }
      `}</style>

      {/* Bottom: Current Step Description + Loop Space */}
      <div className={cn("text-center", showLoop && hasPositions ? "mt-24" : "mt-8")}>
        <p className="text-xs text-muted-foreground font-mono">
          {STEPS[currentStep - 1]?.desc}
        </p>
      </div>

      {/* Legend (compact) */}
      <div className="flex items-center justify-center gap-4 mt-3 text-[9px] font-mono text-muted-foreground/60">
        <span className="flex items-center gap-1">
          <span className="w-2 h-2 rounded-full bg-[var(--color-neon-green)]" /> 已完成
        </span>
        <span className="flex items-center gap-1">
          <span className="w-2 h-2 rounded-full bg-[var(--color-neon-cyan)]" /> 当前
        </span>
        <span className="flex items-center gap-1">
          <span className="w-2 h-2 rounded-full bg-[var(--color-neon-yellow)]" /> 待重做
        </span>
        {showLoop && (
          <>
            <span className="flex items-center gap-1">
              <span className="w-2 h-2 rounded-full bg-[var(--color-neon-magenta)]" /> 已决策
            </span>
          </>
        )}
      </div>
    </div>
  );
}

export { STEPS };
