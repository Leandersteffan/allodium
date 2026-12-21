import os
from pathlib import Path

import httpx
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import owner
from .brief import build_brief

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"


def load_env(path=ROOT / ".env"):
    """KEY=VALUE lines from .env, for local settings such as ALLODIUM_PERSON_PAGES. The real environment wins."""
    try:
        text = path.read_text()
    except OSError:
        return
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()

app = FastAPI(title="Allodium")


@app.get("/api/brief")
async def brief(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
):
    return await build_brief(lat, lon)


@app.get("/api/owner")
async def owner_page(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
):
    """The owner at a map point. There is no name parameter: nobody can ask for a page by typing a name."""
    out = await owner.header(lat, lon)
    if out is None:
        return JSONResponse({"error": owner.REFUSE}, status_code=404)
    return out


@app.get("/api/owner/{name}")
async def owner_section(
    name: str,
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
):
    if name not in owner.TITLES:
        return JSONResponse({"error": "No such section."}, status_code=404)
    out = await owner.section(name, lat, lon)
    if out is None:
        return JSONResponse({"error": owner.REFUSE}, status_code=404)
    return out


NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_HEADERS = {"User-Agent": "allodium/0.1 (land briefing, personal project)"}


@app.get("/api/search")
async def search(q: str = ""):
    q = q.strip()
    if len(q) < 2:
        return []
    params = {"format": "jsonv2", "limit": 5, "addressdetails": 1, "q": q}
    try:
        async with httpx.AsyncClient(headers=NOMINATIM_HEADERS, timeout=12) as client:
            res = await client.get(NOMINATIM_URL, params=params)
            res.raise_for_status()
            rows = res.json()
        return [
            {
                "label": r["display_name"],
                "lat": float(r["lat"]),
                "lon": float(r["lon"]),
            }
            for r in rows[:5]
        ]
    except (httpx.HTTPError, ValueError, KeyError, TypeError):
        return JSONResponse({"error": "search failed"}, status_code=502)


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")
