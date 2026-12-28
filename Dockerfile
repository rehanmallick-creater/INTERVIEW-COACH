# Backend image: FastAPI + LangGraph
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Install dependencies first so Docker caches this layer until requirements.txt changes.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY graph.py main.py db.py auth.py ratelimit.py ./

# Don't run as root inside the container.
RUN useradd --create-home app && chown -R app /app
USER app

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')" || exit 1

# Keep ONE worker: interview sessions live in memory (MemorySaver),
# so multiple workers would each have their own, separate sessions.
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
