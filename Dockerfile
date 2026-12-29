FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    AVISHKAR_ENV=production \
    AVISHKAR_MAX_UPLOAD_MB=15 \
    AVISHKAR_MAX_TOTAL_UPLOAD_MB=24 \
    AVISHKAR_MAX_ESTIMATED_RAM_MB=180 \
    AVISHKAR_MAX_LOADED_SESSIONS=1 \
    PORT=5000

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir -r requirements.txt

COPY . .

# Create isolated writable runtime directories inside container
RUN mkdir -p /app/data/history /app/data/cache /app/data/test_uploads

EXPOSE 5000

CMD ["sh", "-c", "gunicorn wsgi:app --bind 0.0.0.0:${PORT:-5000} --workers 1 --threads 4 --timeout 180"]
