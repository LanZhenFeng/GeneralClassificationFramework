"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { Button } from "@/components/ui/button";
import { NavBar } from "@/components/nav-bar";
import { CyberLogo } from "@/components/cyber-logo";

export default function HomePage() {
  return (
    <>
      <NavBar />
      <main className="flex items-center justify-center min-h-[calc(100vh-3.5rem)]">
        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5 }}
          className="text-center space-y-6"
        >
          <CyberLogo size="lg" />
          <h1 className="text-lg font-mono text-muted-foreground tracking-wide">
            通用图像分类框架
          </h1>
          <p className="text-sm text-muted-foreground/70 max-w-md mx-auto leading-relaxed">
            数据管理 · 智能标注 · 模型训练 · 主动学习
          </p>
          <div className="flex gap-3 justify-center pt-2">
            <Link href="/projects">
              <Button className="bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)]/80 font-mono">
                进入项目
              </Button>
            </Link>
            <Link href="/projects?new=true">
              <Button variant="outline" className="border-[var(--color-neon-magenta)]/30 text-[var(--color-neon-magenta)] hover:text-[var(--color-neon-magenta)] hover:bg-[var(--color-neon-magenta)]/10 font-mono">
                新建项目
              </Button>
            </Link>
          </div>
        </motion.div>
      </main>
    </>
  );
}
