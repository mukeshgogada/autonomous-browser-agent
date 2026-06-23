"""Streamlit dashboard for the Autonomous Browser Agent."""

from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from agent import AutonomousBrowserAgent
from config import get_settings
from memory import MemoryStore


st.set_page_config(
    page_title="Autonomous Browser Agent",
    page_icon=":material/travel_explore:",
    layout="wide",
    initial_sidebar_state="expanded",
)


def inject_dark_theme() -> None:
    st.markdown(
        """
        <style>
        .stApp { background: #0f1117; color: #f5f7fb; }
        [data-testid="stSidebar"] { background: #151924; }
        .metric-card {
            padding: 0.9rem;
            border: 1px solid #2a3142;
            border-radius: 8px;
            background: #161b26;
        }
        .step-box {
            padding: 0.85rem;
            border-left: 3px solid #4f8cff;
            background: #151924;
            border-radius: 6px;
            margin-bottom: 0.75rem;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


@st.cache_resource
def get_memory() -> MemoryStore:
    settings = get_settings()
    return MemoryStore(settings.database_path, settings.export_dir)


def render_history(memory: MemoryStore) -> None:
    st.sidebar.header("Previous Executions")
    executions = memory.list_executions(limit=50)
    if not executions:
        st.sidebar.caption("No executions yet.")
        return

    labels = {
        f"#{item['id']} - {item['status']} - {item['task'][:45]}": item["id"]
        for item in executions
    }
    selected = st.sidebar.selectbox("Open history", options=list(labels.keys()))
    execution_id = labels[selected]
    execution = memory.get_execution(execution_id)
    if not execution:
        return

    with st.sidebar.expander("Details", expanded=False):
        st.write(f"Task: {execution['task']}")
        st.write(f"Status: {execution['status']}")
        st.write(f"Created: {execution['created_at']}")
        if st.button("Load in main view", use_container_width=True):
            st.session_state["selected_execution_id"] = execution_id


def render_execution(memory: MemoryStore, execution_id: int) -> None:
    execution = memory.get_execution(execution_id)
    if not execution:
        st.warning("Execution not found.")
        return

    st.subheader(f"Execution #{execution_id}")
    st.caption(f"{execution['provider']} / {execution['model']} - {execution['status']}")
    st.write(execution["task"])

    if execution.get("result"):
        st.success(execution["result"])
    if execution.get("error"):
        st.error(execution["error"])

    actions = memory.get_actions(execution_id)
    for action in actions:
        with st.container():
            st.markdown(
                f"""
                <div class="step-box">
                    <strong>Step {action['step_number']} - {action['action_type']}</strong><br/>
                    {action['thought'] or ''}
                </div>
                """,
                unsafe_allow_html=True,
            )
            st.code(action["action_payload"], language="json")
            if action.get("observation"):
                st.write(action["observation"][:3000])
            screenshot_path = action.get("screenshot_path")
            if screenshot_path and Path(screenshot_path).exists():
                st.image(screenshot_path, caption=f"Step {action['step_number']} screenshot")

    col_csv, col_report = st.columns(2)
    csv_path = memory.export_actions_csv(execution_id)
    report_path = memory.build_markdown_report(execution_id)
    col_csv.download_button(
        "Download CSV",
        data=csv_path.read_bytes(),
        file_name=csv_path.name,
        mime="text/csv",
        use_container_width=True,
    )
    col_report.download_button(
        "Download Report",
        data=report_path.read_bytes(),
        file_name=report_path.name,
        mime="text/markdown",
        use_container_width=True,
    )

    with st.expander("Execution Logs"):
        for log in memory.get_logs(execution_id):
            st.write(f"[{log['created_at']}] {log['level']}: {log['message']}")


def main() -> None:
    inject_dark_theme()
    settings = get_settings()
    memory = get_memory()

    st.title("Autonomous Browser Agent")
    st.caption("Python, Streamlit, Playwright, SQLite, OpenAI/Gemini")
    render_history(memory)

    with st.sidebar:
        st.header("Configuration")
        st.write(f"Provider: `{settings.llm_provider}`")
        st.write(f"OpenAI model: `{settings.openai_model}`")
        st.write(f"Gemini model: `{settings.gemini_model}`")
        st.write(f"Max steps: `{settings.max_steps}`")
        st.write(f"Headless browser: `{settings.browser_headless}`")

    task = st.text_area(
        "Natural language task",
        placeholder="Search for AI internships in Bengaluru and save the top results with links.",
        height=120,
    )
    run_clicked = st.button("Run Agent", type="primary", use_container_width=True)

    if run_clicked:
        if not task.strip():
            st.warning("Enter a task first.")
            return

        agent = AutonomousBrowserAgent(settings, memory)
        reasoning_panel = st.empty()
        screenshot_panel = st.empty()
        result_panel = st.empty()
        logs_panel = st.empty()
        events: list[dict[str, str]] = []

        with st.spinner("Agent is controlling Chromium..."):
            for event in agent.run(task.strip()):
                events.append({"kind": event.kind, "message": event.message})
                with reasoning_panel.container():
                    st.subheader("Live Reasoning")
                    for item in events[-10:]:
                        st.markdown(f"- **{item['kind']}**: {item['message'][:1000]}")

                if event.kind == "step" and event.data.get("screenshot_path"):
                    screenshot_path = event.data["screenshot_path"]
                    if Path(screenshot_path).exists():
                        screenshot_panel.image(screenshot_path, caption=f"Step {event.data['step_number']}")

                if event.kind in {"done", "error"}:
                    st.session_state["selected_execution_id"] = event.data["execution_id"]
                    if event.kind == "done":
                        result_panel.success(event.message)
                    else:
                        result_panel.error(event.message)

                with logs_panel.expander("Raw event stream", expanded=False):
                    st.code(json.dumps(events, indent=2), language="json")

    selected_execution_id = st.session_state.get("selected_execution_id")
    if selected_execution_id:
        st.divider()
        render_execution(memory, int(selected_execution_id))


if __name__ == "__main__":
    main()
