"""Extraction Agent: Uses LLM to generate filter code and classifies logs by Call ID."""

from __future__ import annotations

import json
import re
from typing import Any

from call_log_analyzer.agents.base import BaseAgent
from call_log_analyzer.models.log_entry import PipelineState


class ExtractionAgent(BaseAgent):
    """Extracts Call IDs from parsed logs and classifies entries by call.

    Two-phase approach:
      1. Uses configured regex patterns to find Call IDs.
      2. For unmatched entries, asks LLM to identify and generate extraction patterns.
    """

    name = "extraction"

    def run(self, state: PipelineState, **kwargs: Any) -> PipelineState:
        self._log("Starting Call ID extraction")

        # Phase 1: Regex-based extraction
        patterns = [re.compile(p) for p in self.ctx.config.extraction.call_id_patterns]
        updated = self._regex_extract(patterns)
        self._log(f"  Phase 1 (regex): {updated} entries matched")

        # Phase 2: LLM-assisted extraction for unmatched entries
        unmatched_sample = self._get_unmatched_sample(limit=50)
        if unmatched_sample:
            new_patterns = self._llm_discover_patterns(unmatched_sample)
            if new_patterns:
                extra_updated = self._regex_extract(new_patterns)
                self._log(f"  Phase 2 (LLM-discovered patterns): {extra_updated} entries matched")
                updated += extra_updated

        # Collect call IDs
        state.call_ids = self.ctx.db.get_distinct_call_ids()
        self._log(f"  Found {len(state.call_ids)} distinct Call IDs")
        return state

    def _regex_extract(self, patterns: list[re.Pattern]) -> int:
        """Apply regex patterns to extract Call IDs from raw_text."""
        updated = 0
        offset = 0
        batch_size = 5000

        while True:
            entries = self.ctx.db.get_parsed_logs(limit=batch_size, offset=offset)
            if not entries:
                break

            with self.ctx.db._connect() as conn:
                for entry in entries:
                    if entry.call_id:
                        continue  # Already has a Call ID

                    for pattern in patterns:
                        match = pattern.search(entry.raw_text)
                        if match:
                            call_id = match.group(1)
                            conn.execute(
                                "UPDATE parsed_logs SET call_id = ? WHERE id = ?",
                                (call_id, entry.id),
                            )
                            updated += 1
                            break

            offset += batch_size

        return updated

    def _get_unmatched_sample(self, limit: int = 50) -> list[str]:
        """Get a sample of log lines without Call IDs."""
        with self.ctx.db._connect() as conn:
            rows = conn.execute(
                "SELECT raw_text FROM parsed_logs WHERE call_id IS NULL LIMIT ?",
                (limit,),
            ).fetchall()
        return [r["raw_text"] for r in rows]

    def _llm_discover_patterns(self, samples: list[str]) -> list[re.Pattern]:
        """Ask LLM to discover additional Call ID patterns from sample logs."""
        sample_text = "\n".join(samples[:30])

        prompt = f"""Analyze these log lines and identify any patterns that could represent
a Call ID, Session ID, Transaction ID, or similar unique identifier for a call/session.

Log samples:
---
{sample_text}
---

Return a JSON array of regex patterns (Python-compatible) that can capture these IDs.
Each pattern should have exactly one capture group for the ID value.
Only include patterns you're confident about. If you find none, return an empty array.

Example output: ["call_id=(\\\\w+)", "SID:(\\\\d+)"]"""

        try:
            response = self.ctx.llm.ask_structured(prompt)
            raw_patterns = json.loads(response)
            if isinstance(raw_patterns, list):
                compiled = []
                for p in raw_patterns:
                    try:
                        compiled.append(re.compile(p))
                    except re.error:
                        continue
                return compiled
        except (json.JSONDecodeError, Exception) as e:
            self._log(f"LLM pattern discovery failed: {e}", "warning")

        return []
