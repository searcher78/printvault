FROM python:3.13-slim
# 7-Zip mit RAR-Unterstützung zum Entpacken im Eingang
RUN sed -i 's/^Components: main$/Components: main non-free/' /etc/apt/sources.list.d/debian.sources \
 && apt-get update && apt-get install -y --no-install-recommends 7zip 7zip-rar && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app/ .
ENV FILES_DIR=/files DATA_DIR=/data EINGANG_DIR=/eingang PYTHONUNBUFFERED=1
# Ein Kern je Vorschaubild, sonst belegt numpy alle
ENV OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
EXPOSE 8000
VOLUME /data
HEALTHCHECK --interval=60s --timeout=5s --start-period=30s CMD ["python", "-c", "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/status', timeout=4)"]
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
