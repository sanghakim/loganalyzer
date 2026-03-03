"""Base agent class for the multi-agent system."""

from __future__ import annotations

import abc
import logging
from typing import Any

from call_log_analyzer.core.config import AppConfig
from call_log_analyzer.core.database import Database
from call_log_analyzer.core.llm_client import LLMClient
from call_log_analyzer.core.vector_store import VectorStore
from call_log_analyzer.models.log_entry import PipelineState

logger = logging.getLogger(__name__)


class AgentContext:
    """Shared context / resources available to all agents."""

    def __init__(self, config: AppConfig):
        self.config = config
        self.db = Database(config.database)
        self.llm = LLMClient(config.llm)
        self.vector_store = VectorStore(config.vector_db)


class BaseAgent(abc.ABC):
    """Abstract base class for all agents."""

    name: str = "base"

    def __init__(self, context: AgentContext):
        self.ctx = context
        self.logger = logging.getLogger(f"agent.{self.name}")

    @abc.abstractmethod
    def run(self, state: PipelineState, **kwargs: Any) -> PipelineState:
        """Execute the agent's task. Returns updated pipeline state."""
        ...

    def _log(self, msg: str, level: str = "info"):
        getattr(self.logger, level)(f"[{self.name}] {msg}")
