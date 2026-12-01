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
from core.pipeline import Pipeline  # noqa: E402
from core.project_service import ProjectService, ValidationError  # noqa: E402
from database.models import Project, Stage, StepStatus  # noqa: E402

VERDICT_ICONS = {
    "Verified": "✅",
    "Partially verified": "🟡",
    "Unverified": "❔",
    "False": "❌",
    "Insufficient evidence": "⚠️",
}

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
        if settings.any_research_provider_configured():
            run_research_with_status(project.id)
        st.rerun()


# ---------------------------------------------------------------- research
def run_research_with_status(project_id: int) -> None:
    with st.status("Researching and fact-checking… this usually takes 30–120 seconds.",
                   expanded=True) as status:
        st.write("🔎 Searching the web for credible sources, then checking each claim…")
        outcome = Pipeline(service=service).run_research(project_id)
        status.update(label=outcome.message, state="complete" if outcome.ok else "error")


def _step(project: Project, stage: Stage):
    return next(s for s in project.steps if s.stage == stage)


def _md(text: str) -> str:
    """Stop titles/summaries from being read as Markdown links or formatting."""
    for ch in "[]*_`#<>":
        text = text.replace(ch, "\\" + ch)
    return text


def render_research_tab(project: Project) -> None:
    research_step = _step(project, Stage.RESEARCH)
    check_step = _step(project, Stage.FACT_CHECK)
    for step in (research_step, check_step):
        if step.status == StepStatus.FAILED:
            st.error(f"{step.stage.label} failed: {step.message}")

    key_ok = settings.any_research_provider_configured()
    if not key_ok:
        st.warning("No AI key is set, so research can't run yet. Add a FREE key — "
                   "GROQ_API_KEY (console.groq.com) or GEMINI_API_KEY (aistudio.google.com) — "
                   "to your .env file (see README) and restart the app.")

    report = service.get_research_report(project.id)
    if report is None:
        failed = StepStatus.FAILED in (research_step.status, check_step.status)
        if not failed:
            st.info("Research hasn't run yet for this project.")
        label = "🔁 Retry research" if failed else "🔎 Run research & fact-check"
    else:
        st.caption(f"Research step: {research_step.message or '—'}  \n"
                   f"Fact-check step: {check_step.message or '—'}")
        render_report(report)
        label = "🔁 Re-run research"

    if st.button(label, key="run_research", disabled=not key_ok):
        run_research_with_status(project.id)
        st.rerun()


def render_report(report: dict) -> None:
    fc = report["fact_check"]
    research = report["research"]
    sources = {s["id"]: s for s in research["sources"]}

    verdict = fc["overall_verdict"]
    banner = f"{VERDICT_ICONS[verdict]} **Overall verdict: {verdict}** · Confidence: **{fc['overall_confidence']}**"
    if verdict == "Verified":
        st.success(banner)
    elif fc["can_proceed"]:
        st.warning(banner + "  \nOnly the verified parts may be used in the script.")
    else:
        st.error(banner + "  \n⛔ Workflow stopped: this project will not be scripted or published.")

    st.caption(f"Research by {research.get('model') or '?'} · "
               f"Fact-check by {fc.get('model') or '?'}")
    st.markdown(f"**Claim tested:** {_md(fc['original_claim'])}")
    st.write(fc["summary"])

    if fc.get("warnings"):
        with st.expander(f"🛡️ Safety checks changed {len(fc['warnings'])} item(s)"):
            for w in fc["warnings"]:
                st.caption(f"• {w}")

    def evidence_lines(items: list[dict]) -> str:
        if not items:
            return "_None found._"
        lines = []
        for ev in items:
            refs = []
            for sid in ev["source_ids"]:
                src = sources.get(sid)
                if src:
                    date = src.get("published_date", "unknown")
                    refs.append(f"[{sid}]({src['url']}) ({date})")
            lines.append(f"- {_md(ev['summary'])} — " + ", ".join(refs))
        return "\n".join(lines)

    st.subheader("Claims")
    for i, claim in enumerate(fc["claims"], start=1):
        icon = VERDICT_ICONS[claim["verdict"]]
        with st.expander(f"{icon} {claim['verdict']} — {claim['claim']}", expanded=i == 1):
            st.markdown(f"**Confidence:** {claim['confidence']}  \n**Why:** {_md(claim['reasoning'])}")
            st.markdown("**Supporting evidence**")
            st.markdown(evidence_lines(claim["supporting_evidence"]))
            st.markdown("**Contradicting evidence**")
            st.markdown(evidence_lines(claim["contradicting_evidence"]))

    st.subheader("Sources")
    if research["sources"]:
        st.caption("Every link below was returned by the web search — none were written by the AI. "
                   "Dates are as stated in the research; 'unknown' means the page didn't show one.")
        st.dataframe(
            [
                {"ID": s["id"], "Title": s["title"], "Published": s.get("published_date", "unknown"),
                 "Used as": "cited" if s["cited"] else "consulted", "URL": s["url"]}
                for s in research["sources"]
            ],
            column_config={"URL": st.column_config.LinkColumn("URL")},
            hide_index=True,
            use_container_width=True,
        )
    else:
        st.caption("The web search returned no sources.")

    with st.expander("Full research notes"):
        st.caption(f"Model: {research.get('model', '?')} · Report saved {report['created_at']}")
        if research.get("search_queries"):
            st.caption("Searches: " + "; ".join(research["search_queries"]))
        st.markdown(_md(research["text"]))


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
        render_research_tab(project)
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
