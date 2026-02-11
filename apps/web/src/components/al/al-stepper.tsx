"use client";

import { motion } from "motion/react";
import type { ALStatusData } from "@/lib/api";

const STEPS = [
  { key: "import_data", num: 1, label: "导入数据", desc: "导入图像到项目" },
  { key: "build_test", num: 2, label: "测试集", desc: "采样并标注测试集" },
  { key: "build_train", num: 3, label: "训练集", desc: "采样并标注初始训练集" },
  { key: "train", num: 4, label: "训练模型", desc: "配置并训练分类模型" },
  { key: "evaluate", num: 5, label: "推理评估", desc: "推理 + 指标分析" },
  { key: "decide", num: 6, label: "分析决策", desc: "精炼或扩展" },
] as const;

// First iteration: must complete steps sequentially
const FORCED_FIRST_TIME = new Set([1, 2, 3, 4]);

interface ALStepperProps {
  status: ALStatusData;
  currentStep: number;
  onStepClick: (step: number) => void;
}

export function ALStepper({ status, currentStep, onStepClick }: ALStepperProps) {
  const isFirstIteration = status.current_iteration === 0;
  // Show cycle arrows once the user has reached training or beyond (step >= 4),
  // so they can visualize the AL loop even on the first iteration
  const showCycleArrows = currentStep >= 4 || status.current_iteration > 0;

  return (
    <div className="w-full">
      {/* Step circles row */}
      <div className="flex items-center justify-between relative">
        {/* Horizontal connection line */}
        <div className="absolute top-5 left-[calc(8.33%)] right-[calc(8.33%)] h-px bg-border z-0" />

        {STEPS.map((step) => {
          const stepData = status.steps[step.key as keyof typeof status.steps];
          const isCompleted = stepData?.completed ?? false;
          const isCurrent = currentStep === step.num;
          const isLocked =
            isFirstIteration &&
            FORCED_FIRST_TIME.has(step.num) &&
            step.num > (status.current_step ?? 1);
          const isAccessible = !isLocked || !isFirstIteration;

          return (
            <div
              key={step.key}
              className="flex flex-col items-center relative z-10 flex-1"
            >
              <motion.button
                onClick={() => isAccessible && onStepClick(step.num)}
                disabled={!isAccessible}
                className={`
                  w-10 h-10 rounded-full flex items-center justify-center text-sm font-mono
                  border-2 transition-all cursor-pointer
                  ${
                    isCompleted
                      ? "border-[var(--color-neon-green)] bg-[var(--color-neon-green)]/10 text-[var(--color-neon-green)]"
                      : isCurrent
                        ? "border-[var(--color-neon-cyan)] bg-[var(--color-neon-cyan)]/10 text-[var(--color-neon-cyan)]"
                        : isLocked
                          ? "border-muted bg-muted/50 text-muted-foreground cursor-not-allowed opacity-50"
                          : "border-border bg-secondary text-muted-foreground hover:border-muted-foreground"
                  }
                `}
                whileHover={isAccessible ? { scale: 1.1 } : {}}
                whileTap={isAccessible ? { scale: 0.95 } : {}}
              >
                {isCompleted ? "✓" : step.num}
              </motion.button>

              {isCurrent && (
                <motion.div
                  className="absolute -inset-1 rounded-full border border-[var(--color-neon-cyan)]/30"
                  animate={{ opacity: [0.3, 0.8, 0.3] }}
                  transition={{ duration: 2, repeat: Infinity }}
                />
              )}

              <span
                className={`mt-2 text-xs font-mono text-center leading-tight ${
                  isCurrent
                    ? "text-[var(--color-neon-cyan)]"
                    : isCompleted
                      ? "text-[var(--color-neon-green)]"
                      : "text-muted-foreground"
                }`}
              >
                {step.label}
              </span>
            </div>
          );
        })}
      </div>

      {/* Cycle arrows (shown once user reaches training step or later iterations) */}
      {showCycleArrows && (
        <div className="relative w-full h-12 mt-1">
          <svg
            className="absolute inset-0 w-full h-full overflow-visible"
            viewBox="0 0 600 48"
            preserveAspectRatio="none"
            fill="none"
          >
            {/* Refine arc: Step 6 → Step 3 (shorter, higher arc) */}
            <path
              d="M 500 4 C 500 36, 200 36, 200 4"
              stroke="var(--color-neon-yellow)"
              strokeWidth="1.5"
              strokeDasharray="4 3"
              opacity="0.6"
              fill="none"
            />
            <polygon
              points="197,8 203,8 200,2"
              fill="var(--color-neon-yellow)"
              opacity="0.6"
            />
            <text
              x="380"
              y="30"
              textAnchor="middle"
              fontSize="9"
              fontFamily="monospace"
              fill="var(--color-neon-yellow)"
              opacity="0.7"
            >
              精炼重标
            </text>

            {/* Expand arc: Step 6 → Step 3 (longer, deeper arc) */}
            <path
              d="M 500 4 C 500 50, 200 50, 200 4"
              stroke="var(--color-neon-magenta)"
              strokeWidth="1.5"
              strokeDasharray="4 3"
              opacity="0.5"
              fill="none"
            />
            <text
              x="320"
              y="48"
              textAnchor="middle"
              fontSize="9"
              fontFamily="monospace"
              fill="var(--color-neon-magenta)"
              opacity="0.6"
            >
              扩展采样
            </text>
          </svg>
        </div>
      )}

      {/* Current step description */}
      <div className={`${showCycleArrows ? "mt-1" : "mt-4"} text-center`}>
        <p className="text-xs text-muted-foreground font-mono">
          {STEPS[currentStep - 1]?.desc}
          {status.current_iteration > 0 && (
            <span className="ml-2 text-[var(--color-neon-yellow)]">
              迭代 #{status.current_iteration}
            </span>
          )}
        </p>
      </div>
    </div>
  );
}

export { STEPS };
