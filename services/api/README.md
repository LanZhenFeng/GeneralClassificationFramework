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
│   ├── image.py         # DataSource, Image, Hash, Embedding
│   ├── annotation.py    # Annotation (versioned)
│   ├── dataset.py       # Dataset, DatasetImage, DatasetSnapshot
│   ├── experiment.py    # Experiment, ModelCheckpoint
│   ├── prediction.py    # Prediction (with uncertainty scores)
│   └── active_learning.py # ALSession, ALIteration, Queue, QueueItem
├── routers/             # API endpoints
│   ├── projects.py      # CRUD projects & labels
│   ├── images.py        # Data sources & import
│   ├── annotations.py   # Annotation CRUD
│   ├── training.py      # Datasets, training, inference, evaluation
│   ├── active_learning.py # AL status, queues, sampling
│   ├── dedup.py         # Deduplication (hash + embedding)
│   ├── evaluation.py    # Metrics computation
│   └── models.py        # Model management
├── schemas/             # Pydantic request/response schemas
├── services/            # Business logic
│   └── active_learning_service.py  # AL strategies, queue generation
├── tasks/               # Celery async tasks
│   ├── celery_app.py    # Celery configuration
│   ├── training_tasks.py # Training, inference, refine queues
│   └── dedup_tasks.py   # Hash/embedding computation
└── utils/               # Shared utilities
```

## Key Celery Tasks

| Task Name | Description |
|-----------|-------------|
| `gcf.train` | Run training job (subprocess + Hydra) |
| `gcf.inference` | Batch inference on dataset/pool |
| `gcf.prepare_refine_queues` | Inference on training set + generate refine queues |
| `gcf.compute_hashes` | Compute pHash/dHash for dedup |
| `gcf.compute_embeddings` | Compute CLIP embeddings for semantic dedup |
