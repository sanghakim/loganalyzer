"""Configuration management for Call Log Analyzer."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field


class LLMConfig(BaseModel):
    provider: str = "anthropic"
    model: str = "claude-sonnet-4-20250514"
    max_tokens: int = 4096
    temperature: float = 0.1


class DatabaseConfig(BaseModel):
    sqlite_path: str = "data/call_logs.db"


class VectorDBConfig(BaseModel):
    provider: str = "chromadb"
    persist_dir: str = "data/chroma_db"
    collection_name: str = "call_logs"
    embedding_model: str = "all-MiniLM-L6-v2"


class IngestionConfig(BaseModel):
    batch_size: int = 5000
    supported_formats: list[str] = Field(default_factory=lambda: ["text", "syslog"])


class ExtractionConfig(BaseModel):
    call_id_patterns: list[str] = Field(
        default_factory=lambda: [
            r"(?i)call[_\-\s]?id[:\s=]+([A-Za-z0-9\-_]+)",
            r"(?i)session[_\-\s]?id[:\s=]+([A-Za-z0-9\-_]+)",
        ]
    )


class RefinementConfig(BaseModel):
    noise_patterns: list[str] = Field(
        default_factory=lambda: [
            r"^\s*$",
            r"^---+$",
            r"^\*{3,}$",
            r"DEBUG.*heartbeat",
        ]
    )


class SearchConfig(BaseModel):
    top_k: int = 10
    similarity_threshold: float = 0.7


class AnalysisConfig(BaseModel):
    max_reference_cases: int = 5
    summary_max_tokens: int = 2048


class AppConfig(BaseModel):
    llm: LLMConfig = Field(default_factory=LLMConfig)
    database: DatabaseConfig = Field(default_factory=DatabaseConfig)
    vector_db: VectorDBConfig = Field(default_factory=VectorDBConfig)
    ingestion: IngestionConfig = Field(default_factory=IngestionConfig)
    extraction: ExtractionConfig = Field(default_factory=ExtractionConfig)
    refinement: RefinementConfig = Field(default_factory=RefinementConfig)
    search: SearchConfig = Field(default_factory=SearchConfig)
    analysis: AnalysisConfig = Field(default_factory=AnalysisConfig)


def load_config(config_path: str | None = None) -> AppConfig:
    """Load configuration from YAML file, with environment variable overrides."""
    if config_path is None:
        config_path = os.environ.get(
            "CLA_CONFIG", str(Path(__file__).parent.parent.parent.parent / "config" / "default.yaml")
        )

    config_file = Path(config_path)
    if config_file.exists():
        with open(config_file) as f:
            raw = yaml.safe_load(f) or {}
        return AppConfig(**raw)

    return AppConfig()
