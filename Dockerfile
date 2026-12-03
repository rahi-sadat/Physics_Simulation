# Living Physics as one container: the built frontend and the FastAPI server with its
# detectors, OCR and (optionally) SAM 2. Runs on CPU or on an NVIDIA GPU.
#
#   docker build -t living-physics .                              # free CPU hardware
#   docker build -t living-physics --build-arg TORCH=cuda --build-arg SAM2=1 .   # GPU
#   docker run -p 7860:7860 --gpus all living-physics             # --gpus only with a GPU
#
# Hugging Face Spaces builds this file as a Docker Space (app_port 7860).

# ---------------------------------------------------------------- frontend
FROM node:22-bookworm-slim AS web
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json frontend/
RUN cd frontend && npm ci --no-audit --no-fund
COPY fixtures/rc_charge.json fixtures/rc_charge.json
COPY docs/mechanics/schema.json docs/mechanics/schema.json
COPY frontend frontend
RUN cd frontend && npm run build

# ---------------------------------------------------------------- server
FROM python:3.12-slim-bookworm
# Defaults suit free CPU hardware: CPU-only PyTorch (much smaller) and no SAM 2, which
# is slow without a GPU (optics then uses its classical segmentation). On a GPU Space
# set TORCH=cuda and SAM2=1 here.
ARG TORCH=cpu
ARG SAM2=0
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PHYSICS_PUBLIC=1 \
    OPENBLAS_NUM_THREADS=2 OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 \
    HOME=/home/user
# OpenCV needs libGL/glib; git fetches SAM 2.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 git \
    && rm -rf /var/lib/apt/lists/*
# Hugging Face runs containers as uid 1000.
RUN useradd -m -u 1000 user
WORKDIR /app
COPY requirements.txt .
RUN if [ "$TORCH" = "cpu" ]; then \
      pip install torch==2.13.0 torchvision==0.28.0 --index-url https://download.pytorch.org/whl/cpu; \
    fi \
    && pip install -r requirements.txt \
    && if [ "$SAM2" = "1" ]; then pip install "git+https://github.com/facebookresearch/sam2.git"; fi
COPY --chown=user backend backend
COPY --chown=user models models
COPY --chown=user manage.py pyproject.toml config.example.yaml ./
COPY --chown=user --from=web /src/frontend/dist frontend/dist
# SAM 2 runs in this same interpreter (no separate .venv-sam inside the image).
ENV SAM2_PYTHON=/usr/local/bin/python     OPTICS_SAM=${SAM2}
USER user
EXPOSE 7860
HEALTHCHECK --interval=60s --timeout=10s --start-period=180s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/api/health', timeout=8)"
CMD ["python", "-m", "uvicorn", "backend.app.server:app", "--host", "0.0.0.0", "--port", "7860", "--proxy-headers", "--forwarded-allow-ips", "*"]
