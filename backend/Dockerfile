# Matches the Python version the project is developed against (3.13.5).
# -slim keeps the image small; no compiler is needed because psycopg2-binary
# ships prebuilt manylinux wheels.
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Dependencies are copied and installed BEFORE the source code so this layer
# stays cached: editing app code no longer triggers a full reinstall.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

# Run as a non-root user: if the app is ever compromised, the attacker does
# not automatically get root inside the container.
RUN useradd --create-home --uid 1000 appuser \
    && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

# Default command. docker-compose.yml overrides this to run migrations first.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
