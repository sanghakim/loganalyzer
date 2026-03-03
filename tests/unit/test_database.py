"""Tests for the Database module."""

import tempfile
from datetime import datetime
from pathlib import Path

from call_log_analyzer.core.config import DatabaseConfig
from call_log_analyzer.core.database import Database
from call_log_analyzer.models.log_entry import LogLevel, ParsedLogEntry


def test_db_creation():
    with tempfile.TemporaryDirectory() as tmp:
        config = DatabaseConfig(sqlite_path=str(Path(tmp) / "test.db"))
        db = Database(config)
        stats = db.get_stats()
        assert stats["parsed_logs"] == 0


def test_insert_and_query():
    with tempfile.TemporaryDirectory() as tmp:
        config = DatabaseConfig(sqlite_path=str(Path(tmp) / "test.db"))
        db = Database(config)

        entries = [
            ParsedLogEntry(
                source_file="test.log",
                line_number=1,
                timestamp=datetime(2024, 3, 15, 9, 0, 1),
                level=LogLevel.ERROR,
                call_id="CALL-001",
                component="Signaling",
                message="Timeout",
                raw_text="2024-03-15 09:00:01 ERROR [Signaling] Timeout call_id=CALL-001",
            ),
            ParsedLogEntry(
                source_file="test.log",
                line_number=2,
                timestamp=datetime(2024, 3, 15, 9, 0, 2),
                level=LogLevel.INFO,
                call_id="CALL-002",
                component="RTP",
                message="Connected",
                raw_text="2024-03-15 09:00:02 INFO [RTP] Connected call_id=CALL-002",
            ),
        ]

        count = db.insert_parsed_logs(entries)
        assert count == 2

        results = db.get_parsed_logs(call_id="CALL-001")
        assert len(results) == 1
        assert results[0].level == LogLevel.ERROR

        call_ids = db.get_distinct_call_ids()
        assert "CALL-001" in call_ids
        assert "CALL-002" in call_ids


def test_stats():
    with tempfile.TemporaryDirectory() as tmp:
        config = DatabaseConfig(sqlite_path=str(Path(tmp) / "test.db"))
        db = Database(config)

        entries = [
            ParsedLogEntry(
                source_file="test.log",
                line_number=1,
                level=LogLevel.ERROR,
                call_id="CALL-001",
                message="Error",
                raw_text="ERROR",
            ),
        ]
        db.insert_parsed_logs(entries)

        stats = db.get_stats()
        assert stats["parsed_logs"] == 1
        assert stats["error_entries"] == 1
