import { Activity, Database, Brain, Zap, Layers, Lock } from "lucide-react";
import { motion } from "motion/react";

const features = [
  {
    icon: Database,
    title: "智能数据管理",
    description: "支持海量图像数据的版本控制、去重与自动预处理。",
    color: "var(--color-neon-cyan)",
  },
  {
    icon: Brain,
    title: "主动学习引擎",
    description: "基于熵采样与核心集算法，减少 80% 的标注工作量。",
    color: "var(--color-neon-magenta)",
  },
  {
    icon: Zap,
    title: "即时模型训练",
    description: "集成分类器微调，支持 ResNet, ViT, EfficientNet 等主流架构。",
    color: "var(--color-neon-yellow)",
  },
  {
    icon: Layers,
    title: "多模态支持",
    description: "不仅仅是图像，未来支持文本、音频的联合分类任务。",
    color: "var(--color-neon-green)",
  },
  {
    icon: Activity,
    title: "实时监控看板",
    description: "训练指标、推理延迟、GPU 利用率的全方位可视化。",
    color: "var(--color-neon-blue)",
  },
  {
    icon: Lock,
    title: "企业级安全",
    description: "基于角色的访问控制 (RBAC) 与本地化部署支持。",
    color: "var(--color-neon-orange)",
  },
];

export function FeatureGrid() {
  return (
    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6 max-w-6xl mx-auto px-4">
      {features.map((feature, index) => (
        <div
          key={index}
          className="group relative p-6 rounded-xl border border-[var(--color-border)] bg-[var(--color-card)]/50 hover:bg-[var(--color-card)] transition-all duration-300 overflow-hidden"
        >
          {/* Hover Glow Effect */}
          <div 
            className="absolute inset-0 opacity-0 group-hover:opacity-100 transition-opacity duration-500 pointer-events-none"
            style={{
              background: `radial-gradient(circle at center, ${feature.color}15 0%, transparent 70%)`
            }}
          />
          
          <div className="relative z-10">
            <div 
              className="w-12 h-12 rounded-lg flex items-center justify-center mb-4 border border-[var(--color-border)] bg-black/50 group-hover:scale-110 transition-transform duration-300"
              style={{ color: feature.color }}
            >
              <feature.icon className="w-6 h-6" />
            </div>
            
            <h3 className="text-lg font-bold mb-2 text-foreground group-hover:text-[var(--color-primary)] transition-colors">
              {feature.title}
            </h3>
            
            <p className="text-sm text-muted-foreground leading-relaxed">
              {feature.description}
            </p>
          </div>

          {/* Corner Accents */}
          <div className="absolute top-0 right-0 p-2 opacity-0 group-hover:opacity-100 transition-opacity duration-300">
            <div className="w-2 h-2 bg-[var(--color-primary)] rounded-full shadow-[0_0_10px_var(--color-primary)]" />
          </div>
        </div>
      ))}
    </div>
  );
}
