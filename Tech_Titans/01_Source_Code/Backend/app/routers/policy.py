"""Live policy updates for officers (docs/DECISIONS.md #179): see the active version, check an update, activate it.
An update is four files, activated together or not at all."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Category, IntakeField, LocalRule
from app.db.session import get_db
from app.routers.review import require_officer
from app.services import policy_update
from app.services.policy_active import active_row, active_version, field_defs
from app.services.policy_snapshot import MAX_BYTES

router = APIRouter(prefix="/api/admin/policy", tags=["policy"])


class BundledIn(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    version: str
    # One of the organisers' bad category masters, used in place of the folder's own: the update must be refused.
    bad_master: str | None = None


@router.get("", dependencies=[Depends(require_officer)])
def state(db: Session = Depends(get_db)) -> dict:
    row = active_row(db)
    return {
        "active": active_version(db), "active_since": row and row.ts.isoformat(),
        "categories": db.scalar(select(func.count()).select_from(Category)),
        "local_rules": db.scalar(select(func.count()).select_from(LocalRule)),
        "categories_with_questions": db.scalar(select(func.count()).select_from(Category).where(Category.required_fields != "")),
        "fields": [f.as_dict() for f in field_defs(db).values()] if db.scalar(select(func.count()).select_from(IntakeField)) else [],
        "bundled": policy_update.bundled(),
        "log": policy_update.log_rows(db),
    }


async def _uploaded(master: UploadFile, departments: UploadFile, rules: UploadFile, fields: UploadFile) -> dict[str, bytes]:
    return {name: await file.read(MAX_BYTES + 1) for name, file in
            (("master", master), ("departments", departments), ("rules", rules), ("fields", fields))}


def _run(db: Session, version: str, files: dict[str, bytes], role: str) -> dict:
    try:
        return policy_update.activate(db, version, files, role)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(422, str(exc)) from exc


@router.post("/check", dependencies=[Depends(require_officer)])
async def check(
    master: UploadFile = File(...), departments: UploadFile = File(...), rules: UploadFile = File(...), fields: UploadFile = File(...),
) -> dict:
    """What the four files hold and what is wrong with them. Nothing is written."""
    return policy_update.check(await _uploaded(master, departments, rules, fields))


@router.post("/activate")
async def activate(
    version: str = Form(...), master: UploadFile = File(...), departments: UploadFile = File(...), rules: UploadFile = File(...),
    fields: UploadFile = File(...), role: str = Depends(require_officer), db: Session = Depends(get_db),
) -> dict:
    """Activates four uploaded files as one version. With any problem nothing changes and the answer says why."""
    return _run(db, version.strip(), await _uploaded(master, departments, rules, fields), role)


@router.post("/activate-bundled")
def activate_bundled(body: BundledIn, role: str = Depends(require_officer), db: Session = Depends(get_db)) -> dict:
    """Activates a version folder that came with the data. `V1` goes back to the three original files."""
    try:
        files = policy_update.bundled_files(body.version, body.bad_master)
    except LookupError as exc:
        raise HTTPException(404, f"no bundled update named {exc}") from exc
    return _run(db, f"{body.version}-{body.bad_master}" if body.bad_master else body.version, files, role)
