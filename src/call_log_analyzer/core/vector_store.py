"""ChromaDB vector store for semantic log search."""

from __future__ import annotations

from pathlib import Path

import chromadb
from chromadb.config import Settings

from call_log_analyzer.core.config import VectorDBConfig
from call_log_analyzer.models.log_entry import RefinedLogEntry, SearchResult


class VectorStore:
    """ChromaDB-based vector store for semantic search over logs."""

    def __init__(self, config: VectorDBConfig):
        self.config = config
        persist_dir = Path(config.persist_dir)
        persist_dir.mkdir(parents=True, exist_ok=True)

        self._client = chromadb.PersistentClient(
            path=str(persist_dir),
            settings=Settings(anonymized_telemetry=False),
        )
        self._collection = self._client.get_or_create_collection(
            name=config.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    def add_entries(self, entries: list[RefinedLogEntry]) -> int:
        """Add refined log entries to the vector store."""
        if not entries:
            return 0

        ids = [str(e.id or e.original_id) for e in entries]
        documents = [e.context for e in entries]
        metadatas = [
            {
                "original_id": e.original_id,
                "who": e.who,
                "where": e.where,
                "what": e.what,
                "level": e.level.value,
                "when": e.when.isoformat() if e.when else "",
            }
            for e in entries
        ]

        # Batch in chunks of 5000 (ChromaDB limit)
        batch_size = 5000
        added = 0
        for i in range(0, len(ids), batch_size):
            batch_ids = ids[i : i + batch_size]
            batch_docs = documents[i : i + batch_size]
            batch_meta = metadatas[i : i + batch_size]
            self._collection.upsert(
                ids=batch_ids,
                documents=batch_docs,
                metadatas=batch_meta,
            )
            added += len(batch_ids)

        return added

    def search(self, query: str, top_k: int = 10, where: dict | None = None) -> list[SearchResult]:
        """Semantic search over stored log entries."""
        kwargs: dict = {
            "query_texts": [query],
            "n_results": min(top_k, self._collection.count() or 1),
        }
        if where:
            kwargs["where"] = where

        if self._collection.count() == 0:
            return []

        results = self._collection.query(**kwargs)

        search_results = []
        if results and results["ids"] and results["ids"][0]:
            for idx, doc_id in enumerate(results["ids"][0]):
                meta = results["metadatas"][0][idx] if results["metadatas"] else {}
                distance = results["distances"][0][idx] if results["distances"] else 1.0
                score = 1.0 - distance  # cosine distance → similarity

                search_results.append(
                    SearchResult(
                        entry_id=int(doc_id),
                        context=results["documents"][0][idx] if results["documents"] else "",
                        score=score,
                        call_id=meta.get("who", ""),
                        when=meta.get("when", ""),
                        who=meta.get("who", ""),
                        where=meta.get("where", ""),
                    )
                )

        return search_results

    def count(self) -> int:
        """Return the number of entries in the vector store."""
        return self._collection.count()

    def reset(self):
        """Delete and recreate the collection."""
        self._client.delete_collection(self.config.collection_name)
        self._collection = self._client.get_or_create_collection(
            name=self.config.collection_name,
            metadata={"hnsw:space": "cosine"},
        )
