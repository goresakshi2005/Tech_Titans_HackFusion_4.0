"""Starting the demo again (docs/DECISIONS.md #170). Runs in the test database, like every other test here."""
from pathlib import Path

import pytest
from sqlalchemy import func, select, text

from app.config import settings
from app.db.models import AuditLog, Attachment, Category, CategoryStats, Department, EvalRun, History, Ticket
from app.services import demo_reset
from tests.test_graph import category, draft


def test_kept_and_removed_tables_cover_every_table_once():
    from app.db.models import Base
    everything = {t.name for t in Base.metadata.sorted_tables}
    assert set(demo_reset.tables()) | set(demo_reset.KEPT) | {demo_reset.SCORECARD} == everything
    assert not set(demo_reset.tables()) & set(demo_reset.KEPT)
    assert demo_reset.SCORECARD in demo_reset.tables(keep_scorecard=False)
    assert {"tickets", "citizens", "audit_log", "intake_sessions", "notifications"} <= set(demo_reset.tables())


def test_the_plan_only_reads(file_ticket, db):
    file_ticket(draft(), category("C001"))
    before = db.scalar(select(func.count()).select_from(Ticket))
    plan = demo_reset.plan(db)
    assert plan["remove"]["tickets"] == before >= 1 and plan["keep"]["history"] == 800 and plan["database"].endswith("_test")
    assert db.scalar(select(func.count()).select_from(Ticket)) == before


def test_reset_removes_the_complaints_and_keeps_the_organisers_data(file_ticket, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "UPLOAD_DIR", tmp_path)
    t = file_ticket(draft(), category("C001"))
    (tmp_path / "photo-1.jpg").write_bytes(b"x")
    (tmp_path / "not-ours.txt").write_text("stays")
    db.add(Attachment(ticket_id=t.id, kind="citizen_before", file_name="photo-1.jpg", mime="image/jpeg", bytes=1, uploaded_by="CITIZEN"))
    db.add(EvalRun(status="DONE", progress={}))
    db.commit()
    kept = {m: db.scalar(select(func.count()).select_from(m)) for m in (Category, Department, History, CategoryStats)}
    embedded = db.scalar(select(func.count()).select_from(History).where(History.embedding.is_not(None)))

    done = demo_reset.reset(db)

    assert done["photo_files"] == 1 and not (tmp_path / "photo-1.jpg").exists() and (tmp_path / "not-ours.txt").exists()
    assert {m: db.scalar(select(func.count()).select_from(m)) for m in kept} == kept
    assert db.scalar(select(func.count()).select_from(History).where(History.embedding.is_not(None))) == embedded
    assert db.scalar(select(func.count()).select_from(EvalRun)) >= 1  # the scorecard is kept unless asked
    for name in demo_reset.tables():
        assert db.scalar(text(f'SELECT count(*) FROM "{name}"')) == (1 if name == "audit_log" else 0), name
    row = db.scalar(select(AuditLog))
    assert row.action == "demo_reset" and row.output["removed"]["tickets"] >= 1
    assert file_ticket(draft(), category("C001")).id == "NVR-000001"  # numbers start again, and the system still works


def test_the_scorecard_goes_only_when_asked(db):
    db.add(EvalRun(status="DONE", progress={}))
    db.commit()
    demo_reset.reset(db, keep_scorecard=False)
    assert db.scalar(select(func.count()).select_from(EvalRun)) == 0


def test_refused_outside_demo_mode(db, file_ticket, monkeypatch):
    file_ticket(draft(), category("C001"))
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    with pytest.raises(RuntimeError):
        demo_reset.reset(db)
    assert db.scalar(select(func.count()).select_from(Ticket)) >= 1
