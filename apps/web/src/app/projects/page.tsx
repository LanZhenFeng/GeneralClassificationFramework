"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { motion } from "motion/react";
import Link from "next/link";
import { NavBar } from "@/components/nav-bar";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter,
  DialogHeader, DialogTitle, DialogTrigger,
} from "@/components/ui/dialog";
import { projectsApi, type Project } from "@/lib/api";

const taskTypeLabels: Record<string, { label: string; color: string }> = {
  binary: { label: "二分类", color: "var(--color-neon-cyan)" },
  multiclass: { label: "多分类", color: "var(--color-neon-magenta)" },
  multilabel: { label: "多标签", color: "var(--color-neon-blue)" },
};

function NewProjectDialog() {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [taskType, setTaskType] = useState<string>("multiclass");
  const queryClient = useQueryClient();

  const createMutation = useMutation({
    mutationFn: () => projectsApi.create({ name, description, task_type: taskType }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      setOpen(false);
      setName("");
      setDescription("");
    },
  });

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button className="bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)]/80 font-mono">
          + 新建项目
        </Button>
      </DialogTrigger>
      <DialogContent className="glass">
        <DialogHeader>
          <DialogTitle className="text-[var(--color-neon-cyan)] font-mono">新建分类项目</DialogTitle>
          <DialogDescription>创建一个新的图像分类项目</DialogDescription>
        </DialogHeader>
        <div className="space-y-4 py-4">
          <div className="space-y-2">
            <Label>项目名称</Label>
            <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="例：产品缺陷检测" />
          </div>
          <div className="space-y-2">
            <Label>项目描述</Label>
            <Input value={description} onChange={(e) => setDescription(e.target.value)} placeholder="可选" />
          </div>
          <div className="space-y-2">
            <Label>任务类型</Label>
            <div className="flex gap-2">
              {Object.entries(taskTypeLabels).map(([key, { label, color }]) => (
                <button
                  key={key}
                  onClick={() => setTaskType(key)}
                  className={`px-3 py-1.5 rounded text-sm font-mono border transition-all ${
                    taskType === key
                      ? "border-current neon-glow"
                      : "border-border hover:border-muted-foreground"
                  }`}
                  style={taskType === key ? { color, borderColor: color } : {}}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => setOpen(false)}>取消</Button>
          <Button
            onClick={() => createMutation.mutate()}
            disabled={!name || createMutation.isPending}
            className="bg-[var(--color-neon-cyan)] text-black hover:bg-[var(--color-neon-cyan)]/80"
          >
            {createMutation.isPending ? "创建中..." : "创建"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ProjectCard({ project, index }: { project: Project; index: number }) {
  const tt = taskTypeLabels[project.task_type] || taskTypeLabels.multiclass;
  const [showDelete, setShowDelete] = useState(false);
  const queryClient = useQueryClient();

  const deleteMutation = useMutation({
    mutationFn: () => projectsApi.delete(project.id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["projects"] });
      queryClient.invalidateQueries({ queryKey: ["global-stats"] });
      setShowDelete(false);
    },
  });

  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.3, delay: index * 0.05 }}
    >
      <Card className="h-full transition-all duration-300 hover:neon-glow cursor-pointer group relative">
        {/* Delete button (top-right, visible on hover) */}
        <button
          onClick={(e) => { e.preventDefault(); e.stopPropagation(); setShowDelete(true); }}
          className="absolute top-2.5 right-2.5 z-10 w-6 h-6 rounded flex items-center justify-center text-muted-foreground/0 group-hover:text-muted-foreground/50 hover:!text-destructive hover:!bg-destructive/10 transition-all text-xs"
          title="删除项目"
        >
          ✕
        </button>

        <Link href={`/projects/${project.id}`}>
          <CardHeader>
            <div className="flex items-start justify-between pr-6">
              <CardTitle className="text-base group-hover:text-[var(--color-neon-cyan)] transition-colors">
                {project.name}
              </CardTitle>
              <Badge variant="outline" style={{ color: tt.color, borderColor: tt.color }}>
                {tt.label}
              </Badge>
            </div>
            {project.description && (
              <CardDescription className="line-clamp-2">{project.description}</CardDescription>
            )}
          </CardHeader>
          <CardContent>
            <div className="flex gap-4 text-xs text-muted-foreground font-mono">
              <span>{project.image_count || 0} 图像</span>
              <span>{project.label_count || 0} 标签</span>
            </div>
          </CardContent>
        </Link>
      </Card>

      {/* Delete confirmation dialog */}
      <Dialog open={showDelete} onOpenChange={setShowDelete}>
        <DialogContent className="glass max-w-sm">
          <DialogHeader>
            <DialogTitle className="text-destructive font-mono">删除项目</DialogTitle>
            <DialogDescription>
              确定要删除项目「{project.name}」吗？
            </DialogDescription>
          </DialogHeader>
          <div className="py-2 space-y-2">
            <p className="text-xs text-muted-foreground">
              此操作将永久删除该项目及其所有关联数据，包括：
            </p>
            <ul className="text-xs text-muted-foreground list-disc pl-4 space-y-0.5">
              <li>所有导入的图像 ({project.image_count || 0} 张)</li>
              <li>所有标注记录</li>
              <li>所有数据集、训练实验和模型</li>
              <li>所有预测和评估结果</li>
            </ul>
            <p className="text-xs text-[var(--color-neon-yellow)] font-semibold pt-1">
              此操作不可撤销！
            </p>
          </div>

          {deleteMutation.isError && (
            <p className="text-destructive text-xs">
              删除失败: {(deleteMutation.error as Error).message}
            </p>
          )}

          <DialogFooter>
            <Button variant="outline" size="sm" onClick={() => setShowDelete(false)}>
              取消
            </Button>
            <Button
              size="sm"
              variant="destructive"
              onClick={() => deleteMutation.mutate()}
              disabled={deleteMutation.isPending}
            >
              {deleteMutation.isPending ? "删除中..." : "确认删除"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </motion.div>
  );
}

export default function ProjectsPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ["projects"],
    queryFn: () => projectsApi.list(),
  });

  return (
    <>
      <NavBar />
      <main className="container mx-auto px-6 py-8">
        <div className="flex items-center justify-between mb-6">
          <h1 className="text-xl font-mono font-bold text-[var(--color-neon-cyan)]">项目列表</h1>
          <NewProjectDialog />
        </div>

        {isLoading && (
          <div className="text-center py-20 text-muted-foreground font-mono">
            加载中...
          </div>
        )}

        {error && (
          <Card className="p-6 text-center">
            <p className="text-destructive font-mono">加载失败，请确认后端服务已启动</p>
            <p className="text-sm text-muted-foreground mt-2">API: http://localhost:8001</p>
          </Card>
        )}

        {data && data.items.length === 0 && (
          <div className="text-center py-20 space-y-4">
            <p className="text-4xl">📂</p>
            <p className="text-muted-foreground font-mono">暂无项目</p>
            <p className="text-sm text-muted-foreground">点击「新建项目」开始使用</p>
          </div>
        )}

        {data && data.items.length > 0 && (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {data.items.map((project, i) => (
              <ProjectCard key={project.id} project={project} index={i} />
            ))}
          </div>
        )}
      </main>
    </>
  );
}
