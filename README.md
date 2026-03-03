# Call Log Analyzer

LLM-powered multi-agent system for analyzing call logs at scale.

## Quick Start

```bash
pip install -e ".[dev]"

# Full pipeline
cla ingest samples/sample_call_log.log
cla extract
cla refine
cla index
cla search "connection timeout"
cla analyze CALL-20240315-003

# Or run everything at once
cla pipeline samples/sample_call_log.log --target CALL-20240315-003

# Web UI
streamlit run src/call_log_analyzer/web/app.py
```

## Architecture

5 specialized agents coordinated by an Orchestrator:

1. **IngestionAgent** - Parse raw text logs into structured SQLite entries
2. **ExtractionAgent** - Extract Call IDs using regex + LLM pattern discovery
3. **RefinementAgent** - Remove noise, transform context (When/Who/Where)
4. **SearchAgent** - Build ChromaDB vector index, natural language search
5. **AnalysisAgent** - Reference similar historical cases, LLM root cause analysis
