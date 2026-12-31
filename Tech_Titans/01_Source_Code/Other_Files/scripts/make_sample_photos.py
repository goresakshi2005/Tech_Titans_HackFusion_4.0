"""Draws the sample photos for the field-verification demo (docs/DECISIONS.md #183) into data/sample_photos/.

They are drawings made by this script, not photographs of real places, so nothing here shows a real person or
address. Each file carries the camera data (time and position) that a phone would write, or deliberately none.

  1_citizen_pothole.jpg        the problem, as the citizen would send it
  2_repair_plausible.jpg       the same street, pothole patched, taken later at the same place
  3_repair_reused_crop.jpg     a cut-out part of the citizen's own photo, with no camera data
  4_repair_other_place.jpg     another street, 6 km away, dated before the complaint

Run:  python scripts/make_sample_photos.py [--filed "2026-12-30 09:00"] [--lat 19.153 --lon 77.321]"""
from __future__ import annotations

import argparse
import datetime as dt
import random
from pathlib import Path

import numpy as np
from PIL import ExifTags, Image, ImageDraw

OUT = Path(__file__).resolve().parents[1] / "data" / "sample_photos"
W, H = 1200, 900


def street(seed: int, pothole: bool, grain: int) -> Image.Image:
    r = random.Random(seed)
    horizon = H // 3 + r.randint(-40, 40)
    img = Image.new("RGB", (W, H), (r.randint(85, 105),) * 3)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, horizon], fill=(150 + r.randint(-15, 15), 185, 225))
    for _ in range(7):  # buildings with windows
        x, bw, bh = r.randint(-40, W - 120), r.randint(90, 230), r.randint(110, 260)
        d.rectangle([x, horizon - bh, x + bw, horizon], fill=tuple(r.randint(90, 220) for _ in range(3)))
        for k in range(bw // 45):
            d.rectangle([x + 12 + k * 45, horizon - bh + 20, x + 34 + k * 45, horizon - bh + 55], fill=(40, 50, 70))
    edge = r.uniform(0.25, 0.45)
    d.polygon([(0, H), (W * edge, horizon), (W * (edge + 0.07), horizon), (W * 0.2, H)], fill=(120, 110, 90))  # footpath
    lane = r.uniform(0.55, 0.7)
    for y in range(horizon + 40, H, 105):
        d.rectangle([W * lane, y, W * (lane + 0.02), y + 52], fill=(230, 230, 230))
    for _ in range(60):  # stones and stains
        x, y = r.randint(0, W), r.randint(horizon, H)
        d.ellipse([x, y, x + r.randint(4, 20), y + r.randint(3, 11)], fill=(r.randint(70, 125),) * 3)
    cx, cy = int(W * r.uniform(0.45, 0.6)), int(H * r.uniform(0.66, 0.76))
    if pothole:
        d.ellipse([cx - 170, cy - 70, cx + 170, cy + 70], fill=(45, 38, 32))
        d.ellipse([cx - 120, cy - 40, cx + 90, cy + 45], fill=(70, 80, 95))  # water in it
    else:
        d.ellipse([cx - 185, cy - 80, cx + 185, cy + 80], fill=(58, 58, 62))  # fresh tar
    noise = np.random.default_rng(grain).normal(0, 7, (H, W, 3))  # every real photo has its own grain
    return Image.fromarray(np.clip(np.asarray(img).astype(np.float32) + noise, 0, 255).astype(np.uint8))


def camera(taken: dt.datetime | None, lat: float | None, lon: float | None) -> Image.Exif:
    exif = Image.Exif()
    if taken:
        exif[ExifTags.Base.DateTime] = taken.strftime("%Y:%m:%d %H:%M:%S")
        exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] = taken.strftime("%Y:%m:%d %H:%M:%S")
    if lat is not None and lon is not None:
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
        dms = lambda v: (float(int(v)), float(int(v * 60 % 60)), round(v * 3600 % 60, 2))  # noqa: E731
        gps[ExifTags.GPS.GPSLatitudeRef], gps[ExifTags.GPS.GPSLatitude] = "N", dms(lat)
        gps[ExifTags.GPS.GPSLongitudeRef], gps[ExifTags.GPS.GPSLongitude] = "E", dms(lon)
    return exif


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--filed", default=None, help='when the complaint was filed, local time, "YYYY-MM-DD HH:MM" (default: now)')
    p.add_argument("--lat", type=float, default=19.153)
    p.add_argument("--lon", type=float, default=77.321)
    a = p.parse_args()
    filed = dt.datetime.strptime(a.filed, "%Y-%m-%d %H:%M") if a.filed else dt.datetime.now()
    OUT.mkdir(parents=True, exist_ok=True)
    before = street(1, True, grain=11)
    before.save(OUT / "1_citizen_pothole.jpg", quality=88, exif=camera(filed - dt.timedelta(minutes=20), a.lat, a.lon))
    street(1, False, grain=12).save(OUT / "2_repair_plausible.jpg", quality=88, exif=camera(filed + dt.timedelta(hours=3), a.lat + 0.0004, a.lon))
    before.crop((260, 330, 1040, 880)).save(OUT / "3_repair_reused_crop.jpg", quality=80)  # no camera data at all
    street(8, False, grain=13).save(OUT / "4_repair_other_place.jpg", quality=88, exif=camera(filed - dt.timedelta(days=40), a.lat + 0.054, a.lon + 0.01))
    for f in sorted(OUT.glob("*.jpg")):
        print(f"{f.name}  {f.stat().st_size // 1000} KB")


if __name__ == "__main__":
    main()
