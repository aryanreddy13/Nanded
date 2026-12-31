FROM python:3.11-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY backend/requirements-core.txt backend/requirements-core.txt
RUN pip install --no-cache-dir -r backend/requirements-core.txt
COPY backend/app backend/app
COPY config config
COPY data data
WORKDIR /app/backend
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
