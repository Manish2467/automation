"""AI Content Factory - Streamlit dashboard.

Run with:  streamlit run dashboard/app.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Make the project root importable when Streamlit runs this file directly.
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import streamlit as st  # noqa: E402

from config import settings  # noqa: E402
from core.project_service import ProjectService, ValidationError  # noqa: E402
from database.models import Project, StepStatus  # noqa: E402

STATUS_ICONS = {
    StepStatus.PENDING: "⚪",
    StepStatus.RUNNING: "🔄",
    StepStatus.COMPLETED: "✅",
    StepStatus.FAILED: "❌",
    StepStatus.BLOCKED: "⛔",
    StepStatus.SKIPPED: "⏭️",
}

st.set_page_config(page_title="AI Content Factory", page_icon="🎬", layout="wide")

service = ProjectService()

if "selected_project_id" not in st.session_state:
    st.session_state.selected_project_id = None


# ---------------------------------------------------------------- sidebar
def render_sidebar() -> None:
    with st.sidebar:
        st.header("🎬 AI Content Factory")
        if st.button("➕ New project", use_container_width=True, key="new_project"):
            st.session_state.selected_project_id = None
            st.rerun()

        st.subheader("History")
        projects = service.list_projects()
        if not projects:
            st.caption("No projects yet.")
        for p in projects:
            label = f"#{p.id} · {p.topic[:40]}{'…' if len(p.topic) > 40 else ''}"
            if st.button(label, key=f"open_{p.id}", use_container_width=True):
                st.session_state.selected_project_id = p.id
                st.rerun()

        st.divider()
        st.subheader("API keys")
        st.caption("Only shows whether a key is set — never its value.")
        for info, ok in settings.api_key_status():
            icon = "🟢" if ok else "⚪"
            st.caption(f"{icon} {info.service} — needed from Phase {info.needed_from_phase}")


# ---------------------------------------------------------------- new project
def render_submission_form() -> None:
    st.title("New video")
    st.write(
        "Enter a topic, headline, news story or something you heard. "
        "Nothing is assumed true — every claim will be fact-checked before a script is written."
    )
    with st.form("topic_form", clear_on_submit=False):
        topic = st.text_area(
            "Topic or claim",
            placeholder="e.g. 'I heard octopuses have three hearts'",
            height=120,
            key="topic_input",
        )
        col1, col2 = st.columns(2)
        input_type = col1.selectbox("What is it?", settings.INPUT_TYPES, key="input_type")
        duration = col2.radio(
            "Video length",
            settings.VIDEO_DURATIONS,
            index=1,
            format_func=lambda s: f"{s} seconds",
            horizontal=True,
            key="duration",
        )
        notes = st.text_input(
            "Notes for the writer (optional)", placeholder="Tone, audience, angle…", key="notes"
        )
        submitted = st.form_submit_button("🚀 Generate Content", type="primary")

    if submitted:
        try:
            project = service.submit_topic(topic, input_type, int(duration), notes)
        except ValidationError as exc:
            st.error(str(exc))
            return
        st.session_state.selected_project_id = project.id
        st.rerun()


# ---------------------------------------------------------------- project view
def render_progress(project: Project) -> None:
    st.progress(project.progress, text=f"Workflow progress: {round(project.progress * 100)}%")
    cols = st.columns(len(project.steps))
    for col, step in zip(cols, project.steps):
        col.markdown(f"{STATUS_ICONS[step.status]}<br><small>{step.stage.label}</small>",
                     unsafe_allow_html=True)


def coming_soon(phase: int, what: str) -> None:
    st.info(f"{what} will appear here once **Phase {phase}** is built.", icon="🛠️")


def render_project(project: Project) -> None:
    st.title(f"Project #{project.id}")
    st.markdown(f"> {project.topic}")
    st.caption(
        f"{project.input_type} · {project.duration_seconds}s video · "
        f"status: **{project.status.value}** · created {project.created_at}"
    )
    if project.notes:
        st.caption(f"Notes: {project.notes}")

    render_progress(project)

    tabs = st.tabs(["🔎 Research & fact-check", "📝 Script", "🎙️ Audio", "🎞️ Video",
                    "🏷️ Title & hashtags", "🚀 Approve & publish"])
    with tabs[0]:
        coming_soon(2, "The research report (claim, evidence, sources, dates, verdict, confidence)")
    with tabs[1]:
        coming_soon(3, "The generated script")
    with tabs[2]:
        coming_soon(4, "The MP3 voiceover player")
    with tabs[3]:
        coming_soon(5, "The video preview")
    with tabs[4]:
        coming_soon(6, "Title, description and hashtags")
    with tabs[5]:
        allowed, reason = service.can_publish(project)
        st.button("✅ Approve and Publish", type="primary", disabled=not allowed,
                  key="approve_publish")
        st.caption(reason)

    with st.expander("Danger zone"):
        if st.button("🗑️ Delete this project", key="delete_project"):
            service.delete_project(project.id)
            st.session_state.selected_project_id = None
            st.rerun()


# ---------------------------------------------------------------- main
render_sidebar()
selected = st.session_state.selected_project_id
project = service.get_project(selected) if selected else None
if project:
    render_project(project)
else:
    if selected:  # id stored but project was deleted
        st.session_state.selected_project_id = None
    render_submission_form()
