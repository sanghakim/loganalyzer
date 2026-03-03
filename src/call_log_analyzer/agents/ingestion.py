"""Ingestion Agent: Collects raw logs and converts them to structured DB entries."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from call_log_analyzer.agents.base import BaseAgent
from call_log_analyzer.models.log_entry import LogLevel, ParsedLogEntry, PipelineState

# Common timestamp patterns in log files
TIMESTAMP_PATTERNS = [
    # ISO 8601: 2024-01-15T10:30:45.123Z
    (r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)", "%Y-%m-%dT%H:%M:%S"),
    # Syslog: Jan 15 10:30:45
    (r"([A-Z][a-z]{2}\s+\d{1,2}\s+\d{2}:\d{2}:\d{2})", "%b %d %H:%M:%S"),
    # Common: 2024-01-15 10:30:45
    (r"(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}(?:\.\d+)?)", "%Y-%m-%d %H:%M:%S"),
    # Compact: 20240115 103045
    (r"(\d{8}\s+\d{6})", "%Y%m%d %H%M%S"),
]

LEVEL_PATTERN = re.compile(
    r"\b(DEBUG|INFO|NOTICE|WARN(?:ING)?|ERROR|ERR|FATAL|CRIT(?:ICAL)?|EMERG)\b", re.IGNORECASE
)

LEVEL_MAP = {
    "DEBUG": LogLevel.DEBUG,
    "INFO": LogLevel.INFO,
    "NOTICE": LogLevel.INFO,
    "WARN": LogLevel.WARN,
    "WARNING": LogLevel.WARN,
    "ERROR": LogLevel.ERROR,
    "ERR": LogLevel.ERROR,
    "FATAL": LogLevel.FATAL,
    "CRIT": LogLevel.FATAL,
    "CRITICAL": LogLevel.FATAL,
    "EMERG": LogLevel.FATAL,
}

# Pattern to extract component/module name (common formats)
COMPONENT_PATTERN = re.compile(r"\[([A-Za-z0-9_.\-]+)\]")


class IngestionAgent(BaseAgent):
    """Parses raw log files and stores structured entries in SQLite."""

    name = "ingestion"

    def run(self, state: PipelineState, **kwargs: Any) -> PipelineState:
        source_files = state.source_files
        if not source_files:
            state.errors.append("No source files provided for ingestion.")
            return state

        batch_size = self.ctx.config.ingestion.batch_size
        total_parsed = 0

        for file_path in source_files:
            path = Path(file_path)
            if not path.exists():
                self._log(f"File not found: {file_path}", "warning")
                state.errors.append(f"File not found: {file_path}")
                continue

            self._log(f"Ingesting {file_path}")
            batch: list[ParsedLogEntry] = []

            with open(path, encoding="utf-8", errors="replace") as f:
                for line_num, line in enumerate(f, start=1):
                    line = line.rstrip("\n\r")
                    if not line.strip():
                        continue

                    entry = self._parse_line(line, str(path), line_num)
                    batch.append(entry)

                    if len(batch) >= batch_size:
                        self.ctx.db.insert_parsed_logs(batch)
                        total_parsed += len(batch)
                        batch.clear()

            if batch:
                self.ctx.db.insert_parsed_logs(batch)
                total_parsed += len(batch)

            self._log(f"  Ingested {total_parsed} entries from {file_path}")

        state.total_lines_ingested = total_parsed
        state.total_entries_parsed = total_parsed
        return state

    def _parse_line(self, line: str, source_file: str, line_number: int) -> ParsedLogEntry:
        """Parse a single log line into a structured entry."""
        timestamp = self._extract_timestamp(line)
        level = self._extract_level(line)
        component = self._extract_component(line)

        # Extract the message (text remaining after timestamp/level/component)
        message = line
        if component:
            # Remove the [component] part for cleaner message
            message = COMPONENT_PATTERN.sub("", message, count=1).strip()

        return ParsedLogEntry(
            source_file=source_file,
            line_number=line_number,
            timestamp=timestamp,
            level=level,
            component=component,
            message=message,
            raw_text=line,
        )

    def _extract_timestamp(self, line: str) -> datetime | None:
        """Try to extract a timestamp from a log line."""
        for pattern, fmt in TIMESTAMP_PATTERNS:
            match = re.search(pattern, line)
            if match:
                raw_ts = match.group(1)
                try:
                    # Handle fractional seconds and timezone
                    clean = re.sub(r"\.\d+", "", raw_ts)
                    clean = re.sub(r"Z$", "", clean)
                    clean = re.sub(r"[+-]\d{2}:?\d{2}$", "", clean)
                    return datetime.strptime(clean, fmt)
                except ValueError:
                    continue
        return None

    def _extract_level(self, line: str) -> LogLevel:
        """Extract log level from a line."""
        match = LEVEL_PATTERN.search(line)
        if match:
            return LEVEL_MAP.get(match.group(1).upper(), LogLevel.UNKNOWN)
        return LogLevel.UNKNOWN

    def _extract_component(self, line: str) -> str | None:
        """Extract component/module name from a line."""
        match = COMPONENT_PATTERN.search(line)
        return match.group(1) if match else None
