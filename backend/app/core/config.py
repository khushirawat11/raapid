"""Settings from environment variables only. No secrets in source."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[3]
load_dotenv(ROOT / ".env")


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


def _bool(name: str, default: bool) -> bool:
    return _env(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    app_env: str = field(default_factory=lambda: _env("APP_ENV", "local"))
    log_level: str = field(default_factory=lambda: _env("LOG_LEVEL", "INFO"))

    # LLM
    llm_provider: str = field(default_factory=lambda: _env("LLM_PROVIDER", "mock"))      # mock | anthropic
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "claude-opus-5-5"))
    anthropic_api_key: str = field(default_factory=lambda: _env("ANTHROPIC_API_KEY", ""))
    gemini_api_key: str = field(default_factory=lambda: _env("GEMINI_API_KEY", ""))
    # Free-tier limits (AI Studio dashboard, user-confirmed): 3.5-flash-lite 15 RPM / 500 RPD; 3.8-flash 5 RPM / 20 RPD.
    gemini_model: str = field(default_factory=lambda: _env("GEMINI_MODEL", "gemini-3.5-flash-lite"))
    prompt_version: str = field(default_factory=lambda: _env("PROMPT_VERSION", "v2"))
    llm_timeout_s: float = field(default_factory=lambda: float(_env("LLM_TIMEOUT_S", "90")))
    llm_max_repair_attempts: int = field(default_factory=lambda: int(_env("LLM_MAX_REPAIR_ATTEMPTS", "2")))
    llm_max_transport_retries: int = field(default_factory=lambda: int(_env("LLM_MAX_TRANSPORT_RETRIES", "3")))
    backoff_base_s: float = field(default_factory=lambda: float(_env("BACKOFF_BASE_S", "0.5")))
    backoff_max_s: float = field(default_factory=lambda: float(_env("BACKOFF_MAX_S", "4")))

    # Embeddings / retrieval
    embedding_provider: str = field(default_factory=lambda: _env("EMBEDDING_PROVIDER", "fastembed"))
    embedding_model: str = field(default_factory=lambda: _env("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"))
    embedding_cache_dir: str = field(default_factory=lambda: _env("EMBEDDING_CACHE_DIR", str(ROOT / ".cache" / "fastembed")))
    hybrid_alpha: float = field(default_factory=lambda: float(_env("HYBRID_ALPHA", "0.5")))
    # baseline = normalised query only (default). union = EXPERIMENTAL: also retrieve on the verifiable concept label for
    # condition questions and merge the hits (see docs). Never changes the threshold.
    retrieval_strategy: str = field(default_factory=lambda: _env("RETRIEVAL_STRATEGY", "baseline"))
    chunk_size: int = field(default_factory=lambda: int(_env("CHUNK_SIZE_CHARS", "450")))
    chunk_overlap: int = field(default_factory=lambda: int(_env("CHUNK_OVERLAP_CHARS", "120")))
    chunk_mode: str = field(default_factory=lambda: _env("CHUNK_MODE", "window"))          # window (default) | sentence (experimental)
    sentences_per_chunk: int = field(default_factory=lambda: int(_env("SENTENCES_PER_CHUNK", "1")))
    top_k: int = field(default_factory=lambda: int(_env("TOP_K", "6")))
    # None -> use the calibrated value for the active embedder from data/reference/thresholds.json
    similarity_threshold: Optional[float] = field(default_factory=lambda: float(_env("SIMILARITY_THRESHOLD", "")) if _env("SIMILARITY_THRESHOLD", "") else None)

    # Tools
    tool_timeout_s: float = field(default_factory=lambda: float(_env("TOOL_TIMEOUT_S", "2.0")))
    rate_limit_max_wait_s: float = field(default_factory=lambda: float(_env("RATE_LIMIT_MAX_WAIT_S", "90")))
    tool_max_retries: int = field(default_factory=lambda: int(_env("TOOL_MAX_RETRIES", "1")))

    # Safety / ops
    # Fault injection is a local demonstration feature. It defaults on outside production and off in production.
    enable_fault_injection: bool = field(default_factory=lambda: _bool("ENABLE_FAULT_INJECTION", _env("APP_ENV", "local").lower() not in {"production", "prod"}))
    allowed_origins: str = field(default_factory=lambda: _env("ALLOWED_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"))
    allowed_origin_regex: str = field(default_factory=lambda: _env("ALLOWED_ORIGIN_REGEX", ""))
    allow_public_live_llm: bool = field(default_factory=lambda: _bool("ALLOW_PUBLIC_LIVE_LLM", False))
    rate_limit_enabled: bool = field(default_factory=lambda: _bool("RATE_LIMIT_ENABLED", True))
    rate_limit_analyze_per_min: int = field(default_factory=lambda: int(_env("RATE_LIMIT_ANALYZE_PER_MIN", "30")))
    rate_limit_eval_per_min: int = field(default_factory=lambda: int(_env("RATE_LIMIT_EVAL_PER_MIN", "4")))
    rate_limit_other_post_per_min: int = field(default_factory=lambda: int(_env("RATE_LIMIT_OTHER_POST_PER_MIN", "60")))
    trust_proxy: bool = field(default_factory=lambda: _bool("TRUST_PROXY", False))

    # Document uploads (PDF). Off by default: there is no authentication, so uploads are a local-development feature.
    uploads_enabled: bool = field(default_factory=lambda: _bool("UPLOADS_ENABLED", False))
    upload_max_bytes: int = field(default_factory=lambda: int(_env("UPLOAD_MAX_BYTES", str(5 * 1024 * 1024))))
    upload_max_pages: int = field(default_factory=lambda: int(_env("UPLOAD_MAX_PAGES", "50")))
    upload_max_text_chars: int = field(default_factory=lambda: int(_env("UPLOAD_MAX_TEXT_CHARS", "200000")))
    upload_timeout_s: float = field(default_factory=lambda: float(_env("UPLOAD_TIMEOUT_S", "20")))

    # Paths
    data_dir: Path = field(default_factory=lambda: Path(_env("DATA_DIR", str(ROOT / "data"))))
    prompts_dir: Path = field(default_factory=lambda: Path(_env("PROMPTS_DIR", str(ROOT / "prompts"))))
    eval_dir: Path = field(default_factory=lambda: Path(_env("EVAL_DIR", str(ROOT / "evaluations"))))
    db_path: Path = field(default_factory=lambda: Path(_env("DB_PATH", str(ROOT / "data" / "clinsure.db"))))
    upload_dir: Path = field(default_factory=lambda: Path(_env("UPLOAD_DIR", str(ROOT / "data" / "uploads"))))

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "prod"}

    @property
    def origin_list(self) -> list:
        return [o.strip() for o in self.allowed_origins.split(",") if o.strip()]

    def validate(self) -> None:
        """Fail fast, with a safe message, on configuration that is invalid or unsafe. Raises ConfigError."""
        errs = []
        if self.llm_provider not in {"mock", "gemini", "anthropic"}:
            errs.append(f"LLM_PROVIDER must be 'mock', 'gemini' or 'anthropic' (got {self.llm_provider!r})")
        if self.llm_provider == "gemini" and not self.gemini_api_key:
            errs.append("LLM_PROVIDER=gemini requires GEMINI_API_KEY (set it in the backend environment, never in code)")
        if self.llm_provider == "anthropic" and not self.anthropic_api_key:
            errs.append("LLM_PROVIDER=anthropic requires ANTHROPIC_API_KEY (set it in the environment, never in code)")
        if self.embedding_provider not in {"hashing", "fastembed", "hybrid", "sentence-transformers"}:
            errs.append(f"EMBEDDING_PROVIDER is not recognised ({self.embedding_provider!r})")
        if not 80 <= self.chunk_size <= 4000:
            errs.append("CHUNK_SIZE_CHARS must be between 80 and 4000")
        if not 0 <= self.chunk_overlap < self.chunk_size:
            errs.append("CHUNK_OVERLAP_CHARS must be >= 0 and smaller than CHUNK_SIZE_CHARS")
        if self.retrieval_strategy not in {"baseline", "union", "p2b"}:
            errs.append(f"RETRIEVAL_STRATEGY is not recognised ({self.retrieval_strategy!r})")
        if not 1 <= self.top_k <= 20:
            errs.append("TOP_K must be between 1 and 20")
        if self.similarity_threshold is not None and not 0.0 <= self.similarity_threshold <= 1.0:
            errs.append("SIMILARITY_THRESHOLD must be between 0 and 1")
        if not 0.0 < self.hybrid_alpha < 1.0:
            errs.append("HYBRID_ALPHA must be strictly between 0 and 1")
        if min(self.llm_timeout_s, self.tool_timeout_s) <= 0 or self.llm_max_repair_attempts < 0 or self.llm_max_transport_retries < 0:
            errs.append("timeouts must be positive and retry budgets non-negative")
        if self.llm_max_repair_attempts > 5 or self.llm_max_transport_retries > 6:
            errs.append("retry budgets are capped (repairs <= 5, transport retries <= 6)")
        if self.is_production:
            if not self.origin_list and not self.allowed_origin_regex:
                errs.append("production requires ALLOWED_ORIGINS (the deployed frontend URL)")
            for o in self.origin_list:
                if o == "*" or not o.startswith("https://"):
                    errs.append(f"production ALLOWED_ORIGINS must be explicit https origins (rejected {o!r})")
            rx = self.allowed_origin_regex
            if rx and not (rx.startswith("^https://") and rx.endswith("$") and ".*" not in rx):
                errs.append("ALLOWED_ORIGIN_REGEX must be anchored (^https://...$) and must not contain '.*'")
            if self.llm_provider != "mock" and not self.allow_public_live_llm:
                errs.append("refusing to expose a live LLM on an unauthenticated public deployment; set "
                            "ALLOW_PUBLIC_LIVE_LLM=true only if access is restricted another way")
            if self.enable_fault_injection:
                errs.append("ENABLE_FAULT_INJECTION must be false in production: fault injection is a local demonstration feature")
            if not self.rate_limit_enabled:
                errs.append("RATE_LIMIT_ENABLED must be true in production")
        if self.uploads_enabled and self.is_production:
            errs.append("UPLOADS_ENABLED must be false in production: uploads have no authentication and may contain PHI")
        if not 1024 <= self.upload_max_bytes <= 20 * 1024 * 1024:
            errs.append("UPLOAD_MAX_BYTES must be between 1 KiB and 20 MiB")
        if not 1 <= self.upload_max_pages <= 200:
            errs.append("UPLOAD_MAX_PAGES must be between 1 and 200")
        if errs:
            from .errors import ConfigError
            raise ConfigError("; ".join(errs))

    @property
    def documents_dir(self) -> Path:
        return self.data_dir / "synthetic_documents"

    @property
    def reference_dir(self) -> Path:
        return self.data_dir / "reference"

    @property
    def terminology_dir(self) -> Path:
        """Official ICD-10-CM FY2027 snapshot (P2D). Verified against its manifest before use."""
        return self.data_dir / "terminology" / "icd10cm" / "fy2027"

    @property
    def active_llm_model(self) -> str:
        return {"gemini": self.gemini_model, "mock": "mock-deterministic-v1"}.get(self.llm_provider, self.llm_model)

    @property
    def llm_is_mock(self) -> bool:
        return self.llm_provider == "mock"


def get_settings() -> Settings:
    return Settings()
