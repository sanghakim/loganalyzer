"""Analysis Agent: References historical cases to analyze target logs and derive root cause + actions."""

from __future__ import annotations

import json
from typing import Any

from call_log_analyzer.agents.base import BaseAgent
from call_log_analyzer.models.log_entry import (
    AnalysisResult,
    PipelineState,
    SimilarCase,
)


class AnalysisAgent(BaseAgent):
    """Analyzes target call logs by referencing similar historical cases.

    1. Gathers target call's logs
    2. Searches VectorDB for similar historical cases
    3. Retrieves past analysis results for those cases
    4. Uses LLM to perform root cause analysis with historical context
    5. Produces action items and stores the result
    """

    name = "analysis"

    def run(self, state: PipelineState, **kwargs: Any) -> PipelineState:
        target_call_id = state.target_call_id or kwargs.get("call_id")
        if not target_call_id:
            state.errors.append("No target call ID provided for analysis.")
            return state

        self._log(f"Analyzing call: {target_call_id}")

        # Step 1: Gather target call's logs
        target_logs = self.ctx.db.get_parsed_logs(call_id=target_call_id, limit=500)
        if not target_logs:
            state.errors.append(f"No logs found for call ID: {target_call_id}")
            return state

        target_summary = self._summarize_logs(target_logs)

        # Step 2: Find similar historical cases via VectorDB
        error_entries = [e for e in target_logs if e.level.value in ("ERROR", "FATAL")]
        search_text = " ".join(e.message for e in (error_entries or target_logs[:20]))
        similar_results = self.ctx.vector_store.search(
            query=search_text[:2000],
            top_k=self.ctx.config.analysis.max_reference_cases * 3,
        )

        # Deduplicate by call_id (exclude the target itself)
        seen_calls: set[str] = set()
        reference_call_ids: list[str] = []
        for r in similar_results:
            cid = r.call_id or r.who
            if cid and cid != target_call_id and cid not in seen_calls:
                seen_calls.add(cid)
                reference_call_ids.append(cid)
            if len(reference_call_ids) >= self.ctx.config.analysis.max_reference_cases:
                break

        # Step 3: Retrieve past analysis results for reference cases
        similar_cases: list[SimilarCase] = []
        reference_context = ""
        for ref_id in reference_call_ids:
            history = self.ctx.db.get_analysis_history(call_id=ref_id)
            if history:
                latest = history[0]
                similar_cases.append(
                    SimilarCase(
                        call_id=ref_id,
                        similarity_score=0.0,
                        summary=latest.get("summary", ""),
                        resolution="; ".join(latest.get("action_items", [])),
                    )
                )
                reference_context += (
                    f"\n--- Reference Case: {ref_id} ---\n"
                    f"Summary: {latest.get('summary', 'N/A')}\n"
                    f"Root Cause: {latest.get('root_cause', 'N/A')}\n"
                    f"Actions: {', '.join(latest.get('action_items', []))}\n"
                )

        # Step 4: LLM Root Cause Analysis
        analysis_result = self._llm_analyze(
            target_call_id, target_summary, reference_context
        )
        analysis_result.similar_cases = similar_cases

        # Step 5: Store result
        self.ctx.db.save_analysis(
            call_id=target_call_id,
            summary=analysis_result.summary,
            root_cause=analysis_result.root_cause,
            action_items=analysis_result.action_items,
            confidence=analysis_result.confidence,
            raw_analysis=analysis_result.raw_analysis,
        )

        state.analysis_result = analysis_result
        self._log(f"  Analysis complete. Confidence: {analysis_result.confidence}")
        return state

    def _summarize_logs(self, logs) -> str:
        """Create a textual summary of log entries for LLM consumption."""
        lines = []
        for entry in logs[:200]:  # Limit for token budget
            ts = entry.timestamp.strftime("%H:%M:%S") if entry.timestamp else "??:??:??"
            lines.append(f"[{ts}] [{entry.level.value}] [{entry.component or '?'}] {entry.message}")
        return "\n".join(lines)

    def _llm_analyze(
        self, call_id: str, target_summary: str, reference_context: str
    ) -> AnalysisResult:
        """Use Claude to perform root cause analysis."""
        system = (
            "You are an expert telecom/network call log analyst. "
            "Analyze the target call's logs, referencing similar historical cases when available. "
            "Provide precise root cause analysis and actionable remediation steps."
        )

        ref_section = ""
        if reference_context:
            ref_section = f"""
## Similar Historical Cases
{reference_context}

Use these past cases as reference. If the current issue matches a known pattern,
note the similarity and leverage past resolutions.
"""

        prompt = f"""## Target Call Analysis
Call ID: {call_id}

### Log Summary
{target_summary}
{ref_section}
## Instructions
Analyze the target call's logs and produce a JSON response with:
- "summary": Brief summary of what happened in this call (1-2 sentences)
- "root_cause": The most likely root cause of any issues (1-2 sentences)
- "action_items": Array of specific remediation steps (2-5 items)
- "confidence": Your confidence in the analysis (0.0 to 1.0)

Respond ONLY with valid JSON."""

        try:
            raw = self.ctx.llm.ask(prompt, system=system)
            # Try to extract JSON from the response
            raw_clean = raw.strip()
            if raw_clean.startswith("```"):
                raw_clean = raw_clean.split("\n", 1)[1].rsplit("```", 1)[0].strip()

            data = json.loads(raw_clean)
            return AnalysisResult(
                target_call_id=call_id,
                summary=data.get("summary", ""),
                root_cause=data.get("root_cause", ""),
                action_items=data.get("action_items", []),
                confidence=float(data.get("confidence", 0.5)),
                raw_analysis=raw,
            )
        except (json.JSONDecodeError, Exception) as e:
            self._log(f"LLM analysis parse error: {e}", "warning")
            return AnalysisResult(
                target_call_id=call_id,
                summary="Analysis could not be parsed.",
                root_cause="See raw analysis.",
                action_items=["Review raw analysis output manually."],
                confidence=0.0,
                raw_analysis=raw if "raw" in dir() else str(e),
            )
