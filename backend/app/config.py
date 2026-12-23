from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """Runtime configuration.

    API keys are deliberately optional so the app can start and show its UI
    before credentials are configured; external calls fail with a clear error
    when the relevant key is missing.
    """

    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # DeepSeek chat / judge
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    deepseek_model: str = "deepseek-flash"
    deepseek_thinking: str = "disabled"
    deepseek_temperature: float = 0.0
    llm_max_tokens: int = 4096
    request_timeout_s: float = 120.0

    # Zhipu embedding / rerank
    zhipu_api_key: str = ""
    zhipu_base_url: str = "https://open.bigmodel.cn/api/paas/v4"
    zhipu_embedding_model: str = "embedding-3"
    zhipu_embedding_dim: int = 2048
    zhipu_embedding_batch_size: int = 64
    zhipu_rerank_model: str = "rerank"
    zhipu_rerank_return_raw_scores: bool = True
    zhipu_timeout_s: float = 60.0

    # Storage
    database_path: str = "data/runtime/app.db"

    # Chunking
    chunk_target_chars: int = 500
    chunk_max_chars: int = 800
    chunk_overlap_chars: int = 80

    # Retrieval and bounded agent
    max_search_calls: int = 3
    max_tool_attempts: int = 5
    max_query_chars: int = 500
    retrieval_top_k: int = 5
    retrieval_candidates: int = 20
    rrf_k: int = 60
    rerank_enabled: bool = True

    # Offline evaluation defaults
    judge_model: str = "deepseek-flash"
    judge_votes: int = 3
    eval_runs: int = 2

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def prompts_dir(self) -> Path:
        return self.project_root / "backend" / "app" / "prompts"

    @property
    def eval_prompts_dir(self) -> Path:
        return self.project_root / "backend" / "app" / "eval_prompts"

    @property
    def resolved_database_path(self) -> Path:
        path = Path(self.database_path)
        return path if path.is_absolute() else self.project_root / path

    @property
    def thinking_disabled(self) -> bool:
        return self.deepseek_thinking.strip().lower() in {
            "disabled",
            "off",
            "none",
            "false",
            "0",
        }


@lru_cache
def get_settings() -> Settings:
    return Settings()
