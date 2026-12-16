from pathlib import Path

import httpx
from fastapi import FastAPI, Query
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .brief import build_brief

STATIC = Path(__file__).resolve().parent.parent / "static"

app = FastAPI(title="Allodium")


@app.get("/api/brief")
async def brief(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
):
    return await build_brief(lat, lon)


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
