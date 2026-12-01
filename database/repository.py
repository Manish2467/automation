"""All reading and writing of projects goes through this class.

Keeping SQL in one place means the rest of the app never needs to know it is
talking to SQLite - we could switch to another database later.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path

from database import db
from database.models import (
    STAGE_ORDER,
    Project,
    ProjectStatus,
    Stage,
    StepStatus,
    WorkflowStep,
)

_NOW = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"


class ProjectRepository:
    def __init__(self, db_path: Path | None = None):
        self.db_path = db_path

    def _connect(self) -> sqlite3.Connection:
        return db.connect(self.db_path)

    # ---------- create ----------
    def create_project(
        self, topic: str, input_type: str, duration_seconds: int, notes: str | None = None
    ) -> Project:
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                "INSERT INTO projects (topic, input_type, duration_seconds, notes, status) "
                "VALUES (?, ?, ?, ?, ?)",
                (topic, input_type, duration_seconds, notes, ProjectStatus.DRAFT.value),
            )
            project_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO workflow_steps (project_id, stage, position, status) VALUES (?, ?, ?, ?)",
                [
                    (project_id, stage.value, i, StepStatus.PENDING.value)
                    for i, stage in enumerate(STAGE_ORDER)
                ],
            )
        return self.get_project(project_id)  # type: ignore[return-value]

    # ---------- read ----------
    def get_project(self, project_id: int) -> Project | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if row is None:
                return None
            steps = conn.execute(
                "SELECT stage, status, message, updated_at FROM workflow_steps "
                "WHERE project_id = ? ORDER BY position",
                (project_id,),
            ).fetchall()
        return _row_to_project(row, steps)

    def list_projects(self, limit: int = 100) -> list[Project]:
        """Newest first, without step details (fast for the history list)."""
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM projects ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [_row_to_project(r, []) for r in rows]

    # ---------- update ----------
    def update_step(
        self, project_id: int, stage: Stage, status: StepStatus, message: str | None = None
    ) -> None:
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                f"UPDATE workflow_steps SET status = ?, message = ?, updated_at = {_NOW} "
                "WHERE project_id = ? AND stage = ?",
                (status.value, message, project_id, stage.value),
            )
            if cur.rowcount == 0:
                raise ValueError(f"Project {project_id} has no stage '{stage.value}'")
            conn.execute(f"UPDATE projects SET updated_at = {_NOW} WHERE id = ?", (project_id,))

    def update_status(self, project_id: int, status: ProjectStatus) -> None:
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                f"UPDATE projects SET status = ?, updated_at = {_NOW} WHERE id = ?",
                (status.value, project_id),
            )
            if cur.rowcount == 0:
                raise ValueError(f"Project {project_id} not found")

    # ---------- research reports ----------
    def save_research_report(
        self,
        project_id: int,
        research: dict,
        fact_check: dict,
        overall_verdict: str,
        overall_confidence: str,
        can_proceed: bool,
    ) -> None:
        """Store (or replace, on a re-run) the project's research + fact-check."""
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT OR REPLACE INTO research_reports (project_id, research_json, "
                "fact_check_json, overall_verdict, overall_confidence, can_proceed, created_at) "
                f"VALUES (?, ?, ?, ?, ?, ?, {_NOW})",
                (project_id, json.dumps(research), json.dumps(fact_check),
                 overall_verdict, overall_confidence, int(can_proceed)),
            )

    def get_research_report(self, project_id: int) -> dict | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM research_reports WHERE project_id = ?", (project_id,)
            ).fetchone()
        if row is None:
            return None
        return {
            "research": json.loads(row["research_json"]),
            "fact_check": json.loads(row["fact_check_json"]),
            "overall_verdict": row["overall_verdict"],
            "overall_confidence": row["overall_confidence"],
            "can_proceed": bool(row["can_proceed"]),
            "created_at": row["created_at"],
        }

    # ---------- delete ----------
    def delete_project(self, project_id: int) -> bool:
        with closing(self._connect()) as conn, conn:
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return cur.rowcount > 0


def _row_to_project(row: sqlite3.Row, step_rows: list[sqlite3.Row]) -> Project:
    return Project(
        id=row["id"],
        topic=row["topic"],
        input_type=row["input_type"],
        duration_seconds=row["duration_seconds"],
        notes=row["notes"],
        status=ProjectStatus(row["status"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        steps=[
            WorkflowStep(
                stage=Stage(s["stage"]),
                status=StepStatus(s["status"]),
                message=s["message"],
                updated_at=s["updated_at"],
            )
            for s in step_rows
        ],
    )
