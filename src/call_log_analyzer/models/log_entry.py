"""Data models for call log entries and analysis results."""

from __future__ import annotations

import enum
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class LogLevel(str, enum.Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARN = "WARN"
    ERROR = "ERROR"
    FATAL = "FATAL"
    UNKNOWN = "UNKNOWN"


class RawLogEntry(BaseModel):
    """A single raw log line before processing."""

    line_number: int
    raw_text: str
    source_file: str
    timestamp_raw: str | None = None


class ParsedLogEntry(BaseModel):
    """A structured log entry after parsing."""

    id: int | None = None
    source_file: str
    line_number: int
    timestamp: datetime | None = None
    level: LogLevel = LogLevel.UNKNOWN
    call_id: str | None = None
    session_id: str | None = None
    component: str | None = None
    message: str = ""
    raw_text: str = ""
    metadata: dict[str, Any] = Field(default_factory=dict)


class RefinedLogEntry(BaseModel):
    """A refined log entry with semantic context (When, Who, Where)."""

    id: int | None = None
    original_id: int
    when: datetime | None = None
    who: str = ""  # Call ID / Session ID
    where: str = ""  # Component / Cell / Node
    what: str = ""  # Cleaned message
    level: LogLevel = LogLevel.UNKNOWN
    context: str = ""  # Assembled context for embedding
    metadata: dict[str, Any] = Field(default_factory=dict)


class CallGroup(BaseModel):
    """A group of log entries belonging to the same call."""

    call_id: str
    entries: list[ParsedLogEntry] = Field(default_factory=list)
    start_time: datetime | None = None
    end_time: datetime | None = None
    entry_count: int = 0
    has_errors: bool = False
    summary: str = ""


class SearchResult(BaseModel):
    """A search result from VectorDB."""

    entry_id: int
    context: str
    score: float
    call_id: str = ""
    when: str = ""
    who: str = ""
    where: str = ""


class AnalysisResult(BaseModel):
    """Root cause analysis result."""

    target_call_id: str
    summary: str = ""
    root_cause: str = ""
    action_items: list[str] = Field(default_factory=list)
    similar_cases: list[SimilarCase] = Field(default_factory=list)
    confidence: float = 0.0
    raw_analysis: str = ""


class SimilarCase(BaseModel):
    """A similar historical case."""

    call_id: str
    similarity_score: float
    summary: str = ""
    resolution: str = ""


# Rebuild AnalysisResult to resolve forward reference
AnalysisResult.model_rebuild()


class PipelineState(BaseModel):
    """Shared state passed between agents in the pipeline."""

    source_files: list[str] = Field(default_factory=list)
    total_lines_ingested: int = 0
    total_entries_parsed: int = 0
    call_ids: list[str] = Field(default_factory=list)
    target_call_id: str | None = None
    search_query: str | None = None
    search_results: list[SearchResult] = Field(default_factory=list)
    analysis_result: AnalysisResult | None = None
    errors: list[str] = Field(default_factory=list)
    stage: str = "init"
