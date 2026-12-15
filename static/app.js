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
          "Imagery: Esri, Maxar, Earthstar Geographics. Data: Montana State Library, USGS PAD-US, Open-Meteo, OpenStreetMap contributors, USGS 3DEP",
      },
    },
    layers: [{ id: "imagery", type: "raster", source: "imagery" }],
  },
});
map.addControl(new maplibregl.NavigationControl({ visualizePitch: false }), "top-left");
map.on("style.load", () => {
  if (map.setProjection) map.setProjection({ type: "globe" });
});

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
  try {
    const res = await fetch(`/api/brief?lat=${lat}&lon=${lon}`, { signal: controller.signal });
    if (!res.ok) throw new Error("status " + res.status);
    const brief = await res.json();
    statusEl.hidden = true;
    render(brief);
  } catch (err) {
    if (err.name === "AbortError") return;
    statusEl.className = "status failed";
    statusEl.textContent = "The brief did not come back.";
  }
}

map.on("click", (e) => {
  const lat = e.lngLat.lat;
  const lon = wrapLon(e.lngLat.lng);
  if (!marker) {
    marker = new maplibregl.Marker({ color: "#1e4636" }).setLngLat(e.lngLat).addTo(map);
  } else {
    marker.setLngLat(e.lngLat);
  }
  readGround(lat, lon);
});
