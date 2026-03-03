"""Search Agent: Builds VectorDB index and enables natural language log search."""

from __future__ import annotations

from typing import Any

from call_log_analyzer.agents.base import BaseAgent
from call_log_analyzer.models.log_entry import PipelineState, SearchResult


class SearchAgent(BaseAgent):
    """Indexes refined logs into ChromaDB and provides semantic search.

    Two operations:
      - index: Build/update the vector store from refined logs
      - query: Search logs using natural language
    """

    name = "search"

    def run(self, state: PipelineState, **kwargs: Any) -> PipelineState:
        mode = kwargs.get("mode", "index")

        if mode == "index":
            self._index_logs(state)
        elif mode == "query":
            query = state.search_query or kwargs.get("query", "")
            if query:
                state.search_results = self.query(query, kwargs.get("top_k"))
            else:
                state.errors.append("No search query provided")
        elif mode == "both":
            self._index_logs(state)
            query = state.search_query or kwargs.get("query", "")
            if query:
                state.search_results = self.query(query, kwargs.get("top_k"))

        return state

    def _index_logs(self, state: PipelineState):
        """Index all refined logs into the vector store."""
        self._log("Indexing refined logs into VectorDB")

        offset = 0
        batch_size = 5000
        total_indexed = 0

        while True:
            entries = self.ctx.db.get_refined_logs(limit=batch_size, offset=offset)
            if not entries:
                break

            added = self.ctx.vector_store.add_entries(entries)
            total_indexed += added
            offset += batch_size

        self._log(f"  Indexed {total_indexed} entries (total in DB: {self.ctx.vector_store.count()})")

    def query(
        self,
        query_text: str,
        top_k: int | None = None,
        call_id_filter: str | None = None,
    ) -> list[SearchResult]:
        """Search logs with natural language query."""
        k = top_k or self.ctx.config.search.top_k

        where = None
        if call_id_filter:
            where = {"who": call_id_filter}

        results = self.ctx.vector_store.search(query=query_text, top_k=k, where=where)

        # Filter by similarity threshold
        threshold = self.ctx.config.search.similarity_threshold
        return [r for r in results if r.score >= threshold]
