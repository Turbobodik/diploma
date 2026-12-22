FROM python:3.12-slim

ARG INSTALL_ML=false
ARG PRELOAD_ML_MODELS=false
ARG INSTALL_LOCAL_LLM=false
ARG EMBEDDING_MODEL=intfloat/multilingual-e5-small
ARG NLI_MODEL=MoritzLaurer/mDeBERTa-v3-base-mnli-xnli
ARG LOCAL_LLM_URL=https://huggingface.co/Qwen/Qwen2.5-3B-Instruct-GGUF/resolve/main/qwen2.5-3b-instruct-q4_k_m.gguf
ARG LOCAL_LLM_FILENAME=qwen2.5-3b-instruct-q4_k_m.gguf

WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface \
    TOKENIZERS_PARALLELISM=false \
    PORT=8000

COPY requirements.txt requirements-ci.txt ./
RUN if [ "$INSTALL_ML" = "true" ]; then \
      pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch && \
      pip install --no-cache-dir -r requirements.txt; \
    else \
      pip install --no-cache-dir -r requirements-ci.txt; \
    fi

RUN if [ "$INSTALL_LOCAL_LLM" = "true" ]; then \
      pip install --no-cache-dir --only-binary=:all: \
        --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu \
        llama-cpp-python && \
      mkdir -p /app/.cache/gguf && \
      python -c "import urllib.request; urllib.request.urlretrieve('${LOCAL_LLM_URL}', '/app/.cache/gguf/${LOCAL_LLM_FILENAME}')"; \
    fi

RUN if [ "$INSTALL_ML" = "true" ] && [ "$PRELOAD_ML_MODELS" = "true" ]; then \
      mkdir -p /app/.cache/huggingface && \
      if [ "$INSTALL_LOCAL_LLM" = "true" ]; then \
        python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('${EMBEDDING_MODEL}')"; \
      else \
        python -c "from sentence_transformers import SentenceTransformer; from transformers import AutoTokenizer, AutoModelForSequenceClassification; SentenceTransformer('${EMBEDDING_MODEL}'); AutoTokenizer.from_pretrained('${NLI_MODEL}'); AutoModelForSequenceClassification.from_pretrained('${NLI_MODEL}')"; \
      fi; \
    fi

COPY ddl ./ddl
COPY app ./app

RUN useradd --create-home --uid 10001 appuser && \
    mkdir -p /app/storage /app/.cache/huggingface /app/.cache/gguf && \
    chown -R appuser:appuser /app

USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8000\")}/health')" || exit 1

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
