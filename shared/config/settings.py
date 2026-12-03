"""Centralized Application Settings using Pydantic Settings with file-based secret support."""

import os
from pathlib import Path
from typing import List, Optional

from pydantic import Field, model_validator

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
except ImportError:
    from pydantic import BaseSettings
    SettingsConfigDict = None


_INSECURE_DEFAULT_SECRETS = {
    "",
    "postgres_secure_pass",
    "your_secure_postgres_password_here",
    "sk-litellm-master-key",
    "sk-litellm-master-key-change-me",
    "your_gemini_api_key_here",
}


def _read_secret_file(env_var: str) -> Optional[str]:
    """Read secret from `<ENV_VAR>_FILE` if present (Docker/Kubernetes secret mount)."""
    file_path = os.getenv(f"{env_var}_FILE")
    if file_path:
        p = Path(file_path)
        if p.is_file():
            return p.read_text(encoding="utf-8").strip()
    return None


class Settings(BaseSettings):
    """Unified application settings loaded from environment, secret files, or .env file."""

    # General
    app_env: str = Field(default="development", alias="APP_ENV")
    app_name: str = Field(default="ai-invoice-auditor", alias="APP_NAME")
    log_level: str = Field(default="INFO", alias="LOG_LEVEL")
    debug: bool = Field(default=False, alias="DEBUG")

    # API Security & Limits
    api_auth_key: Optional[str] = Field(default=None, alias="API_AUTH_KEY")
    cors_allowed_origins: str = Field(
        default="http://localhost:8501,http://127.0.0.1:8501",
        alias="CORS_ALLOWED_ORIGINS",
    )
    max_upload_size_mb: int = Field(default=25, alias="MAX_UPLOAD_SIZE_MB")
    allowed_upload_extensions: str = Field(
        default=".pdf,.docx,.png,.jpg,.jpeg,.tiff",
        alias="ALLOWED_UPLOAD_EXTENSIONS",
    )
    rate_limit_rpm: int = Field(default=60, alias="RATE_LIMIT_RPM")

    # PostgreSQL
    postgres_host: str = Field(default="localhost", alias="POSTGRES_HOST")
    postgres_port: int = Field(default=5432, alias="POSTGRES_PORT")
    postgres_db: str = Field(default="invoice_auditor", alias="POSTGRES_DB")
    postgres_user: str = Field(default="invoice_user", alias="POSTGRES_USER")
    postgres_password: str = Field(default="postgres_secure_pass", alias="POSTGRES_PASSWORD")
    postgres_connect_timeout: int = Field(default=5, alias="POSTGRES_CONNECT_TIMEOUT")
    postgres_pool_min_size: int = Field(default=1, alias="POSTGRES_POOL_MIN_SIZE")
    postgres_pool_max_size: int = Field(default=10, alias="POSTGRES_POOL_MAX_SIZE")

    @property
    def postgres_dsn(self) -> str:
        return (
            f"postgresql://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    # Redis
    redis_host: str = Field(default="localhost", alias="REDIS_HOST")
    redis_port: int = Field(default=6379, alias="REDIS_PORT")
    redis_password: Optional[str] = Field(default=None, alias="REDIS_PASSWORD")
    redis_url: str = Field(default="redis://localhost:6379/0", alias="REDIS_URL")
    redis_timeout_seconds: int = Field(default=3, alias="REDIS_TIMEOUT_SECONDS")
    translation_cache_ttl: int = Field(default=86400, alias="TRANSLATION_CACHE_TTL_SECONDS")
    rag_cache_ttl: int = Field(default=3600, alias="RAG_CACHE_TTL")

    # Qdrant
    qdrant_host: str = Field(default="localhost", alias="QDRANT_HOST")
    qdrant_port: int = Field(default=6333, alias="QDRANT_PORT")
    qdrant_collection: str = Field(default="invoice_embeddings", alias="QDRANT_COLLECTION")
    qdrant_top_k: int = Field(default=5, alias="QDRANT_TOP_K")

    @property
    def qdrant_url(self) -> str:
        return f"http://{self.qdrant_host}:{self.qdrant_port}"

    # LiteLLM Gateway & Multi-Provider Resilience
    litellm_base_url: str = Field(default="http://localhost:4000", alias="LITELLM_BASE_URL")
    litellm_master_key: str = Field(default="sk-litellm-master-key", alias="LITELLM_MASTER_KEY")
    litellm_timeout_seconds: int = Field(default=30, alias="LITELLM_TIMEOUT_SECONDS")
    llm_fallback_enabled: bool = Field(default=True, alias="LLM_FALLBACK_ENABLED")
    litellm_model_reasoning: str = Field(default="invoice-reasoning", alias="LITELLM_MODEL_REASONING")
    litellm_model_translation: str = Field(default="invoice-translation", alias="LITELLM_MODEL_TRANSLATION")
    litellm_model_rag: str = Field(default="rag-generation", alias="LITELLM_MODEL_RAG")
    litellm_model_evaluation: str = Field(default="rag-evaluation", alias="LITELLM_MODEL_EVALUATION")
    litellm_model_tool_calling: str = Field(default="invoice-tool-calling", alias="LITELLM_MODEL_TOOL_CALLING")
    litellm_model_vision: str = Field(default="invoice-vision", alias="LITELLM_MODEL_VISION")
    litellm_model_embedding: str = Field(default="invoice-embedding", alias="LITELLM_MODEL_EMBEDDING")

    # Zero-Cost Policy, Budgets & Cooldowns
    llm_free_tier_only: bool = Field(default=True, alias="LLM_FREE_TIER_ONLY")
    llm_max_upstream_attempts: int = Field(default=3, alias="LLM_MAX_UPSTREAM_ATTEMPTS")
    llm_max_calls_per_invoice: int = Field(default=6, alias="LLM_MAX_CALLS_PER_INVOICE")
    llm_max_calls_per_workflow: int = Field(default=8, alias="LLM_MAX_CALLS_PER_WORKFLOW")
    llm_max_tokens_per_call: int = Field(default=2048, alias="LLM_MAX_TOKENS_PER_CALL")
    llm_max_input_chars: int = Field(default=16000, alias="LLM_MAX_INPUT_CHARS")
    llm_cooldown_rate_limit_seconds: int = Field(default=60, alias="LLM_COOLDOWN_RATE_LIMIT_SECONDS")
    llm_cooldown_quota_exhausted_seconds: int = Field(default=3600, alias="LLM_COOLDOWN_QUOTA_EXHAUSTED_SECONDS")
    llm_cooldown_provider_error_seconds: int = Field(default=120, alias="LLM_COOLDOWN_PROVIDER_ERROR_SECONDS")
    require_durable_checkpointer: bool = Field(default=False, alias="REQUIRE_DURABLE_CHECKPOINTER")
    models_config_path: str = Field(default="configs/models.yaml", alias="MODELS_CONFIG_PATH")

    # HTTP Client Resilience
    http_max_retries: int = Field(default=3, alias="HTTP_MAX_RETRIES")
    http_retry_backoff_base: float = Field(default=0.5, alias="HTTP_RETRY_BACKOFF_BASE")
    a2a_timeout_seconds: int = Field(default=90, alias="A2A_TIMEOUT_SECONDS")
    mcp_timeout_seconds: int = Field(default=60, alias="MCP_TIMEOUT_SECONDS")

    # Background Invoice Processing & Recovery
    invoice_worker_concurrency: int = Field(default=2, alias="INVOICE_WORKER_CONCURRENCY")
    invoice_processing_timeout_seconds: int = Field(default=300, alias="INVOICE_PROCESSING_TIMEOUT_SECONDS")
    invoice_lock_ttl_seconds: int = Field(default=300, alias="INVOICE_LOCK_TTL_SECONDS")

    # Provider API Keys (Gemini primary; Groq & OpenRouter optional)
    gemini_api_key: Optional[str] = Field(default=None, alias="GEMINI_API_KEY")
    groq_api_key: Optional[str] = Field(default=None, alias="GROQ_API_KEY")
    openrouter_api_key: Optional[str] = Field(default=None, alias="OPENROUTER_API_KEY")

    # LangFuse Observability
    langfuse_enabled: bool = Field(default=False, alias="LANGFUSE_ENABLED")
    langfuse_host: str = Field(default="https://cloud.langfuse.com", alias="LANGFUSE_HOST")
    langfuse_base_url: Optional[str] = Field(default=None, alias="LANGFUSE_BASE_URL")
    langfuse_public_key: Optional[str] = Field(default=None, alias="LANGFUSE_PUBLIC_KEY")
    langfuse_secret_key: Optional[str] = Field(default=None, alias="LANGFUSE_SECRET_KEY")

    # Guardrails (RAI)
    rai_enabled: bool = Field(default=True, alias="RAI_ENABLED")
    rai_violence_enabled: bool = Field(default=True, alias="RAI_VIOLENCE_ENABLED")
    rai_violence_threshold: float = Field(default=0.5, alias="RAI_VIOLENCE_THRESHOLD")
    rai_prompt_injection_enabled: bool = Field(default=True, alias="RAI_PROMPT_INJECTION_ENABLED")

    # RAG Settings
    rag_score_threshold: float = Field(default=0.70, alias="RAG_SCORE_THRESHOLD")
    rag_max_retries: int = Field(default=3, alias="RAG_MAX_RETRIES")

    # A2A Agent URLs
    translation_agent_url: str = Field(default="http://localhost:9001", alias="TRANSLATION_AGENT_URL")
    business_validation_agent_url: str = Field(default="http://localhost:9002", alias="BUSINESS_VALIDATION_AGENT_URL")
    reporting_agent_url: str = Field(default="http://localhost:9003", alias="REPORTING_AGENT_URL")

    # MCP Server URLs
    document_mcp_url: str = Field(default="http://localhost:8101", alias="DOCUMENT_MCP_URL")
    translation_mcp_url: str = Field(default="http://localhost:8102", alias="TRANSLATION_MCP_URL")
    validation_mcp_url: str = Field(default="http://localhost:8103", alias="VALIDATION_MCP_URL")
    rag_mcp_url: str = Field(default="http://localhost:8104", alias="RAG_MCP_URL")
    reporting_mcp_url: str = Field(default="http://localhost:8105", alias="REPORTING_MCP_URL")

    # Mock ERP
    mock_erp_url: str = Field(default="http://localhost:8001", alias="MOCK_ERP_URL")

    # File Storage Paths
    incoming_dir: str = Field(default="/tmp/storage/incoming", alias="INCOMING_DIR")
    processed_dir: str = Field(default="/tmp/storage/processed", alias="PROCESSED_DIR")
    reports_dir: str = Field(default="/tmp/storage/reports", alias="REPORTS_DIR")
    validation_rules_path: str = Field(default="configs/rules.yaml", alias="VALIDATION_RULES_PATH")
    prompts_path: str = Field(default="configs/prompts.yaml", alias="PROMPTS_PATH")

    @property
    def is_production(self) -> bool:
        return self.app_env.strip().lower() == "production"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.cors_allowed_origins.split(",") if o.strip()]

    @property
    def allowed_extensions_set(self) -> set:
        return {
            ext.strip().lower() if ext.strip().startswith(".") else f".{ext.strip().lower()}"
            for ext in self.allowed_upload_extensions.split(",")
            if ext.strip()
        }

    @model_validator(mode="after")
    def _load_file_secrets(self) -> "Settings":
        """Override sensitive fields from *_FILE environment variables when mounted."""
        secret_map = {
            "postgres_password": "POSTGRES_PASSWORD",
            "redis_password": "REDIS_PASSWORD",
            "litellm_master_key": "LITELLM_MASTER_KEY",
            "gemini_api_key": "GEMINI_API_KEY",
            "groq_api_key": "GROQ_API_KEY",
            "openrouter_api_key": "OPENROUTER_API_KEY",
            "api_auth_key": "API_AUTH_KEY",
            "langfuse_secret_key": "LANGFUSE_SECRET_KEY",
        }
        for attr, env_name in secret_map.items():
            val = _read_secret_file(env_name)
            if val:
                setattr(self, attr, val)
        return self

    def validate_startup(self) -> List[str]:
        """Validate configuration at startup. Raises ValueError on fatal misconfiguration."""
        warnings: List[str] = []
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if self.log_level.upper() not in valid_levels:
            raise ValueError(f"Invalid LOG_LEVEL '{self.log_level}'. Must be one of {sorted(valid_levels)}.")

        if self.is_production:
            if self.debug:
                raise ValueError("DEBUG mode must be disabled when APP_ENV=production.")
            if self.postgres_password in _INSECURE_DEFAULT_SECRETS:
                raise ValueError("POSTGRES_PASSWORD must be set to a strong non-default secret in production.")
            if self.litellm_master_key in _INSECURE_DEFAULT_SECRETS:
                raise ValueError("LITELLM_MASTER_KEY must be set to a strong non-default secret in production.")
            if "*" in self.cors_origins_list:
                warnings.append("CORS_ALLOWED_ORIGINS contains '*' in production; restrict to explicit origins.")
            if not self.api_auth_key:
                warnings.append("API_AUTH_KEY is not set; orchestrator API endpoints are unauthenticated.")
        return warnings

    if SettingsConfigDict is not None:
        model_config = SettingsConfigDict(
            env_file=".env",
            env_file_encoding="utf-8",
            extra="ignore",
        )
    else:
        class Config:
            env_file = ".env"
            extra = "ignore"


_settings: Optional[Settings] = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reset_settings_cache() -> None:
    """Clear cached settings instance (useful for tests)."""
    global _settings
    _settings = None
