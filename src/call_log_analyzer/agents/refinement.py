"""Refinement Agent: Cleans noise and transforms context (Time, Call ID, Cell) → (When, Who, Where)."""

from __future__ import annotations

import re
from typing import Any

from call_log_analyzer.agents.base import BaseAgent
from call_log_analyzer.models.log_entry import PipelineState, RefinedLogEntry


class RefinementAgent(BaseAgent):
    """Cleans log noise and reprocesses context into semantic fields.

    Transforms: (Time, Call ID, Cell/Component) → (When, Who, Where)
    Builds a context string suitable for embedding.
    """

    name = "refinement"

    def run(self, state: PipelineState, **kwargs: Any) -> PipelineState:
        self._log("Starting log refinement")

        noise_patterns = [
            re.compile(p) for p in self.ctx.config.refinement.noise_patterns
        ]

        offset = 0
        batch_size = 5000
        total_refined = 0
        total_filtered = 0

        while True:
            entries = self.ctx.db.get_parsed_logs(limit=batch_size, offset=offset)
            if not entries:
                break

            refined_batch: list[RefinedLogEntry] = []
            for entry in entries:
                # Noise filtering
                if self._is_noise(entry.raw_text, noise_patterns):
                    total_filtered += 1
                    continue

                refined = RefinedLogEntry(
                    original_id=entry.id,
                    when=entry.timestamp,
                    who=entry.call_id or entry.session_id or "unknown",
                    where=entry.component or "unknown",
                    what=self._clean_message(entry.message),
                    level=entry.level,
                    context=self._build_context(entry),
                )
                refined_batch.append(refined)

            if refined_batch:
                self.ctx.db.insert_refined_logs(refined_batch)
                total_refined += len(refined_batch)

            offset += batch_size

        self._log(f"  Refined: {total_refined}, Filtered out: {total_filtered}")
        return state

    def _is_noise(self, text: str, patterns: list[re.Pattern]) -> bool:
        """Check if a log line matches any noise pattern."""
        return any(p.search(text) for p in patterns)

    def _clean_message(self, message: str) -> str:
        """Clean a log message: remove redundant whitespace, control chars."""
        # Remove ANSI escape codes
        cleaned = re.sub(r"\x1b\[[0-9;]*m", "", message)
        # Collapse whitespace
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        return cleaned

    def _build_context(self, entry) -> str:
        """Build a context string suitable for embedding/search.

        Format: "[LEVEL] When: <timestamp> | Who: <call_id> | Where: <component> | <message>"
        """
        parts = []
        parts.append(f"[{entry.level.value}]")

        if entry.timestamp:
            parts.append(f"When: {entry.timestamp.strftime('%Y-%m-%d %H:%M:%S')}")

        call_id = entry.call_id or entry.session_id or "unknown"
        parts.append(f"Who: {call_id}")

        if entry.component:
            parts.append(f"Where: {entry.component}")

        parts.append(entry.message)

        return " | ".join(parts)
