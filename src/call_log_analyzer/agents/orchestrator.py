"""Pipeline orchestrator that coordinates multi-agent execution."""

from __future__ import annotations

import logging
from typing import Any

from rich.console import Console
from rich.panel import Panel

from call_log_analyzer.agents.base import AgentContext, BaseAgent
from call_log_analyzer.core.config import AppConfig
from call_log_analyzer.models.log_entry import PipelineState

logger = logging.getLogger(__name__)
console = Console()


class Orchestrator:
    """Coordinates the execution of agents in the analysis pipeline.

    Supports two modes:
      - Full pipeline: ingest → extract → refine → index → analyze
      - Interactive: run individual agents on demand
    """

    PIPELINE_ORDER = ["ingestion", "extraction", "refinement", "search", "analysis"]

    def __init__(self, config: AppConfig):
        self.config = config
        self.context = AgentContext(config)
        self._agents: dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent):
        """Register an agent by its name."""
        self._agents[agent.name] = agent

    def run_pipeline(
        self,
        state: PipelineState,
        stages: list[str] | None = None,
        **kwargs: Any,
    ) -> PipelineState:
        """Run the full pipeline or a subset of stages."""
        stages = stages or self.PIPELINE_ORDER

        for stage_name in stages:
            agent = self._agents.get(stage_name)
            if agent is None:
                console.print(f"[yellow]Warning: agent '{stage_name}' not registered, skipping.[/]")
                continue

            console.print(Panel(f"Stage: {stage_name}", style="bold cyan"))
            state.stage = stage_name

            try:
                state = agent.run(state, **kwargs)
                console.print(f"  [green]✓ {stage_name} completed[/]")
            except Exception as e:
                error_msg = f"{stage_name} failed: {e}"
                state.errors.append(error_msg)
                console.print(f"  [red]✗ {error_msg}[/]")
                logger.exception(error_msg)
                break

        state.stage = "done"
        return state

    def run_agent(self, name: str, state: PipelineState, **kwargs: Any) -> PipelineState:
        """Run a single agent by name."""
        agent = self._agents.get(name)
        if agent is None:
            raise ValueError(f"Agent '{name}' not registered. Available: {list(self._agents)}")
        return agent.run(state, **kwargs)

    def get_agent(self, name: str) -> BaseAgent:
        """Get a registered agent by name."""
        agent = self._agents.get(name)
        if agent is None:
            raise ValueError(f"Agent '{name}' not registered.")
        return agent


def build_orchestrator(config: AppConfig) -> Orchestrator:
    """Build orchestrator with all agents registered."""
    from call_log_analyzer.agents.analysis import AnalysisAgent
    from call_log_analyzer.agents.extraction import ExtractionAgent
    from call_log_analyzer.agents.ingestion import IngestionAgent
    from call_log_analyzer.agents.refinement import RefinementAgent
    from call_log_analyzer.agents.search import SearchAgent

    orch = Orchestrator(config)
    ctx = orch.context

    orch.register(IngestionAgent(ctx))
    orch.register(ExtractionAgent(ctx))
    orch.register(RefinementAgent(ctx))
    orch.register(SearchAgent(ctx))
    orch.register(AnalysisAgent(ctx))

    return orch
