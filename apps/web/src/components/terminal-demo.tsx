"use client";

import { useEffect, useState, useRef } from "react";
import { motion } from "motion/react";

const logs = [
  "> INITIALIZING GCF KERNEL...",
  "> LOADING DATASET: IMAGENET-1K [==========] 100%",
  "> ARCHITECTURE: RESNET-50-V2",
  "> OPTIMIZER: ADAMW (LR=0.001)",
  "> STARTING TRAINING EPOCH 1/100...",
  "  [BATCH 001] LOSS: 2.4512 | ACC: 12.5%",
  "  [BATCH 050] LOSS: 1.8923 | ACC: 34.2%",
  "  [BATCH 100] LOSS: 1.4501 | ACC: 56.8%",
  "> DETECTING ANOMALIES...",
  "> ACTIVE LEARNING STRATEGY: ENTROPY_SAMPLING",
  "> QUERYING UNLABELED POOL...",
  "> 150 SAMPLES SELECTED FOR ANNOTATION",
  "> WAITING FOR HUMAN FEEDBACK...",
];

export function TerminalDemo() {
  const [lines, setLines] = useState<string[]>([]);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let currentIndex = 0;
    const interval = setInterval(() => {
      if (currentIndex < logs.length) {
        setLines((prev) => [...prev, logs[currentIndex]]);
        currentIndex++;
      } else if (currentIndex === logs.length) {
        // Only schedule reset once when we reach the end
        currentIndex++; // Increment to prevent multiple timeouts
        setTimeout(() => {
          setLines([]);
          currentIndex = 0;
        }, 3000);
      }
    }, 600);

    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [lines]);

  return (
    <div className="w-full max-w-2xl mx-auto rounded-lg overflow-hidden border border-[var(--color-border)] bg-[#05050a] shadow-[0_0_30px_-5px_rgba(0,240,255,0.15)] relative group">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-2 bg-[var(--color-secondary)] border-b border-[var(--color-border)]">
        <div className="flex gap-2">
          <div className="w-3 h-3 rounded-full bg-red-500/50" />
          <div className="w-3 h-3 rounded-full bg-yellow-500/50" />
          <div className="w-3 h-3 rounded-full bg-green-500/50" />
        </div>
        <div className="text-xs font-mono text-muted-foreground">gcf-cli — v2.0.4</div>
      </div>

      {/* Terminal Content */}
      <div 
        ref={scrollRef}
        className="h-64 p-4 font-mono text-sm overflow-y-auto scrollbar-hide"
      >
        {lines.map((line, i) => (
          <motion.div
            key={i}
            initial={{ opacity: 0, x: -10 }}
            animate={{ opacity: 1, x: 0 }}
            className={`${
              line?.startsWith(">") 
                ? "text-[var(--color-neon-cyan)]" 
                : "text-muted-foreground"
            }`}
          >
            {line}
          </motion.div>
        ))}
        <motion.div
          animate={{ opacity: [0, 1, 0] }}
          transition={{ repeat: Infinity, duration: 0.8 }}
          className="inline-block w-2 h-4 bg-[var(--color-neon-cyan)] ml-1 align-middle"
        />
      </div>

      {/* Scanline overlay */}
      <div className="absolute inset-0 pointer-events-none bg-[linear-gradient(rgba(18,16,16,0)_50%,rgba(0,0,0,0.25)_50%),linear-gradient(90deg,rgba(255,0,0,0.06),rgba(0,255,0,0.02),rgba(0,0,255,0.06))] z-10 bg-[length:100%_2px,3px_100%] opacity-20" />
    </div>
  );
}
