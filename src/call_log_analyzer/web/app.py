"""Streamlit Web UI for Call Log Analyzer."""

from __future__ import annotations

import streamlit as st

from call_log_analyzer.agents.orchestrator import build_orchestrator
from call_log_analyzer.core.config import load_config


def get_orchestrator():
    """Get or create the cached orchestrator."""
    if "orchestrator" not in st.session_state:
        config = load_config()
        st.session_state.orchestrator = build_orchestrator(config)
    return st.session_state.orchestrator


def page_dashboard():
    """Main dashboard showing system statistics."""
    st.header("Dashboard")

    orch = get_orchestrator()
    db_stats = orch.context.db.get_stats()
    vec_count = orch.context.vector_store.count()

    col1, col2, col3 = st.columns(3)
    col1.metric("Parsed Logs", f"{db_stats['parsed_logs']:,}")
    col2.metric("Distinct Calls", f"{db_stats['distinct_call_ids']:,}")
    col3.metric("VectorDB Entries", f"{vec_count:,}")

    col4, col5, col6 = st.columns(3)
    col4.metric("Refined Logs", f"{db_stats['refined_logs']:,}")
    col5.metric("Error Entries", f"{db_stats['error_entries']:,}")
    col6.metric("Analyses Done", f"{db_stats['analysis_history']:,}")


def page_search():
    """Natural language search interface."""
    st.header("Log Search")

    orch = get_orchestrator()
    query = st.text_input("Search logs (natural language):", placeholder="e.g. connection timeout error during handover")
    top_k = st.slider("Results count", 1, 50, 10)

    call_ids = orch.context.db.get_distinct_call_ids()
    call_filter = st.selectbox("Filter by Call ID (optional)", ["All"] + call_ids)

    if st.button("Search") and query:
        cid = None if call_filter == "All" else call_filter
        search_agent = orch.get_agent("search")
        results = search_agent.query(query, top_k=top_k, call_id_filter=cid)

        if results:
            for r in results:
                with st.expander(f"Score: {r.score:.3f} | Call: {r.call_id} | {r.where}"):
                    st.text(r.context)
        else:
            st.warning("No results found. Try a different query or lower the similarity threshold.")


def page_analyze():
    """Call analysis interface."""
    st.header("Call Analysis")

    orch = get_orchestrator()
    call_ids = orch.context.db.get_distinct_call_ids()

    if not call_ids:
        st.warning("No Call IDs found. Please ingest and extract logs first.")
        return

    selected_call = st.selectbox("Select Call ID to analyze:", call_ids)

    if st.button("Analyze"):
        from call_log_analyzer.models.log_entry import PipelineState

        with st.spinner(f"Analyzing call {selected_call}..."):
            state = PipelineState(target_call_id=selected_call)
            state = orch.run_agent("analysis", state)

        result = state.analysis_result
        if result:
            st.subheader("Summary")
            st.info(result.summary)

            st.subheader("Root Cause")
            st.error(result.root_cause)

            st.subheader("Action Items")
            for i, action in enumerate(result.action_items, 1):
                st.write(f"{i}. {action}")

            if result.similar_cases:
                st.subheader("Similar Historical Cases")
                for case in result.similar_cases:
                    st.write(f"- **{case.call_id}**: {case.summary}")

            st.metric("Confidence", f"{result.confidence:.0%}")
        else:
            st.error("Analysis failed. Check the logs for details.")


def page_history():
    """Analysis history viewer."""
    st.header("Analysis History")

    orch = get_orchestrator()
    records = orch.context.db.get_analysis_history()

    if not records:
        st.info("No analysis history yet. Run an analysis first.")
        return

    for rec in records:
        with st.expander(f"{rec['created_at'][:19]} — {rec['call_id']} ({rec['confidence']:.0%})"):
            st.write(f"**Summary:** {rec['summary']}")
            st.write(f"**Root Cause:** {rec['root_cause']}")
            if rec["action_items"]:
                st.write("**Actions:**")
                for a in rec["action_items"]:
                    st.write(f"- {a}")


def page_ingest():
    """File upload and ingestion interface."""
    st.header("Ingest Logs")

    uploaded = st.file_uploader("Upload log files", accept_multiple_files=True, type=["log", "txt", "text"])

    if uploaded and st.button("Ingest"):
        import tempfile
        from pathlib import Path

        from call_log_analyzer.models.log_entry import PipelineState

        orch = get_orchestrator()
        tmp_paths = []

        for f in uploaded:
            tmp = Path(tempfile.mktemp(suffix=f"_{f.name}"))
            tmp.write_bytes(f.read())
            tmp_paths.append(str(tmp))

        with st.spinner("Ingesting logs..."):
            state = PipelineState(source_files=tmp_paths)
            state = orch.run_pipeline(state, stages=["ingestion", "extraction", "refinement", "search"])

        # Cleanup
        for p in tmp_paths:
            Path(p).unlink(missing_ok=True)

        if state.errors:
            for e in state.errors:
                st.error(e)
        else:
            st.success(f"Ingested {state.total_lines_ingested} entries. Found {len(state.call_ids)} Call IDs.")


def main():
    st.set_page_config(page_title="Call Log Analyzer", page_icon="📞", layout="wide")
    st.title("Call Log Analyzer")

    pages = {
        "Dashboard": page_dashboard,
        "Ingest Logs": page_ingest,
        "Search": page_search,
        "Analyze": page_analyze,
        "History": page_history,
    }

    selected = st.sidebar.radio("Navigation", list(pages.keys()))
    pages[selected]()


if __name__ == "__main__":
    main()
