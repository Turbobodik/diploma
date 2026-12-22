import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from app.core.constants import MAX_UPLOAD_BYTES

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv_file(env_path: Path) -> None:
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _normalize_database_url(url: str) -> str:
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url


def _parse_class_weights(raw: str) -> tuple[float, float, float]:
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) != 3:
        raise ValueError(f"NLI_CLASS_WEIGHTS must have 3 comma-separated floats, got {raw!r}")
    w_e, w_c, w_n = (float(parts[0]), float(parts[1]), float(parts[2]))
    if min(w_e, w_c, w_n) <= 0:
        raise ValueError(f"NLI_CLASS_WEIGHTS must all be > 0, got {raw!r}")
    return (w_e, w_c, w_n)


def _parse_csv_list(raw: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class Settings:
    database_url: str
    storage_dir: Path
    jwt_secret: str
    jwt_algorithm: str
    jwt_ttl_seconds: int
    cors_origins: tuple[str, ...]
    rate_limit_per_minute: int
    max_upload_bytes: int
    ml_backend: str  # "transformers" | "stub"
    embedding_model: str
    nli_model: str
    nli_class_weights: tuple[float, float, float]
    nli_max_length: int
    claim_mode: str  # "hybrid" | "nli"
    claim_threshold: float
    max_claims_per_doc: int
    passage_target_chars: int
    top_k: int
    min_retrieval_score: float
    ml_batch_size: int
    ml_device: str  # "cpu" | "cuda" | "auto"
    log_level: str
    nli_min_confidence: float = 0.0
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    gemini_timeout_seconds: float = 45.0
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"
    groq_base_url: str = "https://api.groq.com/openai/v1"
    llm_api_key: str = ""
    llm_model: str = "llama-3.3-70b-versatile"
    llm_base_url: str = "https://api.groq.com/openai/v1"
    local_llm_model_path: str = ""
    local_llm_n_ctx: int = 2048
    local_llm_threads: int = 0


_EPHEMERAL_FALLBACK_SECRET = secrets.token_urlsafe(48)


def load_settings() -> Settings:
    _load_dotenv_file(ROOT / ".env")
    raw_db = os.environ.get(
        "DATABASE_URL",
        "sqlite:///" + str((ROOT / "factmap_dev.db").resolve()).replace("\\", "/"),
    )
    jwt_secret = os.environ.get("JWT_SECRET") or os.environ.get("TOKEN_SECRET") or _EPHEMERAL_FALLBACK_SECRET
    ml_backend = os.environ.get("ML_BACKEND", "transformers").strip().lower()
    default_min_ret = "0.20" if ml_backend == "stub" else "0.45"
    min_retrieval_score = max(0.0, min(1.0, float(os.environ.get("MIN_RETRIEVAL_SCORE", default_min_ret))))
    default_nli_min_conf = "0.0" if ml_backend == "stub" else "0.62"
    nli_min_confidence = max(0.0, min(0.99, float(os.environ.get("NLI_MIN_CONFIDENCE", default_nli_min_conf))))
    return Settings(
        database_url=_normalize_database_url(raw_db),
        storage_dir=Path(os.environ.get("STORAGE_DIR", str(ROOT / "storage"))),
        jwt_secret=jwt_secret,
        jwt_algorithm=os.environ.get("JWT_ALGORITHM", "HS256"),
        jwt_ttl_seconds=int(os.environ.get("JWT_TTL_SECONDS", str(24 * 3600))),
        cors_origins=_parse_csv_list(
            os.environ.get(
                "CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000",
            )
        ),
        rate_limit_per_minute=max(1, int(os.environ.get("RATE_LIMIT_PER_MINUTE", "60"))),
        max_upload_bytes=MAX_UPLOAD_BYTES,
        ml_backend=ml_backend,
        embedding_model=os.environ.get("EMBEDDING_MODEL", "BAAI/bge-small-en-v1.5"),
        nli_model=os.environ.get("NLI_MODEL", "cross-encoder/nli-deberta-v3-xsmall"),
        nli_class_weights=_parse_class_weights(os.environ.get("NLI_CLASS_WEIGHTS", "16.0,1.5,1.0")),
        nli_max_length=max(128, int(os.environ.get("NLI_MAX_LENGTH", "320"))),
        claim_mode=os.environ.get("CLAIM_MODE", "hybrid").strip().lower(),
        claim_threshold=float(os.environ.get("CLAIM_THRESHOLD", "0.55")),
        max_claims_per_doc=int(os.environ.get("MAX_CLAIMS_PER_DOC", "12")),
        passage_target_chars=int(os.environ.get("PASSAGE_TARGET_CHARS", "420")),
        top_k=max(1, min(20, int(os.environ.get("TOP_K", "3")))),
        min_retrieval_score=min_retrieval_score,
        ml_batch_size=max(1, int(os.environ.get("ML_BATCH_SIZE", "16"))),
        ml_device=os.environ.get("ML_DEVICE", "cpu").strip().lower(),
        log_level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        nli_min_confidence=nli_min_confidence,
        gemini_api_key=os.environ.get("GEMINI_API_KEY", "").strip(),
        gemini_model=os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash",
        gemini_timeout_seconds=max(5.0, float(os.environ.get("GEMINI_TIMEOUT_SECONDS", "45.0"))),
        groq_api_key=os.environ.get("GROQ_API_KEY", "").strip(),
        groq_model=os.environ.get("GROQ_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile",
        groq_base_url=os.environ.get("GROQ_BASE_URL", "https://api.groq.com/openai/v1").strip()
        or "https://api.groq.com/openai/v1",
        llm_api_key=os.environ.get("LLM_API_KEY", "").strip(),
        llm_model=os.environ.get("LLM_MODEL", "llama-3.3-70b-versatile").strip() or "llama-3.3-70b-versatile",
        llm_base_url=os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1").strip()
        or "https://api.groq.com/openai/v1",
        local_llm_model_path=os.environ.get("LOCAL_LLM_MODEL_PATH", "").strip(),
        local_llm_n_ctx=max(1024, int(os.environ.get("LOCAL_LLM_N_CTX", "2048"))),
        local_llm_threads=max(0, int(os.environ.get("LOCAL_LLM_THREADS", "0"))),
    )


settings = load_settings()
