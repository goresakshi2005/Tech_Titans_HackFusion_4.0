"""Serve the built web app from the API, for a deployment that runs one container (docs/DECISIONS.md #173).

Off unless WEB_DIST names the folder `npm run build` wrote. Docker Compose and local runs do not set it:
there the web app has its own server and reaches the API through a proxy."""
from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

# Paths that belong to the API. An unknown one stays a 404 in JSON and never becomes the web page.
API_PREFIXES = ("api", "open311", "docs", "redoc", "openapi.json")


def mount_web(app: FastAPI, dist: Path) -> None:
    """Add the web app as the last route: a real file is sent as it is, every other path gets index.html,
    because the pages (/citizen, /officer/queue, ...) are routes inside the app, not files."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise RuntimeError(f"WEB_DIST={dist} holds no index.html; build the web app first")

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> FileResponse:
        if path.split("/", 1)[0] in API_PREFIXES:
            raise HTTPException(status_code=404, detail="not found")
        file = (root / path).resolve()
        if path and file.is_file() and root in file.parents:
            # Vite puts a content hash in the names under assets/, so those may be kept for good.
            keep = "public, max-age=31536000, immutable" if path.startswith("assets/") else "no-cache"
            return FileResponse(file, headers={"Cache-Control": keep})
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
