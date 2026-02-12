# GCF API — Backend

FastAPI backend providing REST APIs for the General Classification Framework.

## Stack

- **Framework**: FastAPI 0.115+
- **ORM**: SQLAlchemy 2.0 (AsyncIO)
- **Database**: PostgreSQL 15+ (asyncpg driver)
- **Migrations**: Alembic
- **Task Queue**: Celery + Redis
- **ML**: PyTorch, OpenCLIP, FAISS

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# Edit .env with your database/Redis credentials

# Database
createdb gcf
alembic upgrade head

# Start
uvicorn app.main:app --reload --host 0.0.0.0 --port 8001

# Celery worker (separate terminal)
celery -A app.tasks worker --loglevel=info
```

## API Docs

- Swagger UI: http://localhost:8001/docs
- ReDoc: http://localhost:8001/redoc

## Structure

```
app/
├── main.py              # FastAPI app entry
├── config.py            # Settings (from .env)
├── database.py          # DB engine & session
├── models/              # SQLAlchemy ORM models
│   ├── project.py       # Project, Label
│   ├── image.py         # DataSource, Image, Hash, Embedding, DedupGroup
│   ├── annotation.py    # Annotation (versioned)
│   ├── dataset.py       # Dataset, DatasetImage, DatasetSnapshot
│   ├── experiment.py    # Experiment, ModelCheckpoint, EvaluationRun
│   ├── prediction.py    # Prediction (with uncertainty scores)
│   └── active_learning.py # ALSession, ALIteration, Queue, QueueItem
├── routers/             # API endpoints
│   ├── projects.py      # CRUD projects & labels
│   ├── images.py        # Data sources & import
│   ├── annotations.py   # Annotation CRUD & queues
│   ├── training.py      # Datasets, training, inference, evaluation
│   ├── active_learning.py # AL status, sessions, queue items, sampling
│   ├── dedup.py         # Deduplication (hash + embedding)
│   ├── models.py        # Model checkpoint management & ONNX export
│   ├── lineage.py       # Data lineage DAG, snapshot diff, model registry
│   └── ops.py           # Config templates, dataset health, experiment metadata
├── schemas/             # Pydantic request/response schemas
├── services/            # Business logic
│   ├── active_learning_service.py  # AL strategies, queue generation
│   ├── dedup_service.py            # Dedup group resolution
│   ├── dataset_service.py          # Dataset operations
│   └── training_service.py         # Training configuration
└── tasks/               # Celery async tasks
    ├── celery_app.py    # Celery configuration
    ├── training_tasks.py # Training, inference, auto-eval, refine queues
    ├── import_tasks.py  # Image import from directories
    └── dedup_tasks.py   # Hash/embedding computation & duplicate scanning
```

## Key Celery Tasks

| Task Name | Description |
|-----------|-------------|
| `gcf.import_data` | Scan directory, validate, deduplicate, import images |
| `gcf.train` | Run training subprocess (Hydra config, checkpoint discovery, auto-eval) |
| `gcf.inference` | Batch inference on dataset/pool |
| `gcf.auto_eval` | Inference + metric computation for evaluation runs |
| `gcf.prepare_refine_queues` | Inference on train set + generate refine queues |
| `gcf.compute_hashes` | Compute perceptual hashes (pHash, dHash, aHash, wHash) |
| `gcf.scan_hash_duplicates` | Find hash-based duplicate groups |
| `gcf.compute_embeddings` | Compute CLIP embeddings for semantic dedup |
| `gcf.scan_embedding_duplicates` | FAISS-based near-duplicate detection |
