FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY pyproject.toml ./
COPY app/__init__.py app/__init__.py
RUN pip install --no-cache-dir .
COPY . .
# Uploaded files live in /data/media (a volume), outside the code and never served directly.
ENV HK_MEDIA_ROOT=/data/media
RUN useradd -r hamkhuneh && mkdir -p /data/media && chown -R hamkhuneh /app /data
USER hamkhuneh
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && python -m app.seed && uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers"]
