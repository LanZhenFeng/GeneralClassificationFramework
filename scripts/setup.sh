#!/usr/bin/env bash
set -euo pipefail
echo "=== GCF Environment Setup ==="

# Check Python version
python3 --version

# Check Node version
node --version

# Check PostgreSQL
pg_isready -h localhost -p 5432 || echo "WARNING: PostgreSQL not running"

# Check Redis
redis-cli ping || echo "WARNING: Redis not running"

# Create Python virtual environment
if [ ! -d "venv" ]; then
    python3 -m venv venv
    echo "Virtual environment created"
fi
source venv/bin/activate

# Install Python dependencies
pip install -r services/api/requirements.txt
pip install -r services/trainer/requirements.txt

# Install Node dependencies
cd apps/web && npm install && cd ../..

# Create database (if not exists)
createdb gcf 2>/dev/null || echo "Database 'gcf' already exists"

# Run migrations
cd services/api && alembic upgrade head && cd ../..

echo "=== Setup complete ==="
