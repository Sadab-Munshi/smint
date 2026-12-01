# Smint — explicit Python image.
#
# Voroa (and some other PaaS auto-detectors) can misclassify this repo as Node
# because there is no package.json but it does contain HTML/JS assets. Building
# from this Dockerfile makes the runtime unambiguous: real CPython, no npm.
FROM python:3.13-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOST=0.0.0.0 \
    PORT=8000

WORKDIR /app

# No third-party dependencies: the app is stdlib-only. This layer is a no-op
# kept for clarity (and so a future dependency is a one-line change).
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY run.sh ./

# Fallback database location. Point DB_PATH at a persistent disk in production
# (e.g. /var/data/smint.db) or pages are lost on redeploy.
ENV DB_PATH=/app/data/smint.db

# Create the database directory even when a volume is mounted read-only-ish or
# owned by another user, then hand off to the server.
CMD ["sh", "-c", "mkdir -p \"$(dirname \"${DB_PATH:-/app/data/smint.db}\")\" && exec python3 app/server.py"]

EXPOSE 8000
