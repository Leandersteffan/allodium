const coordsEl = document.getElementById("coords");
const statusEl = document.getElementById("status");
const headlineEl = document.getElementById("headline");
const sectionsEl = document.getElementById("sections");

const map = new maplibregl.Map({
  container: "map",
  center: [-113.5, 47.0],
  zoom: 6,
  minZoom: 0,
  maxZoom: 18,
  style: {
    version: 8,
    sources: {
      imagery: {
        type: "raster",
        tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
        tileSize: 256,
        maxzoom: 19,
        attribution:
          "Imagery: Esri, Maxar, Earthstar Geographics. Borders: Natural Earth. Data: Montana State Library, USGS PAD-US, Open-Meteo, OpenStreetMap contributors, USGS 3DEP, Impact Observatory, Microsoft, ISRIC SoilGrids, FEMA, BIA, NRCan",
      },
    },
    layers: [{ id: "imagery", type: "raster", source: "imagery" }],
  },
});
map.addControl(new maplibregl.NavigationControl({ visualizePitch: false }), "top-left");
map.on("style.load", () => {
  if (map.setProjection) map.setProjection({ type: "globe" });
  addBorders();
  addParcelLayers();
});

const NE = "https://d2ad6b4ur7yvpq.cloudfront.net/naturalearth-3.3.0/";

function addBorders() {
  if (map.getSource("borders-countries")) return;
  map.addSource("borders-countries", {
    type: "geojson",
    data: NE + "ne_110m_admin_0_boundary_lines_land.geojson",
  });
  map.addSource("borders-states", {
    type: "geojson",
    data: NE + "ne_50m_admin_1_states_provinces_lines.geojson",
  });
  const round = { "line-join": "round", "line-cap": "round" };
  map.addLayer({
    id: "borders-states-dark",
    type: "line",
    source: "borders-states",
    minzoom: 4,
    layout: round,
    paint: { "line-color": "#1c1915", "line-width": 2, "line-opacity": 0.8 },
  });
  map.addLayer({
    id: "borders-states-light",
    type: "line",
    source: "borders-states",
    minzoom: 4,
    layout: round,
    paint: { "line-color": "#f3efe6", "line-width": 0.8 },
  });
  map.addLayer({
    id: "borders-countries-dark",
    type: "line",
    source: "borders-countries",
    layout: round,
    paint: { "line-color": "#1c1915", "line-width": 3.2, "line-opacity": 0.85 },
  });
  map.addLayer({
    id: "borders-countries-light",
    type: "line",
    source: "borders-countries",
    layout: round,
    paint: { "line-color": "#f3efe6", "line-width": 1.4 },
  });
}

const EMPTY = { type: "FeatureCollection", features: [] };
const PARCEL_RED = "#e24b4a";

function addParcelLayers() {
  if (map.getSource("parcel")) return;
  map.addSource("parcel", { type: "geojson", data: EMPTY });
  map.addLayer({
    id: "parcel-fill",
    type: "fill",
    source: "parcel",
    paint: { "fill-color": PARCEL_RED, "fill-opacity": 0.12 },
  });
  const round = { "line-join": "round", "line-cap": "round" };
  map.addLayer({
    id: "parcel-halo",
    type: "line",
    source: "parcel",
    layout: round,
    paint: { "line-color": "#f3efe6", "line-width": 5, "line-opacity": 0.85 },
  });
  map.addLayer({
    id: "parcel-line",
    type: "line",
    source: "parcel",
    layout: round,
    paint: { "line-color": PARCEL_RED, "line-width": 2.5 },
  });
}

function shapeBounds(shape) {
  const b = new maplibregl.LngLatBounds();
  for (const poly of shape.coordinates) for (const ring of poly) for (const pt of ring) b.extend(pt);
  return b;
}

function clearParcel() {
  const src = map.getSource("parcel");
  if (src) src.setData(EMPTY);
}

// The outline of the parcel the brief names. Dashed when the file only had a nearby parcel.
// The map moves only when the outline runs past the edge of the view, and then it only zooms out.
function showParcel(parcel) {
  const src = map.getSource("parcel");
  if (!src || !parcel || !parcel.shape) return;
  // Dash lengths count in line widths, so the halo's are halved to line up with the red line's.
  map.setPaintProperty("parcel-halo", "line-dasharray", parcel.nearest ? [1, 0.8] : undefined);
  map.setPaintProperty("parcel-line", "line-dasharray", parcel.nearest ? [2, 1.6] : undefined);
  src.setData({ type: "Feature", properties: {}, geometry: parcel.shape });
  const bounds = shapeBounds(parcel.shape);
  const view = map.getBounds();
  if (view.contains(bounds.getSouthWest()) && view.contains(bounds.getNorthEast())) return;
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  map.fitBounds(bounds, { padding: 60, maxZoom: map.getZoom(), duration: reduce ? 0 : 600 });
}

let marker = null;
let controller = null;

function wrapLon(lon) {
  return ((((lon + 180) % 360) + 360) % 360) - 180;
}

function render(brief) {
  headlineEl.textContent = brief.headline;
  sectionsEl.replaceChildren();
  for (const s of brief.sections) {
    const block = document.createElement("section");
    block.className = "block " + s.status;
    const h = document.createElement("h2");
    h.textContent = s.title;
    block.appendChild(h);
    for (const line of s.lines) {
      const p = document.createElement("p");
      p.textContent = line;
      block.appendChild(p);
    }
    for (const link of s.links || []) {
      if (!/^https:\/\//.test(link.url)) continue;
      const p = document.createElement("p");
      const a = document.createElement("a");
      a.href = link.url;
      a.textContent = link.label;
      a.target = "_blank";
      a.rel = "noopener noreferrer";
      p.appendChild(a);
      block.appendChild(p);
    }
    if (s.source) {
      const src = document.createElement("p");
      src.className = "source";
      src.textContent = "Source: " + s.source;
      block.appendChild(src);
    }
    sectionsEl.appendChild(block);
  }
}

async function readGround(lat, lon) {
  if (controller) controller.abort();
  controller = new AbortController();
  coordsEl.textContent = `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
  statusEl.className = "status";
  statusEl.textContent = "Reading the ground.";
  statusEl.hidden = false;
  headlineEl.textContent = "";
  sectionsEl.replaceChildren();
  clearParcel();
  try {
    const res = await fetch(`/api/brief?lat=${lat}&lon=${lon}`, { signal: controller.signal });
    if (!res.ok) throw new Error("status " + res.status);
    const brief = await res.json();
    statusEl.hidden = true;
    render(brief);
    showParcel(brief.parcel);
  } catch (err) {
    if (err.name === "AbortError") return;
    statusEl.className = "status failed";
    statusEl.textContent = "The brief did not come back.";
  }
}

function pick(lngLat) {
  const lat = lngLat.lat;
  const lon = wrapLon(lngLat.lng);
  if (!marker) {
    marker = new maplibregl.Marker({ color: "#1e4636" }).setLngLat(lngLat).addTo(map);
  } else {
    marker.setLngLat(lngLat);
  }
  readGround(lat, lon);
}

map.on("click", (e) => pick(e.lngLat));

const searchForm = document.getElementById("search-form");
const searchInput = document.getElementById("search-input");
const resultsEl = document.getElementById("search-results");
const noteEl = document.getElementById("search-note");
let searchController = null;

function closeResults() {
  resultsEl.replaceChildren();
  resultsEl.hidden = true;
  noteEl.hidden = true;
}

function showNote(text, failed) {
  resultsEl.hidden = true;
  noteEl.textContent = text;
  noteEl.className = "search-note" + (failed ? " failed" : "");
  noteEl.hidden = false;
}

searchForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const q = searchInput.value.trim();
  closeResults();
  if (searchController) searchController.abort();
  if (q.length < 2) return;
  searchController = new AbortController();
  try {
    const res = await fetch("/api/search?q=" + encodeURIComponent(q), {
      signal: searchController.signal,
    });
    if (!res.ok) throw new Error("status " + res.status);
    const places = await res.json();
    if (!places.length) {
      showNote("No place matched.", false);
      return;
    }
    for (const place of places) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = place.label;
      btn.addEventListener("click", () => {
        closeResults();
        const lngLat = new maplibregl.LngLat(place.lon, place.lat);
        map.flyTo({ center: lngLat, zoom: Math.max(map.getZoom(), 14) });
        pick(lngLat);
      });
      li.appendChild(btn);
      resultsEl.appendChild(li);
    }
    resultsEl.hidden = false;
  } catch (err) {
    if (err.name === "AbortError") return;
    showNote("The search did not answer.", true);
  }
});
