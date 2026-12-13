"""Intégration worker : import réel, transcription simulée, analyse mock."""

from __future__ import annotations

from pathlib import Path

from pehi import jobs, repo
from pehi.worker import Worker


def test_worker_analyse_de_bout_en_bout(
    settings, conn, sample_video: Path, segments, monkeypatch
) -> None:
    project = repo.create_project(
        conn,
        title="Intégration",
        source_kind="file",
        source_path=str(sample_video),
        language="fr",
    )
    job = jobs.enqueue(conn, kind="analyze", project_id=project["id"])

    from pehi import worker as worker_mod

    monkeypatch.setattr(
        worker_mod.transcribe_mod,
        "transcribe",
        lambda *args, **kwargs: (segments, "fr"),
    )

    worker = Worker(settings)
    try:
        claimed = jobs.claim_by_id(worker.conn, job["id"])
        assert claimed is not None
        worker.process(claimed)
    finally:
        worker.close()

    refreshed = repo.get_project(conn, project["id"])
    assert refreshed is not None
    assert refreshed["status"] == "ready"
    assert refreshed["duration"] > 0
    assert refreshed["width"] == 640
    assert refreshed["transcript_lang"] == "fr"

    moments = repo.list_moments(conn, project["id"])
    assert moments
    for moment in moments:
        assert moment["start_time"] < moment["end_time"]
        assert 0 <= moment["score"] <= 100
        assert moment["selected"] is True

    finished = jobs.get_job(conn, job["id"])
    assert finished is not None
    assert finished["status"] == "done"


def test_echec_de_rendu_ne_condamne_pas_le_projet(settings, conn) -> None:
    project = repo.create_project(
        conn, title="Rendu cassé", source_kind="file", source_path="/tmp/video.mp4"
    )
    repo.set_progress(conn, project["id"], status="ready", stage="2 passages", progress=1.0)
    clip = repo.create_clip(
        conn,
        project_id=project["id"],
        moment_id="m_x",
        title="Clip",
        start_time=1.0,
        end_time=5.0,
    )
    job = jobs.enqueue(conn, kind="render", project_id=project["id"], clip_id=clip["id"])

    worker = Worker(settings)
    try:
        claimed = jobs.claim_by_id(worker.conn, job["id"])
        assert claimed is not None
        worker._fail(claimed, "ffmpeg a échoué : test")
    finally:
        worker.close()

    refreshed = repo.get_project(conn, project["id"])
    assert refreshed is not None
    assert refreshed["status"] == "ready"
    assert refreshed["error"] == ""
    failed_clip = repo.get_clip(conn, clip["id"])
    assert failed_clip is not None
    assert failed_clip["status"] == "failed"
    assert "ffmpeg" in failed_clip["error"]


def test_worker_marque_le_projet_en_echec(settings, conn) -> None:
    project = repo.create_project(
        conn,
        title="Cassé",
        source_kind="file",
        source_path="/chemin/qui/n/existe/pas.mp4",
    )
    job = jobs.enqueue(conn, kind="analyze", project_id=project["id"])

    worker = Worker(settings)
    try:
        claimed = jobs.claim_by_id(worker.conn, job["id"])
        assert claimed is not None
        worker.process(claimed)
    finally:
        worker.close()

    refreshed = repo.get_project(conn, project["id"])
    assert refreshed is not None
    assert refreshed["status"] == "failed"
    assert "introuvable" in refreshed["error"]
    finished = jobs.get_job(conn, job["id"])
    assert finished is not None
    assert finished["status"] == "failed"
