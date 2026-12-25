# syntax=docker/dockerfile:1

FROM python:3.12-slim-trixie AS packages
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never VIRTUAL_ENV=/opt/venv
RUN uv venv /opt/venv
COPY requirements.txt .
# The usual build of PyTorch brings several gigabytes for graphics cards along. This one does not.
RUN --mount=type=cache,target=/root/.cache/uv uv pip install --torch-backend cpu -r requirements.txt

# Both models and all voices are part of the image, so that it starts without the internet.
FROM packages AS models
ARG WHISPER_MODEL=small.en
ENV WHISPER_MODEL=$WHISPER_MODEL HF_HOME=/opt/models HF_HUB_DISABLE_PROGRESS_BARS=1 HF_HUB_DISABLE_TELEMETRY=1
WORKDIR /srv
COPY speech speech
RUN /opt/venv/bin/python -m speech.fetch_models && chmod -R a+rX /opt/models

FROM python:3.12-slim-trixie
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin app \
  && find / -xdev -type f -perm /6000 -exec chmod a-s {} +
COPY --from=packages /opt/venv /opt/venv
COPY --from=models /opt/models /opt/models
WORKDIR /srv
COPY speech speech
RUN python -m compileall -q speech
ARG WHISPER_MODEL=small.en
ENV PATH=/opt/venv/bin:$PATH \
  PYTHONUNBUFFERED=1 \
  WHISPER_MODEL=$WHISPER_MODEL \
  HF_HOME=/opt/models \
  HF_HUB_OFFLINE=1
USER app
EXPOSE 8000
CMD ["uvicorn", "speech.server:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-server-header"]
