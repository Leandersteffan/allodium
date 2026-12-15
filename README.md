# Allodium

Allodium is land held in your own right, free of a lord. The site tells you whether a piece of ground is that, and what the ground actually is.

## What you get when you click

A short briefing on that point. Six parts:

- Who holds it.
- What kind of land it is.
- How cold the winter runs.
- Where the nearest water is.
- Where the nearest power line is.
- How hard it is to reach, with elevation and slope.

Each part names its source. If a service does not answer, that part says so. The rest still arrives.

## What version one actually does

- World map. It opens on western Montana and zooms out to the whole earth.
- Montana tax roll for the holder.
- US public-land inventory for the manager.
- Winter from a model, January only, 2015 through 2024.
- Water, springs, power lines, and roads from OpenStreetMap.
- Elevation from USGS 3DEP, or Copernicus 90 m when 3DEP is silent. Slope over 90 m.
- No invented water quality.

## What it refuses to pretend

- A stream is not drinking water. It is not a water right.
- A national forest is not a free lot.
- A missing road is not proof you cannot get there.
- January numbers smear a valley and a ridge together.
- Owner mailing addresses are not shown.
- There is no search by person name. You click the ground.

## Where it goes

- More state and country ownership files.
- Assessed water quality where a government publishes it.
- A sharper winter grid in mountains.
- Wilderness designation as its own layer.

The click stays the same.

## Sources

- Montana cadastral parcels: https://gisservice.mt.gov/ArcGIS/rest/services/msdi_cadastral_map_v1/MapServer/1/query
- USGS PAD-US 4.1 fee layer: https://edits.nationalmap.gov/arcgis/rest/services/PAD-US/PAD_US_4_1/MapServer/0/query
- Open-Meteo archive (ERA5): https://archive-api.open-meteo.com/v1/archive
- Overpass, OpenStreetMap: https://overpass.kumi.systems/api/interpreter, https://overpass.openstreetmap.fr/api/interpreter, and https://overpass-api.de/api/interpreter
- USGS 3DEP point elevation: https://epqs.nationalmap.gov/v1/json
- Open-Meteo elevation (Copernicus 90 m): https://api.open-meteo.com/v1/elevation
- Imagery: Esri World Imagery, https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}

## Run it

```
py -3 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8766
```

Then open http://127.0.0.1:8766.

Port 8765 is often already taken on this machine. 8766 is the one this project uses.
