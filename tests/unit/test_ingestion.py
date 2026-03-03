"""Tests for the Ingestion Agent."""

import tempfile
from pathlib import Path

from call_log_analyzer.agents.base import AgentContext
from call_log_analyzer.agents.ingestion import IngestionAgent
from call_log_analyzer.core.config import AppConfig
from call_log_analyzer.models.log_entry import PipelineState


def _make_context(tmp_dir: str) -> AgentContext:
    config = AppConfig()
    config.database.sqlite_path = str(Path(tmp_dir) / "test.db")
    config.vector_db.persist_dir = str(Path(tmp_dir) / "chroma")
    return AgentContext(config)


SAMPLE_LOG = """\
2024-03-15 09:00:01.123 INFO [CallManager] Call initiated. call_id=CALL-001
2024-03-15 09:00:02.000 ERROR [Signaling] Timeout. call_id=CALL-001
2024-03-15 09:00:03.000 WARN [RTP] Packet loss. call_id=CALL-002
"""


def test_ingest_parses_log_lines():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)
        agent = IngestionAgent(ctx)

        log_file = Path(tmp) / "test.log"
        log_file.write_text(SAMPLE_LOG)

        state = PipelineState(source_files=[str(log_file)])
        state = agent.run(state)

        assert state.total_lines_ingested == 3
        entries = ctx.db.get_parsed_logs()
        assert len(entries) == 3
        assert entries[0].level.value == "INFO"
        assert entries[1].level.value == "ERROR"
        assert entries[2].level.value == "WARN"


def test_ingest_extracts_timestamps():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)
        agent = IngestionAgent(ctx)

        log_file = Path(tmp) / "test.log"
        log_file.write_text(SAMPLE_LOG)

        state = PipelineState(source_files=[str(log_file)])
        agent.run(state)

        entries = ctx.db.get_parsed_logs()
        assert entries[0].timestamp is not None
        assert entries[0].timestamp.hour == 9
        assert entries[0].timestamp.minute == 0


def test_ingest_extracts_components():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)
        agent = IngestionAgent(ctx)

        log_file = Path(tmp) / "test.log"
        log_file.write_text(SAMPLE_LOG)

        state = PipelineState(source_files=[str(log_file)])
        agent.run(state)

        entries = ctx.db.get_parsed_logs()
        assert entries[0].component == "CallManager"
        assert entries[1].component == "Signaling"
        assert entries[2].component == "RTP"


def test_ingest_missing_file():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)
        agent = IngestionAgent(ctx)

        state = PipelineState(source_files=["/nonexistent/file.log"])
        state = agent.run(state)

        assert len(state.errors) > 0
