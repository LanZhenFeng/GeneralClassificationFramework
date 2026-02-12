const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001/api/v1";

class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const url = `${API_BASE}${path}`;
  const res = await fetch(url, {
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
    ...options,
  });

  if (!res.ok) {
    const error = await res.json().catch(() => ({ detail: res.statusText }));
    throw new ApiError(res.status, error.detail || res.statusText);
  }

  if (res.status === 204) return undefined as T;
  return res.json();
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, data?: unknown) =>
    request<T>(path, { method: "POST", body: data ? JSON.stringify(data) : undefined }),
  patch: <T>(path: string, data: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(data) }),
  delete: <T>(path: string) => request<T>(path, { method: "DELETE" }),
};

// Type definitions
export interface Project {
  id: string;
  name: string;
  description: string | null;
  task_type: "binary" | "multiclass" | "multilabel";
  settings: Record<string, unknown>;
  created_at: string;
  updated_at: string;
  label_count: number;
  image_count: number;
}

export interface Label {
  id: string;
  project_id: string;
  name: string;
  color: string;
  sort_order: number;
  is_active: boolean;
}

export interface PaginatedResponse<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

// API functions
export const projectsApi = {
  list: (page = 1, pageSize = 20) =>
    api.get<PaginatedResponse<Project>>(`/projects/?page=${page}&page_size=${pageSize}`),
  get: (id: string) => api.get<Project>(`/projects/${id}`),
  create: (data: { name: string; description?: string; task_type: string }) =>
    api.post<Project>("/projects/", data),
  update: (id: string, data: Partial<Project>) =>
    api.patch<Project>(`/projects/${id}`, data),
  delete: (id: string) => api.delete(`/projects/${id}`),

  // Labels
  listLabels: (projectId: string) =>
    api.get<Label[]>(`/projects/${projectId}/labels`),
  createLabel: (projectId: string, data: { name: string; color?: string }) =>
    api.post<Label>(`/projects/${projectId}/labels`, data),
  updateLabel: (projectId: string, labelId: string, data: Partial<Label>) =>
    api.patch<Label>(`/projects/${projectId}/labels/${labelId}`, data),
  deleteLabel: (projectId: string, labelId: string) =>
    api.delete(`/projects/${projectId}/labels/${labelId}`),
  reorderLabels: (projectId: string, labelIds: string[]) =>
    api.post(`/projects/${projectId}/labels/reorder`, labelIds),

  // Global stats
  globalStats: () =>
    api.get<{ project_count: number; image_count: number; labeled_count: number; model_count: number }>("/projects/stats/global"),
};

// --- Data Source Types ---
export interface DataSource {
  id: string;
  project_id: string;
  name: string;
  source_type: "directory" | "jsonl" | "manual";
  source_path: string | null;
  field_mapping: Record<string, string> | null;
  total_images: number;
  status: string;
  created_at: string;
}

export interface ImageBrief {
  id: string;
  filename: string;
  status: string;
  width: number | null;
  height: number | null;
  format: string | null;
}

export interface ImageDetail {
  id: string;
  project_id: string;
  source_id: string | null;
  original_path: string;
  managed_path: string | null;
  filename: string;
  width: number | null;
  height: number | null;
  file_size: number | null;
  format: string | null;
  md5_hash: string | null;
  status: string;
  created_at: string;
}

export interface PaginatedImages {
  items: ImageBrief[];
  total: number;
  page: number;
  page_size: number;
}

export interface ImageStats {
  total: number;
  unlabeled: number;
  labeled: number;
  ignored: number;
  in_pool: number;
  in_datasets: number;
}

export interface SourceDeleteImpact {
  source_id: string;
  source_name: string;
  image_count: number;
  annotation_count: number;
  prediction_count: number;
  affected_datasets: {
    id: string;
    name: string;
    dataset_type: string;
    affected_image_count: number;
  }[];
  safe_to_delete: boolean;
}

// --- Task Status (generic, used for import/dedup/training) ---
export interface TaskStatus {
  task_id: string;
  state: string; // PENDING | STARTED | PROGRESS | SUCCESS | FAILURE
  meta?: {
    stage?: string;
    progress?: number;
    current?: number;
    total?: number;
    message?: string;
    imported?: number;
    skipped?: number;
    computed?: number;
    groups_found?: number;
    [key: string]: unknown;
  };
  result?: Record<string, unknown>;
  error?: string;
}

export interface ImportTaskResult {
  task_id: string | null;
  source_id: string;
  status: string;
}

export interface DedupTaskResult {
  task_id: string;
  status: string;
}

export const tasksApi = {
  getStatus: (projectId: string, taskId: string) =>
    api.get<TaskStatus>(`/projects/${projectId}/training/tasks/${taskId}/status`),
};

export const imagesApi = {
  // Sources
  listSources: (projectId: string) =>
    api.get<DataSource[]>(`/projects/${projectId}/sources`),
  importData: (projectId: string, data: {
    name: string;
    source_type: string;
    source_path?: string;
    field_mapping?: Record<string, string>;
    copy_files?: boolean;
    recursive?: boolean;
  }) => api.post<ImportTaskResult>(`/projects/${projectId}/sources/import`, data),
  previewSourceDeleteImpact: (projectId: string, sourceId: string) =>
    api.get<SourceDeleteImpact>(`/projects/${projectId}/sources/${sourceId}/impact`),
  deleteSource: (projectId: string, sourceId: string) =>
    api.delete<{ message: string; deleted_images: number }>(`/projects/${projectId}/sources/${sourceId}`),
  cleanupEmptySources: (projectId: string) =>
    api.delete<{ message: string; deleted_count: number }>(`/projects/${projectId}/sources/cleanup/empty`),

  // Images
  listImages: (projectId: string, params?: { page?: number; page_size?: number; status?: string }) => {
    const searchParams = new URLSearchParams();
    if (params?.page) searchParams.set("page", String(params.page));
    if (params?.page_size) searchParams.set("page_size", String(params.page_size));
    if (params?.status) searchParams.set("status", params.status);
    return api.get<PaginatedImages>(`/projects/${projectId}/images?${searchParams}`);
  },
  getImage: (projectId: string, imageId: string) =>
    api.get<ImageDetail>(`/projects/${projectId}/images/${imageId}`),
  imageFileUrl: (projectId: string, imageId: string) =>
    `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8001/api/v1"}/projects/${projectId}/images/${imageId}/file`,
  getStats: (projectId: string) =>
    api.get<ImageStats>(`/projects/${projectId}/images/stats/summary`),
  deleteImage: (projectId: string, imageId: string) =>
    api.delete(`/projects/${projectId}/images/${imageId}`),
};

// --- Annotation Types ---
export interface AnnotationData {
  id: string;
  image_id: string;
  label_id: string | null;
  label_values: Record<string, number | boolean> | null;
  annotation_type: string;
  confidence: number | null;
  is_ignored: boolean;
  version: number;
  // P1: 来源追踪
  source: string; // manual | al_queue | batch | relabel | workbench
  queue_item_id: string | null;
  al_iteration_id: string | null;
  created_at: string;
}

export const annotationsApi = {
  list: (projectId: string, imageId?: string) => {
    const params = imageId ? `?image_id=${imageId}` : "";
    return api.get<AnnotationData[]>(`/projects/${projectId}/annotations${params}`);
  },
  annotate: (projectId: string, imageId: string, data: {
    label_id?: string;
    label_values?: Record<string, number | boolean>;
    is_ignored?: boolean;
    source?: string;
    queue_item_id?: string;
  }) => api.post<AnnotationData>(`/projects/${projectId}/images/${imageId}/annotate`, {
    ...data,
    annotation_type: "manual",
    source: data.source || "manual",
  }),
  batchAnnotate: (projectId: string, data: {
    image_ids: string[];
    label_id?: string;
    label_values?: Record<string, number | boolean>;
    is_ignored?: boolean;
  }) => api.post<AnnotationData[]>(`/projects/${projectId}/annotations/batch`, data),
  delete: (projectId: string, annotationId: string) =>
    api.delete(`/projects/${projectId}/annotations/${annotationId}`),
};

// --- Training Types ---
export interface DatasetData {
  id: string;
  project_id: string;
  name: string;
  dataset_type: string;
  version: number;
  parent_id: string | null;
  stats: Record<string, unknown> | null;
  image_count: number;
  created_at: string;
}

export interface ExperimentData {
  id: string;
  project_id: string;
  dataset_id: string | null;
  // P0: 溯源字段
  test_dataset_id: string | null;
  train_snapshot_id: string | null;
  test_snapshot_id: string | null;
  split_seed: number | null;
  full_config: Record<string, unknown> | null;

  name: string;
  hydra_config: Record<string, unknown> | null;
  status: string;
  metrics: Record<string, unknown> | null;
  output_dir: string | null;
  started_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface ModelCheckpointData {
  id: string;
  experiment_id: string;
  checkpoint_type: string;
  file_path: string;
  metrics: Record<string, unknown> | null;
  is_registered: boolean;
  is_exported_onnx: boolean;
  onnx_path: string | null;
  // P0: 模型可识别性
  name: string | null;
  description: string | null;
  lifecycle_stage: string; // discovered | registered | champion | archived
  file_checksum: string | null;
  created_at: string;
  // 关联上下文（由后端 JOIN 填充）
  experiment_name: string | null;
  experiment_status: string | null;
  dataset_name: string | null;
}

export interface TrainingConfig {
  model_backbone: string;
  pretrained: boolean;
  freeze_backbone: boolean;
  head_hidden_dims: number[];
  head_dropout: number;
  optimizer: string;
  lr: number;
  weight_decay: number;
  discriminative_lr: boolean;
  backbone_lr_factor: number;
  scheduler: string;
  epochs: number;
  batch_size: number;
  early_stopping_patience: number;
  augmentation: string;
}

export const trainingApi = {
  // Datasets
  listDatasets: (projectId: string) =>
    api.get<DatasetData[]>(`/projects/${projectId}/datasets`),
  createDataset: (projectId: string, data: {
    name: string; dataset_type: string; image_ids?: string[];
    sample_count?: number; sample_strategy?: string;
  }) => api.post<DatasetData>(`/projects/${projectId}/datasets`, data),
  deleteDataset: (projectId: string, datasetId: string) =>
    api.delete(`/projects/${projectId}/datasets/${datasetId}`),
  splitDataset: (projectId: string, datasetId: string, data: {
    train_ratio: number; seed: number; stratified: boolean;
  }) => api.post(`/projects/${projectId}/datasets/${datasetId}/split`, data),
  exportDataset: (projectId: string, datasetId: string) =>
    api.get(`/projects/${projectId}/datasets/${datasetId}/export`),

  getDatasetImages: (projectId: string, datasetId: string, params?: { page?: number; page_size?: number }) => {
    const sp = new URLSearchParams();
    if (params?.page) sp.set("page", String(params.page));
    if (params?.page_size) sp.set("page_size", String(params.page_size));
    return api.get<PaginatedImages>(`/projects/${projectId}/datasets/${datasetId}/images?${sp}`);
  },

  // Snapshots (P0)
  listSnapshots: (projectId: string, datasetId: string) =>
    api.get<DatasetSnapshotData[]>(`/projects/${projectId}/datasets/${datasetId}/snapshots`),

  // Config
  generateConfig: (projectId: string, config: TrainingConfig) =>
    api.post<{ config: Record<string, unknown>; config_yaml: string }>(
      `/projects/${projectId}/training/config`, config
    ),
  createPackage: (projectId: string, config: TrainingConfig, datasetId?: string) => {
    const params = datasetId ? `?dataset_id=${datasetId}` : "";
    return api.post(`/projects/${projectId}/training/package${params}`, config);
  },

  // Experiments
  listExperiments: (projectId: string) =>
    api.get<ExperimentData[]>(`/projects/${projectId}/experiments`),
  createExperiment: (projectId: string, data: {
    name: string; dataset_id?: string; hydra_config?: Record<string, unknown>;
  }) => api.post<ExperimentData>(`/projects/${projectId}/experiments`, data),
  updateExperiment: (projectId: string, expId: string, data: {
    status?: string; metrics?: Record<string, unknown>; output_dir?: string;
  }) => api.patch<ExperimentData>(`/projects/${projectId}/experiments/${expId}`, data),

  // Models
  listModels: (projectId: string, opts?: { checkpointType?: string; experimentId?: string }) => {
    const params = new URLSearchParams();
    if (opts?.checkpointType) params.set("checkpoint_type", opts.checkpointType);
    if (opts?.experimentId) params.set("experiment_id", opts.experimentId);
    const qs = params.toString();
    return api.get<ModelCheckpointData[]>(`/projects/${projectId}/models${qs ? `?${qs}` : ""}`);
  },
  discoverModels: (projectId: string, outputDir: string) =>
    api.post(`/projects/${projectId}/models/discover`, { output_dir: outputDir }),
  exportOnnx: (projectId: string, modelId: string) =>
    api.post(`/projects/${projectId}/models/${modelId}/export-onnx`),

  // Training Execution
  startTraining: (projectId: string, data: {
    config: Record<string, unknown>;
    train_dataset_id: string;
    test_dataset_id?: string;
    val_ratio?: number;
    gpu_count?: number;
    experiment_name?: string;
  }) => api.post<{ task_id: string; experiment_id: string; experiment_name: string; status: string }>(
    `/projects/${projectId}/training/run`, data
  ),
  startInference: (projectId: string, data: {
    model_id: string;
    dataset_id?: string;
    target?: string;
  }) => api.post<{ task_id: string; status: string }>(
    `/projects/${projectId}/training/inference`, data
  ),
  cancelTask: (projectId: string, taskId: string) =>
    api.post(`/projects/${projectId}/training/tasks/${taskId}/cancel`),

  // Predictions
  listPredictions: (projectId: string, params?: {
    image_id?: string; model_id?: string; page?: number; page_size?: number;
  }) => {
    const sp = new URLSearchParams();
    if (params?.image_id) sp.set("image_id", params.image_id);
    if (params?.model_id) sp.set("model_id", params.model_id);
    if (params?.page) sp.set("page", String(params.page));
    if (params?.page_size) sp.set("page_size", String(params.page_size));
    return api.get<PaginatedResponse<PredictionData>>(`/projects/${projectId}/predictions?${sp}`);
  },

  // Evaluation Metrics
  getEvalMetrics: (projectId: string, modelId: string, datasetId: string) =>
    api.get<EvalMetricsData>(
      `/projects/${projectId}/evaluation/metrics?model_id=${modelId}&dataset_id=${datasetId}`
    ),

  // Experiment Summary
  getExperimentsSummary: (projectId: string, limit?: number) =>
    api.get<ExperimentsSummaryData>(
      `/projects/${projectId}/experiments/summary${limit ? `?limit=${limit}` : ""}`
    ),

  // --- Evaluation Runs (persistent) ---
  listEvaluations: (projectId: string, params?: {
    experiment_id?: string;
    checkpoint_id?: string;
    status?: string;
    dataset_type?: string;
    checkpoint_type?: string;
  }) => {
    const sp = new URLSearchParams();
    if (params?.experiment_id) sp.set("experiment_id", params.experiment_id);
    if (params?.checkpoint_id) sp.set("checkpoint_id", params.checkpoint_id);
    if (params?.status) sp.set("status", params.status);
    if (params?.dataset_type) sp.set("dataset_type", params.dataset_type);
    if (params?.checkpoint_type) sp.set("checkpoint_type", params.checkpoint_type);
    const qs = sp.toString();
    return api.get<EvaluationRunData[]>(
      `/projects/${projectId}/evaluations${qs ? `?${qs}` : ""}`
    );
  },

  createEvaluation: (projectId: string, body: {
    checkpoint_id: string;
    dataset_id: string;
  }) =>
    api.post<{ id: string; status: string; task_id: string; triggered_by: string }>(
      `/projects/${projectId}/evaluations`, body
    ),

  deleteEvaluation: (projectId: string, evaluationId: string) =>
    api.delete(`/projects/${projectId}/evaluations/${evaluationId}`),

  retryEvaluation: (projectId: string, evaluationId: string) =>
    api.post<{ id: string; status: string; task_id: string }>(
      `/projects/${projectId}/evaluations/${evaluationId}/retry`, {}
    ),
};

// --- Prediction Types ---
export interface PredictionData {
  id: string;
  image_id: string;
  model_id: string;
  predicted_label: string;
  confidence: number;
  probabilities: Record<string, number>;
  uncertainty_entropy: number | null;
  uncertainty_margin: number | null;
  uncertainty_least_conf: number | null;
}

// --- Active Learning API ---
export interface ALStatusData {
  current_step: number;
  current_iteration: number;
  session_id: string | null;
  steps: {
    import_data: { completed: boolean; count: number };
    build_test: { completed: boolean; test_count: number; total_images: number; labeled_count: number };
    build_train: { completed: boolean; train_count: number; total_images: number; labeled_count: number };
    train: { completed: boolean; count: number };
    evaluate: { completed: boolean; count: number };
    decide: { completed: boolean };
  };
  active_queues: {
    id: string; name: string; queue_type: string;
    total_items: number; completed_items: number;
  }[];
  class_distribution: {
    labels: Record<string, { label_id: string; count: number; ratio: number }>;
    total_labeled: number;
    imbalance_ratio: number;
    is_severely_imbalanced: boolean;
  };
}

// --- Evaluation Metrics ---
export interface EvalMetricsData {
  accuracy: number;
  precision_macro: number;
  recall_macro: number;
  f1_macro: number;
  per_class: {
    label: string;
    precision: number;
    recall: number;
    f1: number;
    support: number;
  }[];
  confusion_matrix: {
    labels: string[];
    matrix: number[][];
  };
  total_samples: number;
}

// --- Evaluation Run (persistent) ---
export interface EvaluationRunData {
  id: string;
  project_id: string;
  experiment_id: string;
  checkpoint_id: string;
  dataset_id: string;
  dataset_type: "train" | "test" | string;
  dataset_version: number | null;
  dataset_snapshot_id: string | null;
  dataset_snapshot_version_tag: string | null;
  status: "pending" | "running" | "completed" | "failed";
  error_message: string | null;
  task_id: string | null;
  metrics: EvalMetricsData | null;
  triggered_by: "auto" | "manual";
  experiment_name: string | null;
  checkpoint_name: string | null;
  checkpoint_type: string | null;
  dataset_name: string | null;
  created_at: string | null;
  updated_at: string | null;
}

// --- Experiment Summary Types ---
// --- Dataset Snapshot Types ---
export interface DatasetSnapshotData {
  id: string;
  dataset_id: string;
  experiment_id: string | null;
  version_tag: string;
  al_iteration: number;
  total_images: number;
  labeled_images: number;
  class_distribution: Record<string, number> | null;
  manifest_path: string | null;
  notes: string | null;
  train_count: number;
  val_count: number;
  test_count: number;
  split_seed: number | null;
  created_by: string;
  created_at: string | null;
}

export interface ExperimentSummaryItem {
  experiment_id: string;
  name: string;
  status: string;
  backbone: string;
  created_at: string | null;
  completed_at: string | null;
  train_metrics: {
    val_accuracy: number | null;
    val_f1: number | null;
    val_loss: number | null;
    train_accuracy: number | null;
    train_f1: number | null;
    total_epochs: number | null;
  } | null;
  test_eval: {
    accuracy: number;
    precision_macro: number;
    recall_macro: number;
    f1_macro: number;
    total_samples: number;
    dataset_id: string;
    dataset_name: string;
    per_class: { label: string; precision: number; recall: number; f1: number }[];
  } | null;
  checkpoint_id: string | null;
  // P0: 溯源信息
  dataset_id: string | null;
  dataset_name: string | null;
  test_dataset_id: string | null;
  test_dataset_name: string | null;
  train_snapshot_id: string | null;
  split_seed: number | null;
}

export interface ExperimentsSummaryData {
  experiments: ExperimentSummaryItem[];
  latest: ExperimentSummaryItem | null;
  previous: ExperimentSummaryItem | null;
}

export interface QueueData {
  id: string;
  name: string;
  queue_type: string;
  total_items: number;
  completed_items: number;
  status: string;
  // P1: 队列溯源
  model_id: string | null;
  strategy: string | null;
}

export interface QueueItemData {
  id: string;
  queue_id: string;
  image_id: string;
  priority: number;
  status: string;
  filename?: string;
}

export interface ALIterationData {
  id: string;
  session_id: string;
  iteration_number: number;
  train_dataset_id: string | null;
  test_dataset_id: string | null;
  model_id: string | null;
  experiment_id: string | null;
  train_snapshot_id: string | null;
  status: string | null;
  metrics: Record<string, unknown> | null;
  action_taken: string | null;
}

export const alApi = {
  getStatus: (projectId: string) =>
    api.get<ALStatusData>(`/projects/${projectId}/al/status`),

  // Sessions
  listSessions: (projectId: string) =>
    api.get(`/projects/${projectId}/active-learning/sessions`),
  createSession: (projectId: string, config?: Record<string, unknown>) =>
    api.post(`/projects/${projectId}/active-learning/sessions`, { config }),

  // Iterations (P1)
  listIterations: (projectId: string, sessionId: string) =>
    api.get<ALIterationData[]>(`/projects/${projectId}/active-learning/sessions/${sessionId}/iterations`),

  // Queue generation (async — returns task_id for polling)
  createRefineQueues: (projectId: string, data: {
    model_id: string; train_dataset_id: string; max_per_queue?: number;
  }) => api.post<{ task_id: string; status: string; message: string }>(
    `/projects/${projectId}/active-learning/refine-queues`, data
  ),
  createExpansionQueues: (projectId: string, data: {
    n_total_samples?: number; max_per_queue?: number;
  }) => api.post<{ queues: { id: string; name: string; queue_type: string; total_items: number }[]; total_items: number }>(
    `/projects/${projectId}/active-learning/expansion-queues`, data
  ),

  // Queues
  listQueues: (projectId: string) =>
    api.get<QueueData[]>(`/projects/${projectId}/queues`),
  getQueueItems: (projectId: string, queueId: string) =>
    api.get<QueueItemData[]>(`/projects/${projectId}/queues/${queueId}/items`),
  updateQueueItem: (projectId: string, queueId: string, itemId: string, data: { status: string }) =>
    api.patch(`/projects/${projectId}/queues/${queueId}/items/${itemId}`, data),

  // Sampling
  sampleFromPool: (projectId: string, data: {
    n_samples?: number; strategy?: string; queue_name?: string;
  }) => api.post(`/projects/${projectId}/active-learning/sample`, data),
};

// --- Dedup API ---
export interface DedupStatus {
  total_images: number;
  hash_computed: number;
  embedding_computed: number;
  pending_groups: number;
}

export interface DedupGroup {
  id: string;
  project_id: string;
  group_type: string;
  status: string;
}

export interface DedupGroupDetail {
  id: string;
  group_type: string;
  status: string;
  members: { image_id: string; is_primary: boolean; filename: string; original_path: string | null }[];
}

// --- P2: Model Registry Types ---
export interface RegisteredModelData {
  id: string;
  name: string;
  description: string | null;
  champion_version_id: string | null;
  tags: Record<string, unknown> | null;
  created_at: string | null;
  versions: ModelVersionData[];
}

export interface ModelVersionData {
  id: string;
  version: number;
  stage: string; // staging | production | archived
  checkpoint_id: string;
  metrics: Record<string, unknown> | null;
  notes: string | null;
  created_at: string | null;
}

// --- P2: Lineage DAG Types ---
export interface LineageNode {
  id: string;
  type: "dataset" | "snapshot" | "experiment" | "checkpoint" | "registered_model";
  label: string;
  [key: string]: unknown;
}

export interface LineageEdge {
  source: string;
  target: string;
  type: string;
}

export interface LineageDAG {
  nodes: LineageNode[];
  edges: LineageEdge[];
}

// --- P2: Snapshot Diff Types ---
export interface SnapshotDiffData {
  snapshot_a_id: string;
  snapshot_b_id: string;
  added: Record<string, unknown>[];
  removed: Record<string, unknown>[];
  relabeled: {
    image_id: string;
    old_label: string | null;
    new_label: string | null;
    old_version: number | null;
    new_version: number | null;
  }[];
  unchanged: number;
}

// --- P2: Lineage, Registry & Snapshot APIs ---
export const lineageApi = {
  /** Get full project lineage DAG */
  getLineage: (projectId: string) =>
    api.get<LineageDAG>(`/projects/${projectId}/lineage`),

  /** Compare two dataset snapshots */
  diffSnapshots: (projectId: string, snapshotA: string, snapshotB: string) =>
    api.get<SnapshotDiffData>(
      `/projects/${projectId}/snapshots/diff?snapshot_a=${snapshotA}&snapshot_b=${snapshotB}`
    ),

  /** Create new dataset from a snapshot (rollback) */
  rollbackToSnapshot: (projectId: string, snapshotId: string, data: {
    name: string; dataset_type?: string;
  }) => api.post<{
    dataset_id: string; name: string; version: number;
    parent_id: string; images_restored: number;
    from_snapshot: string; from_snapshot_tag: string;
  }>(`/projects/${projectId}/snapshots/${snapshotId}/rollback`, data),

  /** List registered models */
  listRegisteredModels: (projectId: string) =>
    api.get<RegisteredModelData[]>(`/projects/${projectId}/registry`),

  /** Register a checkpoint as a model version */
  registerModelVersion: (projectId: string, data: {
    name: string; description?: string; checkpoint_id: string; notes?: string;
  }) => api.post<{
    registered_model_id: string; model_name: string;
    version_id: string; version: number; stage: string;
  }>(`/projects/${projectId}/registry`, data),

  /** Promote a model version */
  promoteVersion: (projectId: string, modelId: string, versionId: string, data: {
    stage: string;
  }) => api.patch<{
    version_id: string; old_stage: string; new_stage: string; is_champion: boolean;
  }>(`/projects/${projectId}/registry/${modelId}/versions/${versionId}/promote`, data),
};

// --- P4: Config Templates Types ---
export interface ConfigTemplateData {
  id: string;
  name: string;
  description: string | null;
  config: Record<string, unknown>;
  source_experiment_id: string | null;
  tags: Record<string, unknown> | null;
  is_default: boolean;
  created_at: string | null;
}

// --- P4: Dataset Health Types ---
export interface DatasetHealthData {
  dataset_id: string;
  dataset_name: string;
  dataset_type: string;
  total_images: number;
  labeled_count: number;
  unlabeled_count: number;
  ignored_count: number;
  annotation_coverage: number;
  class_distribution: Record<string, number>;
  split_distribution: Record<string, number>;
  imbalance_ratio: number;
  min_class_count: number;
  max_class_count: number;
  quality_score: number;
  issues: string[];
}

// --- P4: Ops APIs ---
export const opsApi = {
  // Config Templates
  listTemplates: (projectId: string) =>
    api.get<ConfigTemplateData[]>(`/projects/${projectId}/config-templates`),
  createTemplate: (projectId: string, data: {
    name: string; description?: string; config: Record<string, unknown>;
    source_experiment_id?: string; tags?: Record<string, unknown>; is_default?: boolean;
  }) => api.post<{ id: string; name: string; is_default: boolean }>(
    `/projects/${projectId}/config-templates`, data
  ),
  createTemplateFromExperiment: (projectId: string, experimentId: string, name: string) =>
    api.post<{ id: string; name: string; source_experiment: string }>(
      `/projects/${projectId}/config-templates/from-experiment/${experimentId}?name=${encodeURIComponent(name)}`
    ),
  updateTemplate: (projectId: string, templateId: string, data: {
    name?: string; description?: string; config?: Record<string, unknown>;
    tags?: Record<string, unknown>; is_default?: boolean;
  }) => api.patch<{ id: string; name: string; is_default: boolean }>(
    `/projects/${projectId}/config-templates/${templateId}`, data
  ),
  deleteTemplate: (projectId: string, templateId: string) =>
    api.delete(`/projects/${projectId}/config-templates/${templateId}`),

  // Dataset Health
  datasetHealth: (projectId: string, datasetId: string) =>
    api.get<DatasetHealthData>(`/projects/${projectId}/datasets/${datasetId}/health`),

  // Experiment Metadata
  getExperimentMetadata: (projectId: string, experimentId: string) =>
    api.get<{
      experiment_id: string; name: string; status: string;
      tags: Record<string, unknown> | null; notes: string | null;
      hydra_config: Record<string, unknown> | null;
      full_config: Record<string, unknown> | null;
      metrics: Record<string, unknown> | null;
      train_dataset: { id: string; name: string } | null;
      test_dataset: { id: string; name: string } | null;
      train_snapshot_id: string | null; split_seed: number | null;
      created_at: string | null; completed_at: string | null;
    }>(`/projects/${projectId}/experiments/${experimentId}/metadata`),
  updateExperimentMetadata: (projectId: string, experimentId: string, data: {
    tags?: Record<string, unknown>; notes?: string;
  }) => api.patch<{
    experiment_id: string; tags: Record<string, unknown> | null; notes: string | null;
  }>(`/projects/${projectId}/experiments/${experimentId}/metadata`, data),

  // ONNX Manifest Export
  exportOnnxManifest: (projectId: string, modelId: string) =>
    api.post<{
      onnx_path: string; manifest_path: string;
      onnx_checksum: string; class_names: string[]; num_classes: number;
    }>(`/projects/${projectId}/models/${modelId}/export-onnx-manifest`),
};

export const dedupApi = {
  // Status
  getStatus: (projectId: string) =>
    api.get<DedupStatus>(`/projects/${projectId}/dedup/status`),
  // Hash-based (async tasks with progress)
  computeHashes: (projectId: string, hashTypes: string[] = ["phash", "dhash"], hashSize = 16) =>
    api.post<DedupTaskResult>(`/projects/${projectId}/dedup/hash/compute`, { hash_types: hashTypes, hash_size: hashSize }),
  scanHashDuplicates: (projectId: string, hashType = "phash", maxDistance = 6) =>
    api.post<DedupTaskResult>(
      `/projects/${projectId}/dedup/hash/scan`, { hash_type: hashType, max_distance: maxDistance }
    ),
  // Embedding-based (async tasks with progress)
  computeEmbeddings: (projectId: string, modelName = "ViT-B-32", pretrained = "openai", batchSize = 32) =>
    api.post<DedupTaskResult>(`/projects/${projectId}/dedup/embedding/compute`, { model_name: modelName, pretrained, batch_size: batchSize }),
  scanEmbeddingDuplicates: (projectId: string, modelName = "ViT-B-32", threshold = 0.92) =>
    api.post<DedupTaskResult>(
      `/projects/${projectId}/dedup/embedding/scan`, { model_name: modelName, threshold }
    ),
  // Shared
  listGroups: (projectId: string, status?: string) => {
    const sp = status ? `?status=${status}` : "";
    return api.get<DedupGroup[]>(`/projects/${projectId}/dedup/groups${sp}`);
  },
  getGroupDetail: (projectId: string, groupId: string) =>
    api.get<DedupGroupDetail>(`/projects/${projectId}/dedup/groups/${groupId}`),
  resolveGroup: (projectId: string, groupId: string, keepImageId: string, action: "ignore" | "delete" = "ignore") =>
    api.post(`/projects/${projectId}/dedup/groups/${groupId}/resolve`, { keep_image_id: keepImageId, action }),
};
