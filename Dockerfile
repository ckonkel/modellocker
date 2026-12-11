FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HF_HUB_DISABLE_TELEMETRY=1 HF_HOME=/tmp/hf
WORKDIR /app

COPY pyproject.toml requirements.lock /app/
COPY modellocker /app/modellocker
COPY tests /app/tests
COPY seed /app/seed
COPY tools /app/tools
RUN pip install --no-cache-dir -c requirements.lock ".[test,s3]"

# Runs as an unprivileged uid; compose sets it from PUID/PGID (must own the library folder).
USER 1000:1000
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s --retries=3 CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=3).read()"]
ENTRYPOINT ["python", "-m", "modellocker"]
