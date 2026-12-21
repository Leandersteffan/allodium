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

const HOLDING_RED = "#f0a3a2";

function addHoldingLayers() {
  if (map.getSource("holdings")) return;
  map.addSource("holdings", { type: "geojson", data: EMPTY });
  map.addLayer({
    id: "holdings-fill",
    type: "fill",
    source: "holdings",
    paint: {
      "fill-color": PARCEL_RED,
      "fill-opacity": ["case", ["boolean", ["feature-state", "hover"], false], 0.28, 0.08],
    },
  });
  map.addLayer({
    id: "holdings-guess-line",
    type: "line",
    source: "holdings",
    filter: ["==", ["get", "guess"], true],
    layout: { "line-join": "round", "line-cap": "butt" },
    paint: {
      "line-color": ["case", ["boolean", ["feature-state", "hover"], false], PARCEL_RED, HOLDING_RED],
      "line-width": ["case", ["boolean", ["feature-state", "hover"], false], 3, 1.6],
      "line-dasharray": [2, 2],
    },
  });
  map.addLayer({
    id: "holdings-line",
    type: "line",
    source: "holdings",
    filter: ["!=", ["get", "guess"], true],
    layout: { "line-join": "round", "line-cap": "round" },
    paint: {
      "line-color": ["case", ["boolean", ["feature-state", "hover"], false], PARCEL_RED, HOLDING_RED],
      "line-width": ["case", ["boolean", ["feature-state", "hover"], false], 3, 1.6],
    },
  });
  map.on("mouseenter", "holdings-fill", () => { map.getCanvas().style.cursor = "pointer"; });
  map.on("mouseleave", "holdings-fill", () => { map.getCanvas().style.cursor = ""; });
}

function addParcelLayers() {
  addHoldingLayers();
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
      const m = s.id === "holding" && brief.owner_page && /^(Owner of record|Taxpayer of record|Title owner|Deed holder of record|Grantee of record|Buyer in the sale of [^:]+|Buyer in the latest sale): (.+?)\.?$/.exec(line);
      if (m) {
        // the owner's name is the way into the owner page
        p.appendChild(document.createTextNode(m[1] + ": "));
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "owner-link owner-name-link";
        btn.textContent = m[2];
        btn.title = "Open the owner page";
        btn.addEventListener("click", () => openOwner(brief.lat, brief.lon, true));
        p.appendChild(btn);
        p.appendChild(document.createTextNode("."));
      } else {
        p.textContent = line;
      }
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
    if (s.id === "holding" && brief.owner_page) {
      const p = document.createElement("p");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "owner-link";
      btn.textContent = "Who is this owner? Open the owner page.";
      btn.addEventListener("click", () => openOwner(brief.lat, brief.lon, true));
      p.appendChild(btn);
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
    statusEl.textContent = "The brief did not come back. ";
    statusEl.appendChild(retryButton(() => readGround(lat, lon)));
  }
}

function placeMarker(lngLat) {
  if (!marker) {
    marker = new maplibregl.Marker({ color: "#1e4636" }).setLngLat(lngLat).addTo(map);
  } else {
    marker.setLngLat(lngLat);
  }
}

// A new click on the map leaves the owner page and reads the ground at that point.
function pick(lngLat) {
  const lat = lngLat.lat;
  const lon = wrapLon(lngLat.lng);
  placeMarker(lngLat);
  leaveOwner();
  setUrl(lat, lon, false);
  readGround(lat, lon);
}

map.on("click", (e) => {
  if (owner && map.getLayer("holdings-fill")) {
    const hit = map.queryRenderedFeatures(e.point, { layers: ["holdings-fill"] });
    if (hit.length && owner.lots[hit[0].id]) {
      showLot(owner.lots[hit[0].id]);
      return;
    }
  }
  pick(e.lngLat);
});

// ---------- the owner page ----------

const briefView = document.getElementById("brief-view");
const ownerView = document.getElementById("owner-view");
const lotBar = document.getElementById("lot-bar");
let owner = null; // {lat, lon, lots, ids, controller}
let hovered = null;

function setUrl(lat, lon, isOwner) {
  const q = `?lat=${lat.toFixed(6)}&lon=${lon.toFixed(6)}` + (isOwner ? "&owner" : "");
  if (location.search !== q) history.pushState({ lat, lon, owner: isOwner }, "", "/" + q);
}

function clearHoldings() {
  setHover(null);
  const src = map.getSource("holdings");
  if (src) src.setData(EMPTY);
}

function leaveOwner() {
  if (owner && owner.controller) owner.controller.abort();
  owner = null;
  ownerView.hidden = true;
  ownerView.replaceChildren();
  lotBar.hidden = true;
  briefView.hidden = false;
  clearHoldings();
}

// A person's name opens a Google search for it in a new tab. Nothing but the name goes to Google, and
// noreferrer keeps the map point out of the request.
// The tax bill's city and state go along when the section has them, to find the right person; never a street.
function nameLink(name, place) {
  const a = el("a", "name-search", name);
  a.href = "https://www.google.com/search?q=" + encodeURIComponent(`"${name}"` + (place ? " " + place : ""));
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  a.referrerPolicy = "no-referrer";
  a.title = `Search Google for "${name}"${place ? " " + place : ""} in a new tab`;
  return a;
}

function withNameLinks(p, names, place) {
  const list = (names || []).filter(Boolean).sort((a, b) => b.length - a.length);
  if (!list.length) return p;
  const text = p.textContent;
  const esc = list.map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  const parts = text.split(new RegExp(`(${esc.join("|")})`));
  if (parts.length === 1) return p;
  p.replaceChildren(...parts.map((part, i) => (i % 2 ? nameLink(part, place) : document.createTextNode(part))));
  return p;
}

function retryButton(onClick) {
  const b = el("button", "retry", "Try again");
  b.type = "button";
  b.addEventListener("click", onClick);
  return b;
}

function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text !== undefined && text !== null) e.textContent = text;
  return e;
}

function fmtMoney(v) {
  if (v === null || v === undefined) return "";
  return "$" + Math.round(v).toLocaleString("en-US");
}

function fmtAcres(v) {
  if (v === null || v === undefined) return "";
  return v < 0.1 ? v.toFixed(2) : v.toFixed(1);
}

function linkEl(link) {
  if (!/^https:\/\//.test(link.url)) return null;
  const a = el("a", null, link.label);
  a.href = link.url;
  a.target = "_blank";
  a.rel = "noopener noreferrer";
  if (link.copy) {
    // the state's search page cannot be filled in from a link: copy the name, so it only needs pasting
    const term = typeof link.copy === "string" ? link.copy : owner && owner.name;
    a.title = `Copies "${term}", then opens the state's search. Paste it into the search box.`;
    a.addEventListener("click", () => {
      if (term && navigator.clipboard) navigator.clipboard.writeText(term).catch(() => {});
      const old = a.parentElement && a.parentElement.querySelector(".copied");
      if (old) old.remove();
      if (term) {
        a.after(el("span", "copied",
          ` Copied "${term}". Paste it into the search box. The state may write the name a little differently, ` +
          "so pick the result whose name matches and check its status and agent."));
      }
    });
  }
  return a;
}

function setHover(i) {
  if (!map.getSource("holdings")) return;
  if (hovered !== null) map.setFeatureState({ source: "holdings", id: hovered }, { hover: false });
  hovered = i;
  if (i !== null) map.setFeatureState({ source: "holdings", id: i }, { hover: true });
}

function showHoldings(lots) {
  const src = map.getSource("holdings");
  if (!src) return;
  const features = [];
  lots.forEach((lot, i) => {
    if (lot.shape && !lot.clicked) {
      features.push({ type: "Feature", id: i, properties: { guess: !!lot.guess }, geometry: lot.shape });
    }
  });
  src.setData({ type: "FeatureCollection", features });
}

function holdingsTable(lots, offset, withOwner, withWhy) {
  const wrap = el("div", "holdings" + (withOwner ? " guess" : ""));
  const table = el("table");
  const head = el("tr");
  const cols = withOwner ? ["Owner", "Parcel", "Acres", "Roll value"] : ["Parcel", "Acres", "Roll value", "Bought"];
  if (withWhy) cols.push("Why");
  for (const t of cols) head.appendChild(el("th", null, t));
  const thead = el("thead");
  thead.appendChild(head);
  table.appendChild(thead);
  const body = el("tbody");
  lots.forEach((lot, n) => {
    const i = offset + n;
    const tr = el("tr", lot.clicked ? "clicked" : "");
    tr.tabIndex = 0;
    if (withOwner) tr.appendChild(el("td", null, lot.owner || ""));
    tr.appendChild(el("td", null, (lot.parcel || "no number") + (lot.clicked ? " (clicked)" : "")));
    tr.appendChild(el("td", "num", fmtAcres(lot.acres)));
    tr.appendChild(el("td", "num", fmtMoney(lot.value)));
    if (!withOwner) tr.appendChild(el("td", null, lot.date || ""));
    if (withWhy) tr.appendChild(el("td", null, lot.why || ""));
    tr.addEventListener("mouseenter", () => setHover(lot.clicked ? null : i));
    tr.addEventListener("mouseleave", () => setHover(null));
    tr.addEventListener("click", () => showLot(lot));
    tr.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        showLot(lot);
      }
    });
    body.appendChild(tr);
  });
  table.appendChild(body);
  wrap.appendChild(table);
  return wrap;
}

const ID_LABELS = { lei: "LEI", cik: "CIK", ein: "EIN", uei: "UEI" };

function renderIds() {
  const line = document.getElementById("owner-ids");
  if (!line || !owner) return;
  line.replaceChildren();
  const keys = Object.keys(ID_LABELS).filter((k) => owner.ids[k]);
  if (!keys.length) return;
  line.appendChild(document.createTextNode("IDs: "));
  keys.forEach((k, n) => {
    if (n) line.appendChild(document.createTextNode(" · "));
    const id = owner.ids[k];
    const a = linkEl({ url: id.url, label: `${ID_LABELS[k]} ${id.value}` });
    line.appendChild(a || document.createTextNode(`${ID_LABELS[k]} ${id.value}`));
  });
}

// Where the tax bill goes: the city and state, a link to one of the owner's own lots, or, for an organisation,
// to the spot the address is at (its brief then shows that parcel).
function taxBillLine(tb) {
  const p = el("p", "tax-bill");
  p.appendChild(document.createTextNode("Where the tax bill goes: "));
  const place = [tb.city, tb.state].filter(Boolean).join(", ") || "not given";
  const target = tb.lot !== null && tb.lot !== undefined ? () => owner && owner.lots && owner.lots[tb.lot]
    : tb.point ? () => ({ point: tb.point }) : null;
  if (!target) {
    p.appendChild(document.createTextNode(place + "."));
    return p;
  }
  const btn = el("button", "owner-link owner-name-link", place);
  btn.type = "button";
  btn.title = tb.lot !== null && tb.lot !== undefined ? "Show the lot the tax bill goes to" : "Show where the tax bill goes";
  btn.addEventListener("click", () => {
    const lot = target();
    if (lot) showLot(lot);
  });
  p.appendChild(btn);
  p.appendChild(document.createTextNode(tb.lot !== null && tb.lot !== undefined ? " (one of its own lots)." : "."));
  return p;
}

function renderOwnerSection(block, s) {
  block.className = "block " + s.status;
  block.replaceChildren(el("h2", null, s.title));
  for (const line of s.lines || []) block.appendChild(withNameLinks(el("p", null, line), /^The trust: /.test(line) ? [] : s.people,
    s.tax_bill && s.tax_bill.city ? [s.tax_bill.city, s.tax_bill.state].filter(Boolean).join(" ") : null));
  if (s.tax_bill) block.appendChild(taxBillLine(s.tax_bill));
  if (s.holdings && s.holdings.lots && s.holdings.lots.length) {
    const guess = ((s.holdings.shared_land || {}).lots || []).map((lot) => ({ ...lot, guess: true }));
    owner.lots = s.holdings.lots.concat(guess);
    block.appendChild(holdingsTable(s.holdings.lots, 0, false));
    if (guess.length) {
      const whys = new Set(guess.map((lot) => lot.why || "same address"));
      const both = whys.size > 1;
      const what = both
        ? "land at the same mailing address or under a similar name"
        : whys.has("similar name") ? "land under a similar name" : "land at the same mailing address";
      block.appendChild(el("h3", null, `Maybe connected (a guess): ${what}`));
      block.appendChild(holdingsTable(guess, s.holdings.lots.length, true, both));
    }
    showHoldings(owner.lots);
  }
  for (const link of s.links || []) {
    const a = linkEl(link);
    if (!a) continue;
    const p = el("p");
    p.appendChild(a);
    block.appendChild(p);
  }
  if (s.possible && s.possible.length) {
    const d = el("details", "possible");
    d.appendChild(el("summary", null, "Possible matches, by name only"));
    for (const item of s.possible) {
      if (typeof item === "string") {
        d.appendChild(el("p", null, item));
        continue;
      }
      const p = el("p");
      const a = item.url ? linkEl({ url: item.url, label: item.text }) : null;
      p.appendChild(a || document.createTextNode(item.text || ""));
      d.appendChild(p);
    }
    block.appendChild(d);
  }
  if (s.source) block.appendChild(el("p", "source", "Source: " + s.source));
  if (s.ids) {
    Object.assign(owner.ids, s.ids);
    renderIds();
  }
  if (s.registered) {
    const reg = document.getElementById("owner-registered");
    if (reg) reg.textContent = " · " + s.registered;
  }
}

async function openOwner(lat, lon, push) {
  if (owner && owner.controller) owner.controller.abort();
  const controller = new AbortController();
  owner = { lat, lon, lots: [], ids: {}, controller, name: null };
  if (push) setUrl(lat, lon, true);
  briefView.hidden = true;
  lotBar.hidden = true;
  ownerView.hidden = false;
  ownerView.replaceChildren();
  clearHoldings();
  const back = el("button", "back", "← Back to the brief");
  back.type = "button";
  back.addEventListener("click", () => backToBrief());
  const bar = el("p", "back-bar");
  bar.appendChild(back);
  ownerView.appendChild(bar);
  const status = el("p", "status", "Finding the owner of record at this point.");
  ownerView.appendChild(status);
  let head, res;
  try {
    res = await fetch(`/api/owner?lat=${lat}&lon=${lon}`, { signal: controller.signal });
    head = await res.json();
    if (!res.ok) throw new Error(head.error || "status " + res.status);
  } catch (err) {
    if (err.name === "AbortError") return;
    status.className = "status failed";
    status.textContent = (err.message && !/^status/.test(err.message) ? err.message : "The owner page did not come back.") + " ";
    if (!res || res.status !== 404) status.appendChild(retryButton(() => openOwner(lat, lon, false)));
    return;
  }
  status.remove();
  owner.name = head.name;
  ownerView.appendChild(el("h2", "owner-name", head.name));
  ownerView.appendChild(el("p", "owner-as", head.written
    ? `one of the owners in "${head.written}", as the ${head.file} file writes it. The other owners are trusts.`
    : `as the ${head.file} file writes it`));
  const meta = el("p", "owner-meta");
  meta.appendChild(el("span", null, head.kind_text));
  meta.appendChild(el("span", null, "")).id = "owner-registered";
  ownerView.appendChild(meta);
  ownerView.appendChild(el("p", "owner-ids")).id = "owner-ids";
  const blocks = {};
  for (const s of head.sections) {
    const block = el("section", "block loading");
    block.appendChild(el("h2", null, s.title));
    block.appendChild(el("p", "status", "Asking the sources."));
    ownerView.appendChild(block);
    blocks[s.id] = block;
  }
  const load = async (s) => {
    try {
      const res = await fetch(`/api/owner/${s.id}?lat=${lat}&lon=${lon}`, { signal: controller.signal });
      if (!res.ok) throw new Error("status " + res.status);
      const data = await res.json();
      if (owner && owner.controller === controller) renderOwnerSection(blocks[s.id], data);
    } catch (err) {
      if (err.name === "AbortError" || !owner || owner.controller !== controller) return;
      renderOwnerSection(blocks[s.id], { title: s.title, status: "error", lines: ["This part of the page did not come back."] });
      blocks[s.id].appendChild(retryButton(() => {
        blocks[s.id].className = "block loading";
        blocks[s.id].replaceChildren(el("h2", null, s.title), el("p", "status", "Asking the sources."));
        load(s);
      }));
    }
  };
  await Promise.all(head.sections.map(load));
}

function backToBrief() {
  const lat = owner ? owner.lat : null;
  const lon = owner ? owner.lon : null;
  leaveOwner();
  if (lat === null) return;
  setUrl(lat, lon, false);
  const here = coordsEl.textContent === `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
  if (!here) {
    placeMarker(new maplibregl.LngLat(lon, lat));
    readGround(lat, lon);
  }
}

// A lot from the owner's list: zoom to it and show its own brief, with a way back to the owner.
function showLot(lot) {
  if (!owner || !lot.point) return;
  const [lon, lat] = lot.point;
  ownerView.hidden = true;
  briefView.hidden = false;
  lotBar.hidden = false;
  setHover(null);
  placeMarker(new maplibregl.LngLat(lon, lat));
  if (lot.shape) {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    map.fitBounds(shapeBounds(lot.shape), { padding: 80, maxZoom: 17, duration: reduce ? 0 : 600 });
  }
  readGround(lat, lon);
}

document.getElementById("back-to-owner").addEventListener("click", () => {
  if (!owner) return;
  lotBar.hidden = true;
  briefView.hidden = true;
  ownerView.hidden = false;
  if (controller) controller.abort();
  placeMarker(new maplibregl.LngLat(owner.lon, owner.lat));
  const clicked = owner.lots.find((l) => l.clicked);
  const src = map.getSource("parcel");
  if (src && clicked && clicked.shape) {
    map.setPaintProperty("parcel-halo", "line-dasharray", undefined);
    map.setPaintProperty("parcel-line", "line-dasharray", undefined);
    src.setData({ type: "Feature", properties: {}, geometry: clicked.shape });
  } else {
    clearParcel();
  }
  showHoldings(owner.lots);
});

function fromUrl() {
  const q = new URLSearchParams(location.search);
  const lat = parseFloat(q.get("lat"));
  const lon = parseFloat(q.get("lon"));
  if (!isFinite(lat) || !isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) {
    leaveOwner();
    return false;
  }
  const lngLat = new maplibregl.LngLat(lon, lat);
  placeMarker(lngLat);
  map.jumpTo({ center: lngLat, zoom: Math.max(map.getZoom(), 14) });
  readGround(lat, lon);
  if (q.has("owner")) openOwner(lat, lon, false);
  else leaveOwner();
  return true;
}

window.addEventListener("popstate", () => fromUrl());
map.once("load", () => fromUrl());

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
