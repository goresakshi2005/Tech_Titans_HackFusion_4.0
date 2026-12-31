"""Extension 4: field verification and anti-spoofing (docs/DECISIONS.md #183).

When the office adds a photo of finished work, it is compared with the complaint: the citizen's photo, the place the
citizen shared, the time the complaint was filed, and photos already used on other complaints. The officer is shown
three lists: what matched, what looks suspicious, what remains uncertain.

Rules the code keeps:
- The check is arithmetic and rules, not an AI model, and it changes no status. It cannot prove a repair.
- A missing time, a missing position or an unclear picture is "uncertain": a reason to ask for more evidence, never
  a sign that somebody cheated.
- Anything suspicious puts the photo in front of a human reviewer (`review = pending`). Until a person has decided,
  the complaint cannot be marked resolved (app/services/status.py) and the citizen is not shown the photo."""
from __future__ import annotations

import datetime as dt
import io
import math
from pathlib import Path

from PIL import ExifTags, Image
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.config import settings
from app.db.models import Attachment, Escalation, Ticket
from app.services import photo_match
from app.services.audit import write_audit
from app.services.identity import mask_pii

UNCLEAR_SHARPNESS = 20.0
TOO_DARK, TOO_BRIGHT = 30.0, 235.0
LOOK_BACK = 5000  # how many earlier photos a new one is checked against for reuse
CLOSEST = 3  # ... of which only the nearest few get the full, slower comparison
CLOCK_SLACK = dt.timedelta(hours=1)  # camera clocks are rarely exact
CANNOT_PROVE = "This check compares pictures and camera data. It cannot prove that the repair was done; the citizen still confirms it."


def camera_facts(content: bytes, places: int = 3) -> dict:
    """The time and position the camera wrote into the file, if any. Read before the file is cleaned. `places`:
    decimals kept of the position (3 is about 100 m, 6 is exact)."""
    facts: dict = {"taken_at": None, "lat": None, "lon": None}
    try:
        exif = Image.open(io.BytesIO(content)).getexif()
        text = exif.get_ifd(ExifTags.IFD.Exif).get(ExifTags.Base.DateTimeOriginal) or exif.get(ExifTags.Base.DateTime)
        if text:
            facts["taken_at"] = dt.datetime.strptime(str(text)[:19], "%Y:%m:%d %H:%M:%S").replace(tzinfo=dt.timezone(dt.timedelta(minutes=settings.EVIDENCE_CAMERA_UTC_OFFSET_MINUTES)))
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
        lat, lon = gps.get(ExifTags.GPS.GPSLatitude), gps.get(ExifTags.GPS.GPSLongitude)
        if lat and lon:
            degrees = lambda v: float(v[0]) + float(v[1]) / 60 + float(v[2]) / 3600  # noqa: E731
            facts["lat"] = round(degrees(lat) * (-1 if gps.get(ExifTags.GPS.GPSLatitudeRef) == "S" else 1), places)
            facts["lon"] = round(degrees(lon) * (-1 if gps.get(ExifTags.GPS.GPSLongitudeRef) == "W" else 1), places)
            if not (-90 <= facts["lat"] <= 90 and -180 <= facts["lon"] <= 180):
                facts["lat"] = facts["lon"] = None
    except Exception:  # noqa: BLE001 - camera data is optional and often malformed; the photo is still accepted
        pass
    return facts


def describe(photo: Attachment, cleaned: bytes, content: bytes) -> None:
    """Fills in what the check needs, at upload. A citizen's photo keeps no time and no position."""
    picture = Image.open(io.BytesIO(cleaned))
    photo.fingerprint = photo_match.fingerprint(picture)
    photo.phash = photo_match.dhash(photo.fingerprint)
    photo.quality = photo_match.quality(picture)
    if photo.kind == "officer_after":
        facts = camera_facts(content)
        photo.taken_at, photo.lat, photo.lon = facts["taken_at"], facts["lat"], facts["lon"]


def _print(db: Session, photo: Attachment) -> bytes | None:
    """The photo's fingerprint; made now from the stored file for a photo added before this check existed."""
    if photo.fingerprint is None:
        path = Path(settings.UPLOAD_DIR) / Path(photo.file_name).name
        if not path.is_file():
            return None
        try:
            photo.fingerprint = photo_match.open_fingerprint(path.read_bytes())
            photo.phash = photo_match.dhash(photo.fingerprint)
        except Exception:  # noqa: BLE001
            return None
    return photo.fingerprint


def _metres(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 6_371_000 * 2 * math.asin(math.sqrt(a))


def _far(metres: float) -> str:
    return f"{metres / 1000:.1f} km" if metres >= 1000 else f"{round(metres, -1):.0f} m"


def assess(db: Session, ticket: Ticket, photo: Attachment, now: dt.datetime | None = None) -> dict:
    """Compares one office photo with everything known about the complaint and stores the report on the photo."""
    now = now or dt.datetime.now(dt.UTC)
    matched: list[str] = []
    suspicious: list[str] = []
    uncertain: list[str] = []
    mine = _print(db, photo)

    # 1. The picture itself.
    q = photo.quality or {}
    if q and (q.get("sharpness", 999) < UNCLEAR_SHARPNESS or not TOO_DARK <= q.get("brightness", 128) <= TOO_BRIGHT):
        uncertain.append("The picture is blurred, too dark or too bright to judge. Ask for a clearer photo.")

    # 2. Against the citizen's photos of this complaint, those sent with a dispute included (docs/DECISIONS.md #188).
    befores = list(db.scalars(select(Attachment).options(undefer(Attachment.fingerprint))
                              .where(Attachment.ticket_id == ticket.ticket_id, Attachment.kind.in_(("citizen_before", "citizen_dispute"))).order_by(Attachment.id)))
    relations = []
    for before in befores:
        theirs = _print(db, before)
        if mine and theirs and photo_match.has_detail(mine) and photo_match.has_detail(theirs):
            relations.append(photo_match.compare(mine, theirs))
    kinds = {r["relation"] for r in relations}
    if not befores:
        uncertain.append("The citizen sent no photo, so there is no picture of the problem to compare with.")
    elif not relations:
        uncertain.append("The photos could not be read for a comparison.")
    elif "copy" in kinds:
        suspicious.append("This is the same picture as the citizen's own photo of the problem, so it cannot show the repair.")
    elif "crop" in kinds:
        suspicious.append("This looks like a cut-out part of the citizen's photo, not a new photo of the place.")
    elif "contains" in kinds:
        suspicious.append("The citizen's photo looks like a cut-out part of this one, so both seem to come from one older picture.")
    elif "same_view" in kinds:
        view = next(r for r in relations if r["relation"] == "same_view")
        matched.append(
            f"It shows the same view as the citizen's photo. What changed is in the {view['changed_where']} of the picture "
            f"(about {max(1, round(view['changed_share'] * 100))}% of it)."
        )
    else:
        uncertain.append("It could not be lined up with the citizen's photo (another angle or distance). That alone does not mean another place.")

    # 3. A picture already used on another complaint.
    if photo.phash and mine and photo_match.has_detail(mine):
        # Only the short summaries are read for all of them; the full comparison is kept for the few nearest.
        known = db.execute(select(Attachment.id, Attachment.phash).where(
            Attachment.phash.is_not(None), Attachment.ticket_id != ticket.ticket_id, Attachment.id != photo.id,
        ).order_by(Attachment.id.desc()).limit(LOOK_BACK)).all()
        near = sorted((photo_match.distance(photo.phash, h), i) for i, h in known)
        for _, other_id in [n for n in near if n[0] <= photo_match.NEAR][:CLOSEST]:
            other = db.get(Attachment, other_id, options=[undefer(Attachment.fingerprint)])
            if other.fingerprint and photo_match.compare(mine, other.fingerprint)["relation"] in ("copy", "crop", "contains"):
                suspicious.append(f"The same picture was already used on another complaint ({other.ticket_id}).")
                break
        else:
            matched.append("The picture was not used on any other complaint.")

    # 4. When it was taken. Shown in the camera's own time zone, whatever zone the stored time came back in.
    zone = dt.timezone(dt.timedelta(minutes=settings.EVIDENCE_CAMERA_UTC_OFFSET_MINUTES))
    if photo.taken_at is None:
        uncertain.append("The photo carries no time, so it is not known when it was taken. Ask for one straight from the camera.")
    elif photo.taken_at < ticket.created_at - CLOCK_SLACK:
        suspicious.append(f"The camera says it was taken on {photo.taken_at.astimezone(zone):%d %b %Y, %H:%M}, before the complaint was filed ({ticket.created_at.astimezone(zone):%d %b %Y, %H:%M}).")
    elif photo.taken_at > now + dt.timedelta(days=1):
        uncertain.append("The camera's date is in the future, so its clock cannot be trusted.")
    else:
        matched.append(f"The camera says it was taken on {photo.taken_at.astimezone(zone):%d %b %Y, %H:%M}, after the complaint was filed.")

    # 5. Where it was taken.
    if photo.lat is None or photo.lon is None:
        uncertain.append("The photo carries no position, so the place cannot be checked from it.")
    elif ticket.lat is None or ticket.lon is None:
        uncertain.append("The citizen shared no position, so the photo's place cannot be compared.")
    else:
        away = _metres(float(ticket.lat), float(ticket.lon), float(photo.lat), float(photo.lon))
        if away > settings.EVIDENCE_MAX_DISTANCE_M:
            suspicious.append(f"The camera's position is about {_far(away)} from the place the citizen reported.")
        else:
            matched.append(f"The camera's position is within {_far(max(away, 100))} of the place the citizen reported.")

    result = "needs_review" if suspicious else "more_evidence" if uncertain else "plausible"
    report = {
        "result": result, "matched": matched, "suspicious": suspicious, "uncertain": uncertain,
        "checked_at": now.isoformat(), "advice_only": True, "note": CANNOT_PROVE,
    }
    photo.evidence = report
    if suspicious and photo.review is None:
        photo.review = "pending"
        db.add(Escalation(
            ticket_id=ticket.ticket_id, kind="evidence_review", level=ticket.escalation_level, trigger_key=f"evidence:{photo.id}",
            reason="The photo of the finished work needs a human review: " + " ".join(suspicious),
        ))
    write_audit(
        db, actor_type="AI_SYSTEM", actor_id="evidence_check", step="evidence_check", action="evidence_checked", ticket_id=ticket.ticket_id,
        affected_record=f"attachments/{photo.id}",
        output={"photo": photo.id, "result": result, "matched": len(matched), "suspicious": len(suspicious), "uncertain": len(uncertain),
                "sent_to_reviewer": bool(suspicious)},
        reason={"needs_review": "The repair photo looks doubtful and was sent to a human reviewer. ", "more_evidence": "The repair photo leaves open questions; more evidence would help. ",
                "plausible": "Nothing in the repair photo contradicts the complaint. "}[result] + "Rules in code, no AI model; the status was not changed.",
    )
    return report


def decide(db: Session, ticket: Ticket, photo: Attachment, accept: bool, note: str, reviewer: str) -> None:
    """The human reviewer's decision on a doubtful photo. Only this lifts the hold on the complaint."""
    photo.review = "accepted" if accept else "rejected"
    photo.reviewed_by, photo.review_note, photo.reviewed_at = reviewer, mask_pii(note), dt.datetime.now(dt.UTC)
    for alert in db.scalars(select(Escalation).where(Escalation.ticket_id == ticket.ticket_id, Escalation.trigger_key == f"evidence:{photo.id}")):
        alert.acknowledged = True
    write_audit(
        db, actor_type="HUMAN_OFFICER", actor_id=reviewer, step="officer:evidence_review", action=f"evidence_{photo.review}", ticket_id=ticket.ticket_id,
        affected_record=f"attachments/{photo.id}", output={"photo": photo.id, "review": photo.review},
        reason=f"A reviewer {photo.review} the repair photo after looking at it. {photo.review_note}",
    )


def waiting_for_review(db: Session, ticket_id: str) -> list[int]:
    return list(db.scalars(select(Attachment.id).where(Attachment.ticket_id == ticket_id, Attachment.review == "pending").order_by(Attachment.id)))
