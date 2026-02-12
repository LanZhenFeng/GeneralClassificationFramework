"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { ArrowRight, Plus } from "lucide-react";
import { NavBar } from "@/components/nav-bar";
import { CyberLogo } from "@/components/cyber-logo";
import { TerminalDemo } from "@/components/terminal-demo";
import { FeatureGrid } from "@/components/feature-grid";
import { CyberButton } from "@/components/cyber-button";

export default function HomePage() {
  return (
    <>
      <NavBar />
      <main className="min-h-screen pb-20 overflow-x-hidden">
        {/* Hero Section */}
        <section className="relative pt-20 pb-32 flex flex-col items-center justify-center text-center px-4">
          <motion.div
            initial={{ opacity: 0, scale: 0.9 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.8, ease: "easeOut" }}
            className="space-y-8 max-w-4xl mx-auto z-10"
          >
            <div className="mb-8 inline-block">
              <CyberLogo size="lg" />
            </div>
            
            <h1 className="text-4xl md:text-6xl font-bold tracking-tight mb-6">
              <span className="text-transparent bg-clip-text bg-gradient-to-r from-[var(--color-neon-cyan)] via-white to-[var(--color-neon-magenta)]">
                下一代通用图像分类框架
              </span>
            </h1>
            
            <p className="text-lg md:text-xl text-muted-foreground max-w-2xl mx-auto leading-relaxed mb-10">
              融合主动学习与大模型微调，为极客打造的生产级视觉 AI 基础设施。
              <br className="hidden md:block" />
              数据管理 · 智能标注 · 模型训练 · 一站式闭环。
            </p>

            <div className="flex flex-col sm:flex-row gap-4 justify-center items-center">
              <Link href="/projects">
                <CyberButton size="lg" glitch>
                  进入控制台 <ArrowRight className="w-4 h-4" />
                </CyberButton>
              </Link>
              <Link href="/projects?new=true">
                <CyberButton variant="outline" size="lg">
                  <Plus className="w-4 h-4" /> 新建项目
                </CyberButton>
              </Link>
            </div>
          </motion.div>

          {/* Background Ambient Glow */}
          <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[800px] bg-[var(--color-neon-cyan)]/5 rounded-full blur-[120px] -z-10" />
        </section>

        {/* Terminal Demo Section */}
        <section className="px-4 mb-32">
          <motion.div
            initial={{ opacity: 0, y: 40 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.8 }}
          >
            <TerminalDemo />
          </motion.div>
        </section>

        {/* Features Grid */}
        <section className="py-20 bg-black/20 border-t border-[var(--color-border)]">
          <div className="container mx-auto px-4 mb-16 text-center">
            <h2 className="text-3xl font-bold mb-4">核心能力</h2>
            <p className="text-muted-foreground">专为高效率 AI 开发设计的工作流</p>
          </div>
          <FeatureGrid />
        </section>

        {/* Footer */}
        <footer className="py-12 text-center text-sm text-muted-foreground/50 border-t border-[var(--color-border)] mt-20">
          <p>© 2026 General Classification Framework. All systems operational.</p>
        </footer>
      </main>
    </>
  );
}
