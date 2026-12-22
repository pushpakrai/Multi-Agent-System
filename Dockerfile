FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 TRIPDESK_DATA_DIR=/app/data
ARG INSTALL_LIVE=false
COPY requirements-core.txt requirements.txt ./
RUN if [ "$INSTALL_LIVE" = "true" ]; then pip install -r requirements.txt; else pip install -r requirements-core.txt; fi
RUN groupadd --system tripdesk && useradd --system --gid tripdesk --home /app tripdesk \
    && mkdir -p /app/data && chown tripdesk:tripdesk /app/data
COPY app app
COPY guardrails guardrails
USER tripdesk
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health',timeout=3)"
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--workers","1"]
