# GCF — General Classification Framework

<p align="center">
  <strong>Production-grade, Active-Learning-centric image classification framework</strong><br/>
  Data management · Smart annotation · Model training · Evaluation · Active learning loop
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-0.2.0-blue" alt="Version" />
  <img src="https://img.shields.io/badge/python-3.11+-green" alt="Python" />
  <img src="https://img.shields.io/badge/node-18+-green" alt="Node.js" />
  <img src="https://img.shields.io/badge/license-MIT-yellow" alt="License" />
</p>

---

## Overview

GCF is a full-stack framework that unifies the entire image classification lifecycle into a single, guided Active Learning (AL) workflow. Instead of treating data labeling, training, and evaluation as separate tasks, GCF orchestrates them as a continuous improvement loop.

**Core Idea**: Label less, learn more — use model uncertainty and diversity signals to prioritize which images to annotate next.

### Key Features

| Feature | Description |
|---------|-------------|
| **AL-Centric Workflow** | 6-step guided stepper with visual cycle arrows for refine/expand loops |
| **Multi-Strategy Queues** | Uncertainty, prediction contradiction, low confidence, diversity, class balance |
| **Smart Data Management** | Directory scan import, hash + CLIP embedding deduplication |
| **Annotation Workbench** | Three-column layout with model predictions, strategy context, annotation history |
| **Training Pipeline** | PyTorch + Hydra config, MobileNet V2/V3, async via Celery |
| **Evaluation Dashboard** | Per-class metrics, confusion matrix, experiment trend charts |
| **Model Registry** | Checkpoint lifecycle, version promotion (staging/production/champion) |
| **Data Lineage** | DAG visualization of datasets → snapshots → experiments → models |
| **Dataset Versioning** | Auto-snapshot before each training run for reproducibility |

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    apps/web (Next.js 16)                 │
│     React 19 · Tailwind v4 · shadcn/ui · TanStack Query │
└──────────────────────────┬──────────────────────────────┘
                           │ REST API
┌──────────────────────────┴──────────────────────────────┐
│                services/api (FastAPI)                     │
│  SQLAlchemy 2.0 · PostgreSQL · Alembic · Celery + Redis  │
└──────────────────────────┬──────────────────────────────┘
                           │ Task Queue
┌──────────────────────────┴──────────────────────────────┐
│              services/trainer (PyTorch)                   │
│          Hydra Config · MobileNet · Mixed Precision       │
└─────────────────────────────────────────────────────────┘
```

---

## Quick Start

### Prerequisites

- Python 3.11+
- Node.js 18+
- PostgreSQL 15+
- Redis 7+

### Setup

```bash
# Clone
git clone git@github.com:<your-username>/GeneralClassificationFramework.git
cd GeneralClassificationFramework

# Python environment (conda or venv)
conda create -n gcf python=3.11
conda activate gcf
make setup

# Database
createdb gcf
cp services/api/.env.example services/api/.env
# Edit services/api/.env with your database credentials
make db-upgrade

# Start services (in separate terminals)
make api      # Backend  → http://localhost:8001
make celery   # Task worker
make web      # Frontend → http://localhost:3000
```

### Available Commands

```bash
make help          # Show all commands
make api           # Start FastAPI backend (port 8001)
make web           # Start Next.js frontend (port 3000)
make celery        # Start Celery worker
make db-migrate    # Generate migration (msg="description")
make db-upgrade    # Apply pending migrations
make db-downgrade  # Rollback one migration
make lint          # Run linters
make clean         # Remove caches and build artifacts
```

---

## Active Learning Workflow

GCF guides users through a 6-step Active Learning cycle:

```
Step 1          Step 2          Step 3          Step 4         Step 5         Step 6
Import    →   Build Test   →  Build Train  →   Train    →   Evaluate   →   Decide
Data           Set              Set            Model         Model         Next Action
                                  ↑                                          │
                                  │         ┌─ Refine (re-label) ←──────────┤
                                  └─────────┤                               │
                                            └─ Expand (add data)  ←─────────┘
```

### Step Details

1. **Import Data** — Scan directories, import images with metadata
2. **Build Test Set** — Sample and annotate a fixed evaluation set
3. **Build & Annotate Train Set** — Sample from pool or process AL queues (refine/expand)
4. **Train Model** — Configure and launch training with Hydra configs
5. **Evaluate** — Run inference on test set, view metrics dashboard
6. **Decide** — AI-assisted decision: refine annotations, expand dataset, or finish

### Queue Strategies

**Refine Phase** (improve annotation quality):
| Queue | Strategy | Purpose |
|-------|----------|---------|
| Prediction Contradiction | Model ≠ Label | Likely mislabeled samples |
| Low Confidence | Least confident | Decision boundary samples |
| High Entropy | Maximum entropy | Most uncertain predictions |

**Expand Phase** (add more data):
| Queue | Strategy | Purpose |
|-------|----------|---------|
| Uncertainty Sampling | Margin-based | Most informative samples |
| Balance Sampling | Minority class boost | Fix class imbalance |
| Diversity Sampling | Farthest-point (CLIP) | Cover new distribution |

---

## Project Structure

```
GeneralClassificationFramework/
├── apps/
│   └── web/                        # Next.js frontend
│       ├── src/
│       │   ├── app/                # Pages (projects, workbench)
│       │   ├── components/         # React components
│       │   │   ├── al/             # AL stepper, step panels
│       │   │   └── ui/             # shadcn/ui components
│       │   └── lib/                # API client, utilities
│       └── package.json
├── services/
│   ├── api/                        # FastAPI backend
│   │   ├── app/
│   │   │   ├── models/             # SQLAlchemy ORM models
│   │   │   ├── routers/            # API endpoints
│   │   │   ├── schemas/            # Pydantic schemas
│   │   │   ├── services/           # Business logic (AL, dedup)
│   │   │   └── tasks/              # Celery tasks (training, inference)
│   │   ├── alembic/                # Database migrations
│   │   ├── requirements.txt
│   │   └── .env.example
│   └── trainer/                    # PyTorch training service
│       └── src/
│           ├── configs/            # Hydra YAML configs
│           ├── models/             # Model architectures
│           ├── datasets/           # Data loading
│           ├── trainer/            # Training loop
│           ├── inference/          # Batch inference engine
│           ├── loss/               # Loss functions
│           ├── metrics/            # Metric computation
│           ├── transforms/         # Data augmentation
│           └── utils/              # Device detection, seeds
├── scripts/                        # Utility scripts
├── Makefile                        # Development commands
├── pyproject.toml                  # Python project metadata
└── README.md
```

---

## Configuration

### Environment Variables

Copy `services/api/.env.example` to `services/api/.env` and configure:

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_URL` | `postgresql+asyncpg://gcf:gcf@localhost:5432/gcf` | Async DB connection |
| `DATABASE_URL_SYNC` | `postgresql+psycopg2://gcf:gcf@localhost:5432/gcf` | Sync DB (Alembic/Celery) |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis for Celery broker |
| `DATA_DIR` | `./data` | Image storage directory |
| `CORS_ORIGINS` | `http://localhost:3000` | Allowed CORS origins |
| `SECRET_KEY` | `dev-secret-key` | Application secret |

### Training Configuration

Training uses [Hydra](https://hydra.cc/) for flexible config management:

```
services/trainer/src/configs/
├── train.yaml              # Main training config
├── model/
│   ├── mobilenet_v2.yaml
│   ├── mobilenet_v3_large.yaml
│   └── mobilenet_v3_small.yaml
├── optimizer/
│   ├── adamw.yaml
│   └── sgd.yaml
├── scheduler/
│   ├── cosine_annealing.yaml
│   └── step_lr.yaml
├── augmentation/
│   ├── standard.yaml
│   └── aggressive.yaml
└── trainer/
    └── default.yaml
```

---

## Database Schema

Key models and their relationships:

```
Project ──┬── Label
          ├── DataSource ── Image ──┬── Annotation (versioned)
          ├── Dataset ─── DatasetImage   ├── Prediction
          ├── Experiment ── ModelCheckpoint   ├── ImageHash
          ├── ALSession ── ALIteration       ├── ImageEmbedding
          └── AnnotationQueue ── QueueItem   └── DedupGroup
```

### Dataset Versioning

Every training run automatically creates a `DatasetSnapshot` recording:
- Image count and labeled count
- Class distribution
- Associated experiment ID
- JSONL manifest path (frozen data snapshot)

---

## API Documentation

FastAPI auto-generates interactive docs:
- **Swagger UI**: http://localhost:8001/docs
- **ReDoc**: http://localhost:8001/redoc

### Key Endpoints

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/api/v1/projects` | List projects |
| `POST` | `/api/v1/projects/{id}/sources/import` | Import images |
| `GET` | `/api/v1/projects/{id}/active-learning/status` | AL workflow status |
| `POST` | `/api/v1/projects/{id}/active-learning/refine-queues` | Generate refine queues |
| `POST` | `/api/v1/projects/{id}/active-learning/expansion-queues` | Generate expansion queues |
| `POST` | `/api/v1/projects/{id}/training/experiments` | Start training |
| `POST` | `/api/v1/projects/{id}/training/inference` | Run inference |
| `GET` | `/api/v1/projects/{id}/evaluation/metrics` | Get evaluation metrics |
| `GET` | `/api/v1/projects/{id}/experiments/summary` | Experiment comparison |

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Frontend | Next.js 16, React 19, TypeScript, Tailwind CSS v4, shadcn/ui |
| State | TanStack Query (server state) |
| Backend | FastAPI, SQLAlchemy 2.0 (async), Pydantic v2 |
| Database | PostgreSQL 15+ |
| Migrations | Alembic |
| Task Queue | Celery + Redis |
| ML Training | PyTorch 2.x, Hydra, torchvision |
| Embeddings | OpenCLIP, FAISS |
| Dedup | pHash, dHash, CLIP embeddings |
| Export | ONNX |

---

## Development

### Adding a New Model Architecture

1. Create `services/trainer/src/configs/model/your_model.yaml`
2. Implement model class in `services/trainer/src/models/`
3. Register in classifier factory

### Adding a New AL Strategy

1. Implement strategy in `services/api/app/services/active_learning_service.py`
2. Add queue type in `generate_refine_queues` or `generate_expansion_queues`
3. Strategy is automatically surfaced in the workbench queue navigator

### Database Migrations

```bash
# After modifying models
make db-migrate msg="describe your change"
make db-upgrade
```

---

## Roadmap

- [ ] Docker Compose deployment
- [ ] Multi-GPU distributed training
- [ ] ONNX model export pipeline
- [ ] Real-time training metrics streaming (WebSocket)
- [ ] Gesture controls (pinch-zoom, pan, rotate) in workbench
- [ ] Reference sample display (CLIP nearest neighbors)
- [ ] Model ensembling for uncertainty estimation
- [ ] Authentication and multi-user support
- [ ] Automated test suite

---

## License

MIT License. See [LICENSE](LICENSE) for details.
