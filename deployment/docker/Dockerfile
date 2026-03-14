# Multi-Agent Meal Planner - Dockerfile
# Build: docker build -t meal-planner -f deployment/docker/Dockerfile .
# Run: docker run -p 8000:8000 --env-file .env meal-planner

FROM python:3.11-slim

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Copy requirements first for better caching
COPY pyproject.toml .
COPY requirements.txt .

# Install Python dependencies
RUN pip install --no-cache-dir -r requirements.txt

# Copy source code
COPY src/ src/
COPY data/ data/

# Copy Alembic configuration and migrations
COPY alembic.ini .
COPY alembic/ alembic/

# Verify FoodData file exists
RUN test -f data/FoodData_Central_foundation_food_json_2025-12-18.json || echo "WARNING: FoodData file not found"

# Create non-root user
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

# Set environment variables
ENV PYTHONPATH=/app
ENV PYTHONUNBUFFERED=1

# Expose port
EXPOSE 8000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:8000/health || exit 1

# Run the application
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8000"]

