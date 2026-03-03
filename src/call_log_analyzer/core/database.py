"""SQLite database manager for structured log storage."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Generator

from call_log_analyzer.core.config import DatabaseConfig
from call_log_analyzer.models.log_entry import LogLevel, ParsedLogEntry, RefinedLogEntry


class Database:
    """SQLite database for storing parsed and refined log entries."""

    def __init__(self, config: DatabaseConfig):
        self.db_path = Path(config.sqlite_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self):
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS parsed_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_file TEXT NOT NULL,
                    line_number INTEGER NOT NULL,
                    timestamp TEXT,
                    level TEXT DEFAULT 'UNKNOWN',
                    call_id TEXT,
                    session_id TEXT,
                    component TEXT,
                    message TEXT,
                    raw_text TEXT NOT NULL,
                    metadata TEXT DEFAULT '{}'
                );

                CREATE TABLE IF NOT EXISTS refined_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    original_id INTEGER NOT NULL,
                    "when" TEXT,
                    who TEXT DEFAULT '',
                    "where" TEXT DEFAULT '',
                    what TEXT DEFAULT '',
                    level TEXT DEFAULT 'UNKNOWN',
                    context TEXT DEFAULT '',
                    metadata TEXT DEFAULT '{}',
                    FOREIGN KEY (original_id) REFERENCES parsed_logs(id)
                );

                CREATE TABLE IF NOT EXISTS analysis_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    call_id TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    summary TEXT,
                    root_cause TEXT,
                    action_items TEXT,
                    confidence REAL DEFAULT 0.0,
                    raw_analysis TEXT
                );

                CREATE INDEX IF NOT EXISTS idx_parsed_call_id ON parsed_logs(call_id);
                CREATE INDEX IF NOT EXISTS idx_parsed_level ON parsed_logs(level);
                CREATE INDEX IF NOT EXISTS idx_parsed_timestamp ON parsed_logs(timestamp);
                CREATE INDEX IF NOT EXISTS idx_refined_who ON refined_logs(who);
                CREATE INDEX IF NOT EXISTS idx_analysis_call_id ON analysis_history(call_id);
                """
            )

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def insert_parsed_logs(self, entries: list[ParsedLogEntry]) -> int:
        """Insert parsed log entries in batch. Returns count inserted."""
        import json

        with self._connect() as conn:
            conn.executemany(
                """INSERT INTO parsed_logs
                   (source_file, line_number, timestamp, level, call_id, session_id,
                    component, message, raw_text, metadata)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        e.source_file,
                        e.line_number,
                        e.timestamp.isoformat() if e.timestamp else None,
                        e.level.value,
                        e.call_id,
                        e.session_id,
                        e.component,
                        e.message,
                        e.raw_text,
                        json.dumps(e.metadata),
                    )
                    for e in entries
                ],
            )
        return len(entries)

    def insert_refined_logs(self, entries: list[RefinedLogEntry]) -> int:
        """Insert refined log entries in batch."""
        import json

        with self._connect() as conn:
            conn.executemany(
                """INSERT INTO refined_logs
                   (original_id, "when", who, "where", what, level, context, metadata)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    (
                        e.original_id,
                        e.when.isoformat() if e.when else None,
                        e.who,
                        e.where,
                        e.what,
                        e.level.value,
                        e.context,
                        json.dumps(e.metadata),
                    )
                    for e in entries
                ],
            )
        return len(entries)

    def get_parsed_logs(
        self,
        call_id: str | None = None,
        level: str | None = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> list[ParsedLogEntry]:
        """Query parsed logs with optional filters."""
        import json

        query = "SELECT * FROM parsed_logs WHERE 1=1"
        params: list = []
        if call_id:
            query += " AND call_id = ?"
            params.append(call_id)
        if level:
            query += " AND level = ?"
            params.append(level)
        query += " ORDER BY id LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            ParsedLogEntry(
                id=r["id"],
                source_file=r["source_file"],
                line_number=r["line_number"],
                timestamp=datetime.fromisoformat(r["timestamp"]) if r["timestamp"] else None,
                level=LogLevel(r["level"]),
                call_id=r["call_id"],
                session_id=r["session_id"],
                component=r["component"],
                message=r["message"],
                raw_text=r["raw_text"],
                metadata=json.loads(r["metadata"]) if r["metadata"] else {},
            )
            for r in rows
        ]

    def get_distinct_call_ids(self) -> list[str]:
        """Get all distinct call IDs."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT call_id FROM parsed_logs WHERE call_id IS NOT NULL ORDER BY call_id"
            ).fetchall()
        return [r["call_id"] for r in rows]

    def get_refined_logs(
        self, who: str | None = None, limit: int = 1000, offset: int = 0
    ) -> list[RefinedLogEntry]:
        """Query refined logs."""
        import json

        query = "SELECT * FROM refined_logs WHERE 1=1"
        params: list = []
        if who:
            query += " AND who = ?"
            params.append(who)
        query += " ORDER BY id LIMIT ? OFFSET ?"
        params.extend([limit, offset])

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            RefinedLogEntry(
                id=r["id"],
                original_id=r["original_id"],
                when=datetime.fromisoformat(r["when"]) if r["when"] else None,
                who=r["who"],
                where=r["where"],
                what=r["what"],
                level=LogLevel(r["level"]),
                context=r["context"],
                metadata=json.loads(r["metadata"]) if r["metadata"] else {},
            )
            for r in rows
        ]

    def save_analysis(self, call_id: str, summary: str, root_cause: str,
                      action_items: list[str], confidence: float, raw_analysis: str):
        """Save an analysis result to history."""
        import json

        with self._connect() as conn:
            conn.execute(
                """INSERT INTO analysis_history
                   (call_id, created_at, summary, root_cause, action_items, confidence, raw_analysis)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    call_id,
                    datetime.now().isoformat(),
                    summary,
                    root_cause,
                    json.dumps(action_items),
                    confidence,
                    raw_analysis,
                ),
            )

    def get_analysis_history(self, call_id: str | None = None) -> list[dict]:
        """Get past analysis results."""
        import json

        query = "SELECT * FROM analysis_history"
        params: list = []
        if call_id:
            query += " WHERE call_id = ?"
            params.append(call_id)
        query += " ORDER BY created_at DESC"

        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            {
                "id": r["id"],
                "call_id": r["call_id"],
                "created_at": r["created_at"],
                "summary": r["summary"],
                "root_cause": r["root_cause"],
                "action_items": json.loads(r["action_items"]) if r["action_items"] else [],
                "confidence": r["confidence"],
                "raw_analysis": r["raw_analysis"],
            }
            for r in rows
        ]

    def get_stats(self) -> dict:
        """Get database statistics."""
        with self._connect() as conn:
            parsed_count = conn.execute("SELECT COUNT(*) as c FROM parsed_logs").fetchone()["c"]
            refined_count = conn.execute("SELECT COUNT(*) as c FROM refined_logs").fetchone()["c"]
            call_id_count = conn.execute(
                "SELECT COUNT(DISTINCT call_id) as c FROM parsed_logs WHERE call_id IS NOT NULL"
            ).fetchone()["c"]
            error_count = conn.execute(
                "SELECT COUNT(*) as c FROM parsed_logs WHERE level IN ('ERROR', 'FATAL')"
            ).fetchone()["c"]
            analysis_count = conn.execute(
                "SELECT COUNT(*) as c FROM analysis_history"
            ).fetchone()["c"]

        return {
            "parsed_logs": parsed_count,
            "refined_logs": refined_count,
            "distinct_call_ids": call_id_count,
            "error_entries": error_count,
            "analysis_history": analysis_count,
        }
