"""Photos on a ticket (docs/DECISIONS.md #131). A photo is checked by its content, decoded and written again from
its pixels alone, so nothing the camera added (EXIF, GPS position, maker notes) is kept in the file. The position a
GPS photo came with is kept in its row and drawn under the picture when it is shown (#198). Files get random names under
UPLOAD_DIR. Photos never appear in traces, webhooks or audit rows. They are sent to the AI only by
services/photo_check.py, only when PHOTO_CHECK_ENABLED is set, and never for a protected complaint."""
from __future__ import annotations

import io
import secrets
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db.models import Attachment, Category, StatusHistory, Ticket
from app.services import evidence, gps_photo
from app.services.audit import write_audit

FORMATS = {"JPEG": ("image/jpeg", ".jpg"), "PNG": ("image/png", ".png"), "WEBP": ("image/webp", ".webp")}
MAX_SIDE = 1600  # pixels: enough to see a pothole, small enough to store
MAX_PIXELS = 40_000_000  # refuse to decode anything larger (a "decompression bomb")
KINDS = ("citizen_before", "officer_after", "citizen_dispute")
CITIZEN_KINDS = ("citizen_before", "citizen_dispute")  # the citizen's own pictures: private, and erased on request


class BadPhoto(ValueError):
    """The upload is not a photo this system accepts. The API answers 422 (or 413 for size)."""

    def __init__(self, message: str, status: int = 422) -> None:
        super().__init__(message)
        self.status = status


def clean(content: bytes) -> tuple[bytes, str, str]:
    """The same picture as new bytes with no metadata. Returns (bytes, mime, file extension)."""
    if len(content) > settings.UPLOAD_MAX_BYTES:
        raise BadPhoto(f"the photo is larger than {settings.UPLOAD_MAX_BYTES // 1_000_000} MB", 413)
    try:
        source = Image.open(io.BytesIO(content))
        kind = source.format  # from the file's content, whatever its name or declared type says
        if kind not in FORMATS:
            raise BadPhoto("only JPEG, PNG or WebP photos are accepted")
        if source.width * source.height > MAX_PIXELS:
            raise BadPhoto("the photo has too many pixels")
        source = ImageOps.exif_transpose(source)  # turn it the way the camera meant, before the note saying so is dropped
        mode = "RGBA" if kind != "JPEG" and ("A" in source.mode or "transparency" in source.info) else "RGB"
        pixels = source.convert(mode)
        pixels.thumbnail((MAX_SIDE, MAX_SIDE))
        fresh = Image.frombytes(pixels.mode, pixels.size, pixels.tobytes())  # pixels only: no EXIF, no text chunks, no profile
    except BadPhoto:
        raise
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        raise BadPhoto("the file is not a readable photo") from exc
    out = io.BytesIO()
    fresh.save(out, kind, **({"quality": 85} if kind != "PNG" else {"optimize": True}))
    mime, extension = FORMATS[kind]
    return out.getvalue(), mime, extension


def _folder() -> Path:
    folder = Path(settings.UPLOAD_DIR)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def add(db: Session, ticket: Ticket, kind: str, content: bytes, *, actor_type: str, actor_id: str, dispute_number: int | None = None,
        position: gps_photo.Position | None = None) -> Attachment:
    """Stores one photo and commits. Raises BadPhoto. `dispute_number` says which dispute a citizen's photo came with.
    `position`: where and when a GPS photo was taken (docs/DECISIONS.md #198)."""
    counted = select(func.count()).select_from(Attachment).where(Attachment.ticket_id == ticket.ticket_id, Attachment.kind == kind)
    if kind == "officer_after":
        # After a dispute the office must be able to show new work, so the limit starts again (docs/DECISIONS.md #189).
        reopened = db.scalar(select(func.max(StatusHistory.ts)).where(StatusHistory.ticket_id == ticket.ticket_id, StatusHistory.to_status == "REOPENED"))
        if reopened is not None:
            counted = counted.where(Attachment.ts > reopened)
    elif kind == "citizen_dispute":
        counted = counted.where(Attachment.dispute_number == dispute_number)
    count = db.scalar(counted)
    if count >= settings.UPLOAD_MAX_PER_TICKET:
        raise BadPhoto(f"this complaint already has {settings.UPLOAD_MAX_PER_TICKET} photos of this kind", 409)
    data, mime, extension = clean(content)
    name = secrets.token_urlsafe(18) + extension
    (_folder() / name).write_bytes(data)
    row = Attachment(ticket_id=ticket.ticket_id, kind=kind, file_name=name, mime=mime, bytes=len(data), uploaded_by=actor_type, dispute_number=dispute_number)
    evidence.describe(row, data, content)  # a fingerprint of the picture; time and position only for the office's photo
    if position is not None:
        row.lat, row.lon, row.accuracy_m = position.lat, position.lon, position.accuracy_m
        row.position_source, row.taken_at = position.source, position.taken_at
    db.add(row)
    db.flush()
    write_audit(
        db, actor_type=actor_type, actor_id=actor_id, step=f"{'citizen' if actor_type == 'CITIZEN' else 'officer'}:photo", action="photo_added",
        ticket_id=ticket.ticket_id, affected_record=f"tickets/{ticket.ticket_id}", output={"kind": kind, "mime": mime, "bytes": len(data), **({"dispute_number": dispute_number} if dispute_number else {}),
                **({"position_source": position.source} if position else {})},  # how the position was obtained, never the position itself
        reason=("Added a photo with the dispute. " if kind == "citizen_dispute" else "Added a photo. ")
        + ("Its position came " + ("with the live capture" if position.source == "live" else "from the photo file") + "; nothing the camera wrote is kept in the stored file."
           if position else "Camera data such as the location was removed before it was stored."),
    )
    if kind == "officer_after":
        # Extension 4 (docs/DECISIONS.md #183): the repair photo is compared with the complaint straight away.
        evidence.assess(db, ticket, row)
    db.commit()
    return row


HELD_BACK = ("pending", "rejected")  # a doubtful repair photo is not shown to the citizen as if it were proof


def listed(db: Session, ticket_id: str, *, for_citizen: bool = False) -> list[dict]:
    """The officer also gets the evidence report and the reviewer's decision; the citizen gets neither, and does not
    see a repair photo that waits for a reviewer or was rejected by one."""
    rows = db.scalars(select(Attachment).where(Attachment.ticket_id == ticket_id).order_by(Attachment.id))
    out = []
    for r in rows:
        if for_citizen and r.review in HELD_BACK:
            continue
        item = {"id": r.id, "kind": r.kind, "mime": r.mime, "bytes": r.bytes, "ts": r.ts.isoformat(), "position_source": r.position_source}
        if r.kind == "citizen_dispute":
            item["dispute_number"] = r.dispute_number
        if not for_citizen and r.kind == "officer_after":
            item |= {"evidence": r.evidence, "review": r.review, "review_note": r.review_note,
                     "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None}
        out.append(item)
    return out


def read(db: Session, ticket_id: str, attachment_id: int, *, for_citizen: bool = False) -> tuple[bytes, str] | None:
    row = db.get(Attachment, attachment_id)
    if row is None or row.ticket_id != ticket_id or row.kind not in KINDS or (for_citizen and row.review in HELD_BACK):
        return None
    path = _folder() / Path(row.file_name).name  # the stored name is ours, but never walk outside the folder
    if not path.is_file():
        return None
    data = path.read_bytes()
    ticket = db.get(Ticket, ticket_id)
    if row.position_source and row.lat is not None and row.lon is not None and not protected(db, ticket):
        # The band is drawn now, from the row: the stored picture stays clean for the checks, and a complaint that
        # turns out to be protected never shows a position (docs/DECISIONS.md #198).
        data = gps_photo.stamp(data, gps_photo.lines(
            locality=ticket.locality, taluka=ticket.taluka, lat=float(row.lat), lon=float(row.lon),
            accuracy_m=float(row.accuracy_m) if row.accuracy_m is not None else None, taken_at=row.taken_at or row.ts,
            ticket_id=ticket_id, by="Citizen" if row.kind in CITIZEN_KINDS else "Officer", source=row.position_source))
    return data, row.mime


def known_protected(db: Session, ticket: Ticket) -> bool:
    """Already known to be sensitive or identity-hiding: no location is asked of such a photo (docs/DECISIONS.md #198)."""
    category = db.get(Category, ticket.category_id) if ticket.category_id else None
    return bool(ticket.identity_protected or (category and (category.sensitive or category.identity_hiding)))


def protected(db: Session, ticket: Ticket | None) -> bool:
    """Sensitive and identity-hiding complaints, and any complaint whose kind is not known yet."""
    if ticket is None or ticket.identity_protected or ticket.category_id is None:
        return True
    category = db.get(Category, ticket.category_id)
    return category is None or category.sensitive or category.identity_hiding
