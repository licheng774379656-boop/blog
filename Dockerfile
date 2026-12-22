FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    BLOG_DATA_DIR=/data

WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 orbit \
    && useradd --uid 10001 --gid orbit --home-dir /app --no-create-home orbit \
    && install -d -o orbit -g orbit -m 0750 /data /data/media /backups
COPY website ./website

USER orbit
EXPOSE 8000
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--preload", "--workers", "2", "--threads", "2", "website:create_app()"]
