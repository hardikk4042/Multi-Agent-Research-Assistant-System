# ── Backend Dockerfile ───────────────────────────────────────
# Python 3.11 slim image. Installs PyMuPDF system deps + app.
# ─────────────────────────────────────────────────────────────
FROM python:3.11-slim

# System deps required by PyMuPDF (fitz) and SQLite
RUN apt-get update && apt-get install -y --no-install-recommends \
        gcc \
        libmupdf-dev \
        libfreetype6-dev \
        libharfbuzz-dev \
        libjpeg-dev \
        libopenjp2-7-dev \
        libssl-dev \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies (cached layer)
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY backend/ ./backend/
COPY .env.example ./.env.example

# Create persistent-volume mount points
RUN mkdir -p /app/backend/checkpoints /app/backend/uploads

# Expose port
EXPOSE 8000

# Health check for Docker and Azure Container Apps
HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -f http://localhost:8000/api/health || exit 1

CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
