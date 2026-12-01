FROM python:3.12-slim

# ffmpeg provides both ffmpeg and ffprobe
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .

ENV JOBS_DIR=/tmp/jobs
# One process so the in-memory job state is shared; threads handle the rendering work
CMD gunicorn --bind 0.0.0.0:${PORT:-8000} --workers 1 --threads 8 --timeout 0 app:app
