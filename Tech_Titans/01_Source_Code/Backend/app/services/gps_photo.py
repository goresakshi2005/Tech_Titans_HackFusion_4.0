"""GPS photos (docs/DECISIONS.md #198). A photo is accepted only with a position: read by the browser at the moment
of capture ("live"), or written into the file by the camera ("file") together with a recent time. The stored file
stays the clean picture; the band with the place, the position and the time is drawn when the photo is shown, and
never for a protected complaint."""
from __future__ import annotations

import datetime as dt
import io
from dataclasses import dataclass

from PIL import Image, ImageDraw, ImageFont

from app.config import settings
from app.services import evidence

CLOCK_SLACK = dt.timedelta(hours=1)  # camera clocks are rarely exact
BAND = (11, 42, 82)  # the navy of the console
MESSAGES = {
    "no_location": "the photo has no location",
    "no_time": "the photo does not say when it was taken",
    "too_old": "the photo was taken too long ago",
    "bad_time": "the photo's time is in the future",
    "before_complaint": "the photo was taken before the complaint was filed",
}


class Refused(ValueError):
    """The photo is not a GPS photo. `code` is one of MESSAGES; the API answers 422 with `code: message`."""

    def __init__(self, code: str) -> None:
        super().__init__(f"{code}: {MESSAGES[code]}")
        self.code = code


@dataclass(frozen=True)
class Position:
    lat: float
    lon: float
    accuracy_m: float | None
    source: str  # live | file
    taken_at: dt.datetime


def _valid(lat: float | None, lon: float | None) -> bool:
    return lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)


def position_of(content: bytes, *, lat: float | None, lon: float | None, accuracy_m: float | None, live: bool,
                now: dt.datetime | None = None, required: bool | None = None, not_before: dt.datetime | None = None) -> Position | None:
    """The position this upload carries. Raises Refused when GPS photos are required and it carries none. Where the
    rule does not apply (PHOTO_GPS_REQUIRED off, or `required` false for a protected complaint) a plain photo is
    accepted and None is returned. `not_before`: a photo of finished work cannot be older than its complaint."""
    now = now or dt.datetime.now(dt.UTC)
    required = settings.PHOTO_GPS_REQUIRED if required is None else required and settings.PHOTO_GPS_REQUIRED
    if live:
        # Taken in the page: the browser read the position with the picture, and the time is the server's own.
        if _valid(lat, lon):
            accuracy = round(accuracy_m, 1) if accuracy_m is not None and 0 <= accuracy_m < 100_000 else None
            return Position(round(lat, 6), round(lon, 6), accuracy, "live", now)
        if required:
            raise Refused("no_location")
        return None
    facts = evidence.camera_facts(content, places=6)
    problem = ("no_location" if not _valid(facts["lat"], facts["lon"]) else
               "no_time" if facts["taken_at"] is None else
               "bad_time" if facts["taken_at"] > now + CLOCK_SLACK else
               "too_old" if facts["taken_at"] < now - dt.timedelta(hours=settings.PHOTO_GPS_MAX_AGE_HOURS) else
               "before_complaint" if not_before is not None and facts["taken_at"] < not_before - CLOCK_SLACK else None)
    if problem:
        if required:
            raise Refused(problem)
        return None
    return Position(facts["lat"], facts["lon"], None, "file", facts["taken_at"])


def _ascii(text: str | None) -> str:
    """The band is drawn with a Latin font, so a place written in another script is left out, not shown as boxes."""
    return text if text and text.isascii() else ""


def lines(*, locality: str | None, taluka: str | None, lat: float, lon: float, accuracy_m: float | None, taken_at: dt.datetime,
          ticket_id: str, by: str, source: str) -> list[str]:
    place = ", ".join(p for p in (_ascii(locality), f"{_ascii(taluka)} taluka" if _ascii(taluka) else "") if p)
    local = taken_at.astimezone(dt.timezone(dt.timedelta(minutes=settings.EVIDENCE_CAMERA_UTC_OFFSET_MINUTES)))
    exact = f"Lat {lat:.6f}  Long {lon:.6f}" + (f"  +/- {accuracy_m:.0f} m" if accuracy_m is not None else "")
    return [line for line in (place, exact, f"{local:%d %b %Y, %H:%M}  |  {ticket_id}  |  {by}  |  {'Live capture' if source == 'live' else 'Photo file'}") if line]


def stamp(data: bytes, text: list[str]) -> bytes:
    """The picture with a band added under it. Nothing in the picture is covered or changed."""
    picture = Image.open(io.BytesIO(data))
    kind = picture.format or "JPEG"
    picture = picture.convert("RGB")
    size = max(13, picture.width // 42)
    fonts = [ImageFont.load_default(size=size + 2)] + [ImageFont.load_default(size=size)] * (len(text) - 1)
    pad, gap = size, size // 3
    height = 2 * pad + sum(f.getbbox(t)[3] for f, t in zip(fonts, text)) + gap * (len(text) - 1)
    out = Image.new("RGB", (picture.width, picture.height + height), BAND)
    out.paste(picture, (0, 0))
    draw, y = ImageDraw.Draw(out), picture.height + pad
    for i, (font, line) in enumerate(zip(fonts, text)):
        while font.getlength(line) > picture.width - 2 * pad and len(line) > 10:  # a narrow picture: cut, never overflow
            line = line[:-2]
        draw.text((pad, y), line, font=font, fill=(255, 255, 255) if i == 0 else (202, 220, 252))
        y += font.getbbox(line)[3] + gap
    buffer = io.BytesIO()
    out.save(buffer, kind, **({"quality": 88} if kind != "PNG" else {"optimize": True}))
    return buffer.getvalue()
