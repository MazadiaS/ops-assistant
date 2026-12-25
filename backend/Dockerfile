# syntax=docker/dockerfile:1

FROM python:3.12-slim-trixie AS packages
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never VIRTUAL_ENV=/opt/venv
RUN uv venv /opt/venv
COPY requirements.txt .
RUN --mount=type=cache,target=/root/.cache/uv uv pip install -r requirements.txt

# The model that finds passages by meaning is part of the image. Nothing has to be
# downloaded when the first document arrives, and no internet access is needed for it.
FROM packages AS model
ARG EMBEDDING_LOCAL_MODEL=BAAI/bge-small-en-v1.5
RUN /opt/venv/bin/python -c "import os; from fastembed import TextEmbedding; \
  TextEmbedding(os.environ['EMBEDDING_LOCAL_MODEL'], cache_dir='/opt/models')" \
  && chmod -R a+rX /opt/models

FROM python:3.12-slim-trixie
# Without programs like "su" there is no way to become another user in here.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
  && install -d -o app -g app /data/uploads \
  && find / -xdev -type f -perm /6000 -exec chmod a-s {} +
COPY --from=packages /opt/venv /opt/venv
COPY --from=model /opt/models /opt/models
WORKDIR /srv
COPY alembic.ini .
COPY alembic alembic
COPY app app
RUN python -m compileall -q alembic app
ARG EMBEDDING_LOCAL_MODEL=BAAI/bge-small-en-v1.5
ENV PATH=/opt/venv/bin:$PATH \
  PYTHONUNBUFFERED=1 \
  EMBEDDING_LOCAL_MODEL=$EMBEDDING_LOCAL_MODEL \
  EMBEDDING_CACHE_DIR=/opt/models \
  HF_HUB_OFFLINE=1 \
  STORAGE_LOCAL_PATH=/data/uploads
USER app
EXPOSE 8000
# The app writes its own access log without tokens, and reads the address of the visitor itself.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
  "--no-access-log", "--no-proxy-headers", "--no-server-header", "--timeout-graceful-shutdown", "20", \
  # The longest message is a moment of sound.
  "--ws-max-size", "65536"]
