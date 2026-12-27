FROM python:3.13-slim
RUN apt-get update && apt-get upgrade -y \
 && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng poppler-utils libpq5 \
 && rm -rf /var/lib/apt/lists/*
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY data/corpus*.jsonl data/*_metrics.json data/
RUN useradd -u 10001 appuser && mkdir -m 700 keys && chown appuser keys
USER appuser
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s CMD ["python","-c","import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/healthz',timeout=4)"]
# One worker: the rate limiter and DigiLocker sessions are held in memory.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers", \
     "--no-server-header", "--no-access-log", "--limit-concurrency", "40", "--timeout-keep-alive", "5"]
