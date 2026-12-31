"""Tools that show the system does what it claims: replace the category file while it runs, replay the policy gate
with other settings, and let it score itself (docs/DECISIONS.md #122 to #124). Demo mode and the officer token."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Response, UploadFile
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Category, EvalRun
from app.db.session import get_db
from app.routers.admin import require_demo_mode
from app.routers.review import require_officer
from app.seed.embed_history import embed_missing_history
from app.seed.load_csvs import CATEGORY_FILE, CSVSchemaError, load_all
from app.services import category_upload, evals
from app.services.audit import write_audit
from app.services.simulator import simulate

router = APIRouter(prefix="/api/admin", tags=["proof"], dependencies=[Depends(require_demo_mode)])


async def _rows(file: UploadFile) -> list[dict]:
    content = await file.read(category_upload.MAX_BYTES + 1)
    try:
        return category_upload.parse(content, file.filename or CATEGORY_FILE)
    except CSVSchemaError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/data/categories.csv", dependencies=[Depends(require_officer)])
def download_categories(db: Session = Depends(get_db)) -> Response:
    return Response(category_upload.export(db), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{CATEGORY_FILE}"'})


@router.post("/data/categories/preview", dependencies=[Depends(require_officer)])
async def preview_categories(file: UploadFile = File(...), db: Session = Depends(get_db)) -> dict:
    """What the file would change. Nothing is written."""
    return category_upload.diff(db, await _rows(file)) | {"applied": False}


@router.post("/data/categories")
async def replace_categories(file: UploadFile = File(...), role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """Applies the file in one transaction. A file with a problem changes nothing."""
    rows = await _rows(file)
    try:
        change = category_upload.apply(db, rows)
    except CSVSchemaError as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id=role, step="officer:data_upload", action="categories_replaced",
        affected_record="categories",
        output={"rows": change["rows"], "added": [a["category_id"] for a in change["added"]],
                "changed": [c["category_id"] for c in change["changed"]], "removed": [r["category_id"] for r in change["removed"]],
                "policy_flips": [{k: f[k] for k in ("category_id", "flag", "to")} for f in change["policy_flips"]]},
        reason=(f"Replaced the category master: {len(change['added'])} added, {len(change['changed'])} changed, "
                f"{len(change['removed'])} removed, {len(change['policy_flips'])} policy flags changed."),
    )
    db.commit()
    return change | {"applied": True}


@router.post("/data/reload")
def reload_data(role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """Reads the three files from DATA_DIR again, as at startup. New history rows get their embeddings."""
    try:
        counts = load_all(db, settings.DATA_DIR)
    except (CSVSchemaError, FileNotFoundError) as exc:
        db.rollback()
        raise HTTPException(409, str(exc)) from exc
    counts["history_embedded_now"] = embed_missing_history(db)
    write_audit(db, actor_type="HUMAN_OFFICER", actor_id=role, step="officer:data_reload", action="data_reloaded",
                output=counts, reason="Reloaded the three data files from the data folder.")
    db.commit()
    return counts


class SimulateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    confidence_threshold: float = Field(default_factory=lambda: settings.GATE_CONFIDENCE_THRESHOLD, ge=0, le=1)
    auto_resolution: dict[str, bool] = Field(default_factory=dict, description="category id -> the flag to try")
    days: int | None = Field(default=None, ge=1, le=365)


@router.post("/simulate/policy", dependencies=[Depends(require_officer)])
def simulate_policy(body: SimulateIn, db: Session = Depends(get_db)) -> dict:
    known = set(db.scalars(select(Category.category_id)))
    if unknown := sorted(set(body.auto_resolution) - known):
        raise HTTPException(422, f"unknown category: {', '.join(unknown)}")
    return simulate(db, body.confidence_threshold, body.auto_resolution, body.days)


class EvalIn(BaseModel):
    sample: int = Field(default=20, ge=1, le=100)


def _run(row: EvalRun) -> dict:
    return row.as_dict()


@router.post("/eval/run", status_code=202)
def start_eval(body: EvalIn, background: BackgroundTasks, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """One run at a time: it uses the AI at the free tier's pace."""
    if busy := evals.running(db):
        raise HTTPException(409, f"scorecard run {busy.id} is still running")
    run = evals.start(db, body.sample)
    write_audit(db, actor_type="HUMAN_OFFICER", actor_id=role, step="officer:eval_run", action="eval_started",
                affected_record=f"eval_runs/{run.id}", output={"sample": body.sample}, reason="Started a scorecard run.")
    db.commit()
    background.add_task(evals.run_eval, run.id, body.sample)
    return _run(run)


@router.get("/eval/runs", dependencies=[Depends(require_officer)])
def list_evals(db: Session = Depends(get_db)) -> list[dict]:
    evals.running(db)  # marks a run that a restart cut off
    return [_run(r) for r in db.scalars(select(EvalRun).order_by(EvalRun.id.desc()).limit(10))]
