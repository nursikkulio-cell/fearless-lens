FROM python:3.13-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/ backend/
ENV PYTHONPATH=/app

# Optional ephemeral hackathon judge demo build (downloads from official Cloud9 repo,
# parses aggregates, and immediately removes raw GRID files; never stored in git).
ARG CLOUD_DEMO_BUILD=0
RUN if [ "$CLOUD_DEMO_BUILD" = "1" ]; then python -m backend.cloud_bootstrap; fi

COPY frontend/ frontend/
COPY LICENSE README.md ./

EXPOSE 8000

CMD ["sh", "-c", "uvicorn backend.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
