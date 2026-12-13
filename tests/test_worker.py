"""Cycle de vie de la file de travaux."""

from __future__ import annotations

from pehi import jobs, repo
from pehi.util import now_iso


def _project(conn) -> dict:
    return repo.create_project(conn, title="Test", source_kind="file", source_path="/tmp/x.mp4")


def test_enqueue_claim_finish(conn) -> None:
    project = _project(conn)
    job = jobs.enqueue(conn, kind="analyze", project_id=project["id"])
    claimed = jobs.claim(conn)
    assert claimed is not None
    assert claimed["id"] == job["id"]
    assert claimed["status"] == "running"
    assert claimed["attempts"] == 1
    assert jobs.claim(conn) is None
    jobs.finish(conn, job["id"], status="done")
    finished = jobs.get_job(conn, job["id"])
    assert finished is not None
    assert finished["status"] == "done"
    assert finished["progress"] == 1


def test_active_job_et_dernier_travail(conn) -> None:
    project = _project(conn)
    job = jobs.enqueue(conn, kind="analyze", project_id=project["id"])
    assert jobs.active_job(conn, project["id"])["id"] == job["id"]
    jobs.finish(conn, job["id"], status="failed", error="boum")
    assert jobs.active_job(conn, project["id"]) is None
    assert jobs.latest_job(conn, project["id"])["error"] == "boum"


def test_fail_stale_remet_en_file(conn) -> None:
    project = _project(conn)
    job = jobs.enqueue(conn, kind="analyze", project_id=project["id"])
    conn.execute(
        "UPDATE jobs SET status='running', started_at='2020-01-01T00:00:00+00:00' WHERE id=?",
        (job["id"],),
    )
    assert jobs.fail_stale(conn, older_than_hours=1) == 1
    refreshed = jobs.get_job(conn, job["id"])
    assert refreshed is not None
    assert refreshed["status"] == "queued"


def test_cancel_for_clip(conn) -> None:
    project = _project(conn)
    moment = repo.create_clip(
        conn,
        project_id=project["id"],
        moment_id="m_x",
        title="Clip",
        start_time=1,
        end_time=5,
    )
    job = jobs.enqueue(conn, kind="render", project_id=project["id"], clip_id=moment["id"])
    jobs.cancel_for_clip(conn, moment["id"])
    assert jobs.get_job(conn, job["id"])["status"] == "cancelled"


def test_progress_borne(conn) -> None:
    project = _project(conn)
    job = jobs.enqueue(conn, kind="analyze", project_id=project["id"])
    jobs.update(conn, job["id"], progress=4.2, stage="Test", message="ok")
    refreshed = jobs.get_job(conn, job["id"])
    assert refreshed is not None
    assert refreshed["progress"] == 1.0
    assert refreshed["stage"] == "Test"
    assert refreshed["created_at"] <= now_iso()
