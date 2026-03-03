"""CLI interface for Call Log Analyzer."""

from __future__ import annotations

import logging
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from call_log_analyzer.agents.orchestrator import build_orchestrator
from call_log_analyzer.core.config import load_config
from call_log_analyzer.models.log_entry import PipelineState

console = Console()


def _setup_logging(verbose: bool):
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
        datefmt="%H:%M:%S",
    )


@click.group()
@click.option("--config", "config_path", default=None, help="Path to config YAML file.")
@click.option("-v", "--verbose", is_flag=True, help="Enable verbose logging.")
@click.pass_context
def cli(ctx, config_path: str | None, verbose: bool):
    """Call Log Analyzer (CLA) - LLM-powered multi-agent log analysis."""
    _setup_logging(verbose)
    ctx.ensure_object(dict)
    ctx.obj["config"] = load_config(config_path)


@cli.command()
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True))
@click.pass_context
def ingest(ctx, files: tuple[str, ...]):
    """Ingest raw log files into the structured database."""
    orch = build_orchestrator(ctx.obj["config"])
    state = PipelineState(source_files=list(files))
    state = orch.run_agent("ingestion", state)
    console.print(f"[green]Ingested {state.total_lines_ingested} log entries.[/]")


@cli.command()
@click.pass_context
def extract(ctx):
    """Extract and classify logs by Call ID."""
    orch = build_orchestrator(ctx.obj["config"])
    state = PipelineState()
    state = orch.run_agent("extraction", state)
    console.print(f"[green]Found {len(state.call_ids)} distinct Call IDs.[/]")


@cli.command()
@click.pass_context
def refine(ctx):
    """Refine logs: remove noise and transform context."""
    orch = build_orchestrator(ctx.obj["config"])
    state = PipelineState()
    state = orch.run_agent("refinement", state)
    console.print("[green]Refinement complete.[/]")


@cli.command()
@click.option("--reset", is_flag=True, help="Reset vector store before indexing.")
@click.pass_context
def index(ctx, reset: bool):
    """Build the VectorDB index from refined logs."""
    orch = build_orchestrator(ctx.obj["config"])
    if reset:
        orch.context.vector_store.reset()
        console.print("[yellow]Vector store reset.[/]")
    state = PipelineState()
    state = orch.run_agent("search", state, mode="index")
    count = orch.context.vector_store.count()
    console.print(f"[green]Indexed. VectorDB contains {count} entries.[/]")


@cli.command()
@click.argument("query")
@click.option("-k", "--top-k", default=10, help="Number of results.")
@click.option("--call-id", default=None, help="Filter by Call ID.")
@click.pass_context
def search(ctx, query: str, top_k: int, call_id: str | None):
    """Search logs using natural language."""
    orch = build_orchestrator(ctx.obj["config"])
    search_agent = orch.get_agent("search")
    results = search_agent.query(query, top_k=top_k, call_id_filter=call_id)

    if not results:
        console.print("[yellow]No results found.[/]")
        return

    table = Table(title=f"Search Results for: '{query}'")
    table.add_column("Score", style="cyan", width=8)
    table.add_column("Call ID", style="green", width=15)
    table.add_column("Where", width=15)
    table.add_column("Context", style="white")

    for r in results:
        table.add_row(
            f"{r.score:.3f}",
            r.call_id or r.who,
            r.where,
            r.context[:120] + "..." if len(r.context) > 120 else r.context,
        )

    console.print(table)


@cli.command()
@click.argument("call_id")
@click.pass_context
def analyze(ctx, call_id: str):
    """Analyze a specific call with LLM-powered root cause analysis."""
    orch = build_orchestrator(ctx.obj["config"])
    state = PipelineState(target_call_id=call_id)
    state = orch.run_agent("analysis", state)

    result = state.analysis_result
    if not result:
        console.print("[red]Analysis failed. Check errors.[/]")
        return

    console.print(Panel(result.summary, title="Summary", style="bold"))
    console.print(Panel(result.root_cause, title="Root Cause", style="bold red"))

    if result.action_items:
        console.print("\n[bold]Action Items:[/]")
        for i, action in enumerate(result.action_items, 1):
            console.print(f"  {i}. {action}")

    if result.similar_cases:
        console.print("\n[bold]Similar Historical Cases:[/]")
        for case in result.similar_cases:
            console.print(f"  - [{case.call_id}] {case.summary}")

    console.print(f"\n[dim]Confidence: {result.confidence:.0%}[/]")


@cli.command()
@click.argument("files", nargs=-1, required=True, type=click.Path(exists=True))
@click.option("--target", default=None, help="Target Call ID to analyze (auto-detect if not set).")
@click.pass_context
def pipeline(ctx, files: tuple[str, ...], target: str | None):
    """Run the full analysis pipeline: ingest → extract → refine → index → analyze."""
    orch = build_orchestrator(ctx.obj["config"])
    state = PipelineState(source_files=list(files))

    if target:
        state.target_call_id = target

    # Run stages up to search
    stages = ["ingestion", "extraction", "refinement", "search"]
    state = orch.run_pipeline(state, stages=stages)

    if state.errors:
        console.print("[red]Pipeline encountered errors:[/]")
        for e in state.errors:
            console.print(f"  - {e}")
        return

    # If target specified, run analysis
    if state.target_call_id:
        state = orch.run_agent("analysis", state)
        if state.analysis_result:
            console.print(Panel(state.analysis_result.summary, title="Analysis Result"))
    else:
        # Show available call IDs
        call_ids = state.call_ids or orch.context.db.get_distinct_call_ids()
        console.print(f"\n[green]Pipeline complete. Found {len(call_ids)} Call IDs.[/]")
        if call_ids:
            console.print("Use [bold]cla analyze <CALL_ID>[/] to analyze a specific call.")


@cli.command()
@click.pass_context
def stats(ctx):
    """Show database statistics."""
    orch = build_orchestrator(ctx.obj["config"])
    db_stats = orch.context.db.get_stats()
    vec_count = orch.context.vector_store.count()

    table = Table(title="Call Log Analyzer Statistics")
    table.add_column("Metric", style="bold")
    table.add_column("Value", style="cyan")

    table.add_row("Parsed Log Entries", str(db_stats["parsed_logs"]))
    table.add_row("Refined Log Entries", str(db_stats["refined_logs"]))
    table.add_row("Distinct Call IDs", str(db_stats["distinct_call_ids"]))
    table.add_row("Error Entries", str(db_stats["error_entries"]))
    table.add_row("VectorDB Entries", str(vec_count))
    table.add_row("Analysis History", str(db_stats["analysis_history"]))

    console.print(table)


@cli.command()
@click.pass_context
def calls(ctx):
    """List all discovered Call IDs."""
    orch = build_orchestrator(ctx.obj["config"])
    call_ids = orch.context.db.get_distinct_call_ids()

    if not call_ids:
        console.print("[yellow]No Call IDs found. Run 'cla ingest' and 'cla extract' first.[/]")
        return

    console.print(f"[bold]Discovered Call IDs ({len(call_ids)}):[/]")
    for cid in call_ids:
        console.print(f"  - {cid}")


@cli.command()
@click.pass_context
def history(ctx):
    """Show past analysis results."""
    orch = build_orchestrator(ctx.obj["config"])
    records = orch.context.db.get_analysis_history()

    if not records:
        console.print("[yellow]No analysis history found.[/]")
        return

    table = Table(title="Analysis History")
    table.add_column("Date", width=20)
    table.add_column("Call ID", style="green", width=18)
    table.add_column("Summary", style="white")
    table.add_column("Confidence", width=10)

    for r in records:
        table.add_row(
            r["created_at"][:19],
            r["call_id"],
            r["summary"][:80] + "..." if len(r["summary"]) > 80 else r["summary"],
            f"{r['confidence']:.0%}",
        )

    console.print(table)


if __name__ == "__main__":
    cli()
