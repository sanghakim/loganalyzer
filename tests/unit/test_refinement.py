"""Tests for the Refinement Agent."""

import tempfile
from pathlib import Path

from call_log_analyzer.agents.base import AgentContext
from call_log_analyzer.agents.extraction import ExtractionAgent
from call_log_analyzer.agents.ingestion import IngestionAgent
from call_log_analyzer.agents.refinement import RefinementAgent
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
2024-03-15 09:00:03 DEBUG [System] heartbeat ok
---
"""


def test_refinement_filters_noise():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)

        log_file = Path(tmp) / "test.log"
        log_file.write_text(SAMPLE_LOG)

        # Ingest → Extract → Refine
        state = PipelineState(source_files=[str(log_file)])
        state = IngestionAgent(ctx).run(state)
        state = ExtractionAgent(ctx).run(state)
        state = RefinementAgent(ctx).run(state)

        refined = ctx.db.get_refined_logs()
        # "heartbeat" and "---" lines should be filtered out
        assert len(refined) == 2


def test_refinement_builds_context():
    with tempfile.TemporaryDirectory() as tmp:
        ctx = _make_context(tmp)

        log_file = Path(tmp) / "test.log"
        log_file.write_text(
            "2024-03-15 09:00:01 ERROR [Signaling] SIP 408 Timeout. call_id=CALL-001\n"
        )

        state = PipelineState(source_files=[str(log_file)])
        state = IngestionAgent(ctx).run(state)
        state = ExtractionAgent(ctx).run(state)
        state = RefinementAgent(ctx).run(state)

        refined = ctx.db.get_refined_logs()
        assert len(refined) == 1
        assert "ERROR" in refined[0].context
        assert "CALL-001" in refined[0].context
        assert "Signaling" in refined[0].context
