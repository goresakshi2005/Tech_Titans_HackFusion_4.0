"""Builds apps/web/src/geo/talukas.json: the outline of each taluka named in the history CSV, as SVG paths.

    python scripts/build_taluka_map.py path/to/geoBoundaries-IND-ADM3_simplified.geojson

Boundaries: geoBoundaries gbOpen IND ADM3 (source: Pathways Data Pvt. Ltd., lgdirectory.gov.in), Open Database
License 1.0. https://www.geoboundaries.org/api/current/gbOpen/IND/ADM3/
The taluka names come from data/mock_grievance_history.csv, never from a list in this file. A boundary is matched to
a name by spelling, among the boundaries inside the box below, and the run stops if a name has no clear match.
"""
from __future__ import annotations

import csv
import difflib
import json
import math
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "apps/web/src/geo/talukas.json"
BOX = (76.8, 18.2, 78.5, 20.0)  # lon/lat box around Nanded district: keeps same-named places elsewhere in India out
WIDTH = 600
MIN_MATCH = 0.7


def rings(geometry: dict) -> list[list[list[float]]]:
    polygons = [geometry["coordinates"]] if geometry["type"] == "Polygon" else geometry["coordinates"]
    return [ring for polygon in polygons for ring in polygon[:1]]  # outer rings; no taluka here has a hole that matters


def area_and_centre(ring: list[list[float]]) -> tuple[float, float, float]:
    a = cx = cy = 0.0
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        cross = x0 * y1 - x1 * y0
        a += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    return abs(a) / 2, cx / (3 * a), cy / (3 * a)


def plain(name: str) -> str:
    return re.sub(r"\(.*?\)|[^a-z]", "", name.lower())


def main(source: str) -> None:
    with open(ROOT / "data/mock_grievance_history.csv", encoding="utf-8-sig", newline="") as f:
        names = sorted({row["broad_location_taluka"].strip() for row in csv.DictReader(f)} - {""})
    features = json.load(open(source, encoding="utf-8"))["features"]
    nearby = []
    for feature in features:
        pts = [p for ring in rings(feature["geometry"]) for p in ring]
        x, y = sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts)
        if BOX[0] < x < BOX[2] and BOX[1] < y < BOX[3]:
            nearby.append(feature)

    chosen: dict[str, dict] = {}
    for name in names:
        score, feature = max(((difflib.SequenceMatcher(None, plain(name), plain(f["properties"]["shapeName"])).ratio(), f) for f in nearby), key=lambda m: m[0])
        if score < MIN_MATCH:
            sys.exit(f"no boundary for {name!r} (best: {feature['properties']['shapeName']!r}, {score:.2f})")
        chosen[name] = feature
        print(f"{name:14} <- {feature['properties']['shapeName']} ({score:.2f})")
    if len({f["properties"]["shapeID"] for f in chosen.values()}) != len(chosen):
        sys.exit("two names matched the same boundary")

    every = [p for f in chosen.values() for ring in rings(f["geometry"]) for p in ring]
    lon0, lon1 = min(p[0] for p in every), max(p[0] for p in every)
    lat0, lat1 = min(p[1] for p in every), max(p[1] for p in every)
    squeeze = math.cos(math.radians((lat0 + lat1) / 2))  # a degree of longitude is shorter than one of latitude here
    scale = WIDTH / ((lon1 - lon0) * squeeze)

    def project(p: list[float]) -> list[float]:
        return [round((p[0] - lon0) * squeeze * scale, 1), round((lat1 - p[1]) * scale, 1)]

    shapes = []
    for name, feature in chosen.items():
        drawn = [[project(p) for p in ring] for ring in rings(feature["geometry"])]
        _, x, y = max(area_and_centre(ring) for ring in drawn)
        path = "".join("M" + "L".join(f"{px:g},{py:g}" for px, py in ring) + "Z" for ring in drawn)
        shapes.append({"name": name, "d": path, "x": round(x, 1), "y": round(y, 1)})
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({
        "source": "geoBoundaries gbOpen IND ADM3 (Pathways Data Pvt. Ltd., lgdirectory.gov.in), simplified",
        "licence": "Open Database License 1.0",
        "url": "https://www.geoboundaries.org/api/current/gbOpen/IND/ADM3/",
        "width": WIDTH, "height": math.ceil((lat1 - lat0) * scale), "shapes": shapes,
    }, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(shapes)} talukas -> {OUT.relative_to(ROOT)} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1])
