# Milestone A: minimal image for the FastAPI service.
FROM python:3.12-slim

# Keep Python from writing .pyc files and buffering stdout (so logs appear live).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# Install deps first so this layer is cached when only source changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source (and tests, so `pytest` works inside the image).
COPY src/ ./src/
COPY tests/ ./tests/

EXPOSE 8000

# Default command: run the API. The worker service will override this later.
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]
