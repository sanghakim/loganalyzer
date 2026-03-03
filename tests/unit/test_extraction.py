"""Tests for the Extraction Agent."""

import tempfile
from pathlib import Path

from call_log_analyzer.agents.base import AgentContext
from call_log_analyzer.agents.extraction import ExtractionAgent
from call_log_analyzer.agents.ingestion import IngestionAgent
from call_log_analyzer.core.config import AppConfig
from call_log_analyzer.models.log_entry import PipelineState


def _make_context(tmp_dir: str) -> AgentContext:
    config = AppConfig()
    config.database.sqlite_path = str(Path(tmp_dir) / "test.db")
    config.vector_db.persist_dir = str(Path(tmp_dir) / "chroma")
    return AgentContext(config)


SAMPLE_LOG = """\
2024-03-15 09:00:01 INFO [CallManager] Call initiated. call_id=CALL-001
2024-03-15 09:00:02 ERROR [Signaling] Timeout. call_id=CALL-001
2024-03-15 09:00:03 WARN [RTP] Packet loss. call_id=CALL-002
2024-03-15 09:00:04 INFO [System] Heartbeat ok.
"""


def test_extraction_finds_call_ids():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)

        # First ingest
        log_file = Path(tmp) / "test.log"
        log_file.write_text(SAMPLE_LOG)

        ingest = IngestionAgent(ctx)
        state = PipelineState(source_files=[str(log_file)])
        state = ingest.run(state)

        # Then extract
        extract = ExtractionAgent(ctx)
        state = extract.run(state)

        assert "CALL-001" in state.call_ids
        assert "CALL-002" in state.call_ids
        assert len(state.call_ids) == 2


def test_extraction_with_session_id():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)

        log_file = Path(tmp) / "test.log"
        log_file.write_text("2024-01-01 10:00:00 INFO session_id=SES-999 Connected\n")

        ingest = IngestionAgent(ctx)
        state = PipelineState(source_files=[str(log_file)])
        state = ingest.run(state)

        # Need to match session_id pattern - update call_id from session_id
        extract = ExtractionAgent(ctx)
        state = extract.run(state)

        # The default patterns include session_id matching
        entries = ctx.db.get_parsed_logs()
        assert len(entries) == 1
