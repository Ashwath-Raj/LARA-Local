from pathlib import Path
from typing import Optional, List
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field, AliasChoices

ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    PROJECT_NAME: str = "LARA Runtime (Local Edition)"
    VERSION: str = "1.0.0-local"
    ENVIRONMENT: str = Field(
        default="local",
        validation_alias=AliasChoices("ENVIRONMENT", "APP_ENV"),
        description="local, development, test",
    )
    APP_HOST: str = Field(default="127.0.0.1")
    APP_PORT: int = Field(default=8000)
    FRONTEND_PORT: int = Field(default=5173)
    LOG_LEVEL: str = Field(default="INFO", description="DEBUG, INFO, WARNING, ERROR")

    # Local Storage Paths
    LARA_DATA_DIR: str = Field(default=str(ROOT / "data" / "local"))
    LARA_UPLOAD_DIR: str = Field(default=str(ROOT / "data" / "local" / "uploads"))

    # Security & Sessions
    SECRET_KEY: Optional[str] = Field(default=None, description="HMAC signing key for local runtime")
    SESSION_COOKIE_NAME: str = "lara_session"
    SESSION_MAX_AGE_SECONDS: int = Field(
        default=86400,
        validation_alias=AliasChoices("SESSION_MAX_AGE_SECONDS", "LOCAL_SESSION_MAX_AGE_SECONDS"),
    )
    LOCAL_ADMIN_ENABLED: bool = Field(default=True)
    COOKIE_SECURE: bool = False  # False for localhost HTTP
    COOKIE_SAMESITE: str = "lax"
    DEMO_PASSWORD: str = Field(default="demo-password", description="Fallback password for unit tests only")
    CORS_ALLOWED_ORIGINS: List[str] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8000",
            "http://127.0.0.1:8000",
        ],
        description="Explicit allowed CORS origins for localhost.",
    )

    # Model Providers (Local Ollama default, optional Gemini Developer API)
    LLM_PROVIDER: str = Field(default="ollama", description="ollama or gemini")
    OLLAMA_BASE_URL: str = Field(default="http://127.0.0.1:11434")
    OLLAMA_MODEL: str = Field(default="gemma4:e2b-it-q4_K_M")
    OLLAMA_TIMEOUT_SECONDS: float = Field(default=180.0)

    GEMINI_API_KEY: str = Field(default="", description="Optional Gemini Developer API key (never exposed)")
    GEMINI_MODEL: str = Field(default="gemini-3.8-flash")
    GEMINI_TIMEOUT_SECONDS: float = Field(default=90.0)

    # RAG & Uploads
    RAG_MAX_RESULTS: int = Field(default=8)
    RAG_MIN_RELEVANCE: float = Field(default=0.10)
    MAX_UPLOAD_SIZE_MB: int = Field(default=20)
    MAX_UPLOAD_SIZE_BYTES: int = Field(default=20 * 1024 * 1024)
    ALLOWED_UPLOAD_MIME_TYPES: List[str] = Field(
        default_factory=lambda: [
            "application/pdf",
            "text/plain",
            "text/markdown",
            "application/json",
        ]
    )

    # Sandbox (disabled in local edition)
    GOBOXD_BASE_URL: str = Field(default="http://127.0.0.1:8081")
    GOBOXD_INTERNAL_AUTH_TOKEN: Optional[str] = Field(default=None)
    GOBOXD_TIMEOUT_SECONDS: float = 15.0
    GOBOXD_KILL_SWITCH: bool = Field(default=True, description="Disabled in local edition (fail closed)")
    GOBOXD_TLS_CA_CERT_PATH: Optional[str] = None
    GOBOXD_TLS_CLIENT_CERT_PATH: Optional[str] = None
    GOBOXD_TLS_CLIENT_KEY_PATH: Optional[str] = None
    SANDBOX_MAX_WALL_TIME_S: int = 10
    SANDBOX_MAX_MEMORY_KB: int = 1048576
    SANDBOX_MAX_PROCESSES: int = 100
    SANDBOX_MAX_OUTPUT_BYTES: int = 65536
    SANDBOX_ALLOWED_LANGUAGES: List[str] = Field(default_factory=lambda: ["py3", "cpp", "c"])

    # Graph Traversal Limits
    GRAPH_MAX_DEPTH: int = 5
    GRAPH_MAX_PATHS: int = 50
    GRAPH_CACHE_TTL_SECONDS: int = 300

    # Task Orchestration Limits
    TASK_TIMEOUT_SECONDS: int = 180
    MAX_REQUEST_BODY_BYTES: int = 1048576

    def get_secret_key(self) -> str:
        if self.SECRET_KEY:
            return self.SECRET_KEY
        return "lara-local-development-key-minimum-32-chars"

    def get_goboxd_token(self) -> str:
        return self.GOBOXD_INTERNAL_AUTH_TOKEN or "local-disabled-sandbox-token"

    def resolved_data_dir(self) -> Path:
        p = Path(self.LARA_DATA_DIR)
        if not p.is_absolute():
            p = (ROOT / p).resolve()
        return p

    def resolved_upload_dir(self) -> Path:
        p = Path(self.LARA_UPLOAD_DIR)
        if not p.is_absolute():
            p = (ROOT / p).resolve()
        return p

    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    def is_gemini_configured(self) -> bool:
        return bool(self.GEMINI_API_KEY and self.GEMINI_API_KEY.strip())


settings = Settings()
