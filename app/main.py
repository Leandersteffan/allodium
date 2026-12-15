from pathlib import Path

from fastapi import FastAPI, Query
from fastapi.responses import FileResponse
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


@app.get("/")
async def index():
    return FileResponse(STATIC / "index.html")


app.mount("/", StaticFiles(directory=STATIC), name="static")
