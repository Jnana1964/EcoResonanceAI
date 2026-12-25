const $ = id => document.getElementById(id);
const COLORS = {Calm: "#0aac23", Disturbed: "#fbb315", Stressed: "#f18a59", Anxious: "#dc3c3d"};
const RANGES = {Calm: "below 0.25", Disturbed: "0.25 to 0.50", Stressed: "0.50 to 0.75", Anxious: "0.75 and above"};
const CITIES = {Chennai: [13.08, 80.27], Mumbai: [19.08, 72.88], Delhi: [28.61, 77.21], Kolkata: [22.57, 88.36],
  Bengaluru: [12.97, 77.59], Hyderabad: [17.39, 78.49], Visakhapatnam: [17.69, 83.22], Bhubaneswar: [20.3, 85.82],
  Kochi: [9.93, 76.27], Ahmedabad: [23.02, 72.57], Jaipur: [26.91, 75.79], Srinagar: [34.08, 74.8],
  Dehradun: [30.32, 78.03], Guwahati: [26.14, 91.74], "Port Blair": [11.62, 92.73]};
const VARS = {temp: ["Temperature", "°C"], humidity: ["Humidity", "%"], rain: ["Precipitation", "mm a day"],
  wind: ["Wind", "m/s, daily maximum"], pressure: ["Pressure", "hPa from its own 30 day mean"]};
const INK = "#eef3fa", SOFT = "#a9b7cb", GRID = "#24344e", BLUE = "#338ced", ORANGE = "#e76624";
let here = CITIES.Chennai, hereName = "Chennai", place, variable = "temp", model, curve = "roc", map, box, shown = 0;
const charts = {};

Chart.defaults.color = SOFT;
Chart.defaults.borderColor = GRID;
Chart.defaults.font.family = "system-ui, 'Segoe UI', sans-serif";
Chart.defaults.maintainAspectRatio = false;
Chart.defaults.interaction = {mode: "index", intersect: false};
Chart.defaults.elements.line.borderWidth = 2;
Chart.defaults.animation = false;

async function api(path) {
  const r = await fetch(path, {cache: "no-cache"}), j = await r.json();
  if (!r.ok) throw new Error(j.error || "The server did not answer");
  return j;
}
function draw(id, config) { charts[id]?.destroy(); charts[id] = new Chart($(id), config); }
function table(el, head, rows) {
  el.replaceChildren();
  const add = (cells, tag, cls) => {
    const tr = el.insertRow(); if (cls) tr.className = cls;
    cells.forEach(c => { const e = document.createElement(tag); e.textContent = c; tr.append(e); });
    return tr;
  };
  add(head, "th");
  return rows.map(r => add(r.cells, "td", r.cls));
}
function chips(el, items, current, pick) {
  el.replaceChildren(...Object.entries(items).map(([k, name]) => {
    const b = document.createElement("button");
    b.textContent = name; b.setAttribute("aria-pressed", k === current);
    b.onclick = () => { chips(el, items, k, pick); pick(k); };
    return b;
  }));
}
function dot(name) { const i = document.createElement("i"); i.className = "dot"; i.style.background = COLORS[name]; return i; }
const spot = (a, b) => `${a.toFixed(1)}°N ${b.toFixed(1)}°E`;
const stateOf = e => e < .25 ? "Calm" : e < .5 ? "Disturbed" : e < .75 ? "Stressed" : "Anxious";
const MAIN = ["Chennai", "Mumbai", "Delhi", "Kolkata", "Bengaluru", "Hyderabad", "Ahmedabad", "Guwahati", "Srinagar", "Port Blair"];
const SMALL = ["Chandigarh", "Delhi", "Puducherry", "Lakshadweep", "Dadra and Nagar Haveli and Daman and Diu", "Goa", "Sikkim",
  "Tripura", "Mizoram", "Manipur", "Nagaland", "Meghalaya", "Assam", "Arunachal Pradesh", "Haryana", "Punjab", "Himachal Pradesh",
  "Uttarakhand", "Kerala", "Andaman and Nicobar"];
const TINY = ["Dadra and Nagar Haveli and Daman and Diu", "Puducherry", "Goa"];
// Where a state name may move, in pixels, when a city already sits on its usual spot
const NUDGE = [0, 14, -14, 28, -28, 42, -42].flatMap(y => [0, 25, -25, 50, -50].map(x => [x, y])).sort((a, b) => Math.hypot(...a) - Math.hypot(...b));
let states, grid, shade;

// Rings of a state as [lon, lat] lists
const rings = g => g.type === "Polygon" ? g.coordinates : g.coordinates.flat();
function inside(g, lat, lon) {
  let hit = false;
  for (const r of rings(g)) for (let i = 0, j = r.length - 1; i < r.length; j = i++) {
    const [x1, y1] = r[i], [x2, y2] = r[j];
    if ((y1 > lat) !== (y2 > lat) && lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1) hit = !hit;
  }
  return hit;
}
const stateAt = (lat, lon) => states.features.find(f => inside(f.geometry, lat, lon))?.properties.name;
// The four grid points around a place, with how much each one counts
function corners(lat, lon) {
  const at = (axis, x) => { const f = Math.min(Math.max((x - axis[0]) / (axis[1] - axis[0]), 0), axis.length - 1), i = Math.min(Math.floor(f), axis.length - 2); return [i, f - i]; };
  const [i, a] = at(grid.lats, lat), [j, b] = at(grid.lons, lon);
  return [[i, j, (1 - a) * (1 - b)], [i, j + 1, (1 - a) * b], [i + 1, j, a * (1 - b)], [i + 1, j + 1, a * b]];
}
const mix = (g, at) => at.reduce((s, [i, j, k]) => s + k * g[i][j], 0);
const mixList = (g, at) => g[0][0].map((_, n) => at.reduce((s, [i, j, k]) => s + k * g[i][j][n], 0));
const eriAt = (lat, lon) => mix(grid.eri, corners(lat, lon));

// Everything the side panel and charts show for one place
function describe(lat, lon) {
  const d = grid, at = corners(lat, lon), next = mixList(d.next, at), today = mixList(d.today, at);
  const hazard = mixList(d.hazard, at), week = mixList(d.week, at), eri = next.reduce((s, v, k) => s + v * d.weights[k], 0);
  const components = d.components.map((name, k) => ({name, value: next[k], today: today[k], weight: d.weights[k], part: next[k] * d.weights[k]}));
  const [one, two] = [...components].sort((a, b) => b.part - a.part), change = eri - week[6], share = c => `${Math.round(100 * c.part / Math.max(eri, 1e-6))}%`;
  const over = hazard.map((p, k) => k ? p / d.alert_limits[k] : 0), top = over.indexOf(Math.max(...over));
  return {lat, lon, eri, state: stateOf(eri), components, alert: over[top] >= 1 ? d.hazards[top] : "Normal",
    missing: at.some(([i, j, k]) => k > 0 && d.missing[i][j]), hazards: d.hazards.map((name, k) => ({name, p: hazard[k]})),
    text: `The index for ${d.forecast_day} is ${eri.toFixed(2)} (${stateOf(eri)}), ${Math.abs(change) < .02 ? "about the same as" : change > 0 ? "higher than" : "lower than"} the day before. ` +
      `The largest contributor is ${one.name.toLowerCase()} (${share(one)} of the index), followed by ${two.name.toLowerCase()} (${share(two)}).`,
    week: [...week.map((v, k) => ({day: d.days[d.days.length - 7 + k], eri: v})), {day: d.forecast_day, eri, forecast: true}],
    days: d.days, trends: Object.fromEntries(Object.keys(VARS).map(k => [k, {now: mixList(d.now[k], at).map(v => +v.toFixed(2)), normal: mixList(d.normal[k], at).map(v => +v.toFixed(2))}]))};
}
function placeName(lat, lon) {
  let best, gap = 1;
  for (const [c, p] of Object.entries(CITIES)) { const d = Math.hypot(p[0] - lat, p[1] - lon); if (d < gap) { gap = d; best = c; } }
  const s = stateAt(lat, lon) || "India";
  return best ? `${s}, near ${best}` : s;
}
const text = (cls, name) => { const e = document.createElement("span"); e.textContent = name; return L.divIcon({className: cls, html: e, iconSize: [0, 0]}); };

async function startMap() {
  const [land, st] = await Promise.all(["land", "states"].map(n => fetch(`static/geo/${n}.json`).then(r => r.json())));
  states = st;
  map = L.map("map", {scrollWheelZoom: false, zoomSnap: .1, zoomDelta: .5, minZoom: 3.5, maxZoom: 8, maxBounds: [[0, 58], [43, 108]]}).fitBounds([[7.2, 68], [37, 97.5]], {padding: [4, 4]});
  map.attributionControl.setPrefix("Leaflet").addAttribution('State borders: <a href="https://github.com/datameet/maps">DataMeet</a>, CC BY 4.0');
  map.createPane("land").style.zIndex = 200;
  map.createPane("shade").style.zIndex = 300;
  L.geoJSON(land, {pane: "land", interactive: false, style: {stroke: false, fillColor: "#1c2940", fillOpacity: 1}}).addTo(map);
  const base = {color: "#081120", weight: 1.2, opacity: .85, fillColor: "#fff", fillOpacity: 0};
  L.geoJSON(states, {style: base, onEachFeature: (f, l) => {
    l.bindTooltip("", {sticky: true});
    l.on("mousemove", e => { if (!grid) return; const v = eriAt(e.latlng.lat, e.latlng.lng);
      l.setTooltipContent(`<b>${f.properties.name}</b><br>ERI ${v.toFixed(2)}, ${stateOf(v)}`); });
    l.on("mouseover", () => l.setStyle({weight: 2.5, color: "#fff", opacity: 1}).bringToFront());
    l.on("mouseout", () => l.setStyle(base));
    l.on("click", e => go([e.latlng.lat, e.latlng.lng]));
  }}).addTo(map);
  // Most important names first: they win the space when two would overlap.
  const names = [...MAIN, ...Object.keys(CITIES).filter(c => !MAIN.includes(c))].map(c => ({name: c, city: true, main: MAIN.includes(c),
    mark: L.marker(CITIES[c], {icon: text("cityname", c), title: c, alt: c}).on("click", () => go(CITIES[c], c)).addTo(map)}));
  const regions = states.features.filter(f => !["Delhi", "Chandigarh"].includes(f.properties.name))
    .sort((a, b) => SMALL.includes(a.properties.name) - SMALL.includes(b.properties.name)).map(f => ({name: f.properties.name, shape: f.geometry,
      mark: L.marker(f.properties.label, {icon: text("statename", f.properties.name), interactive: false, keyboard: false}).addTo(map)}));
  const order = [...names.filter(n => n.main), ...regions, ...names.filter(n => !n.main)];
  const arrange = () => {
    const taken = names.filter(n => n.main).map(n => { const p = map.latLngToContainerPoint(n.mark.getLatLng()); return [p.x - 6, p.y - 6, p.x + 6, p.y + 6]; });
    const free = (b, own) => taken.every(t => t === own || b[2] < t[0] || b[0] > t[2] || b[3] < t[1] || b[1] > t[3]);
    order.forEach((n, i) => {
      const el = n.mark.getElement(), span = el.firstChild, p = map.latLngToContainerPoint(n.mark.getLatLng());
      el.style.display = ""; span.style.display = "";
      const w = span.offsetWidth, h = span.offsetHeight;
      const spots = n.city ? [["", [p.x + 7, p.y - h / 2, p.x + 9 + w, p.y + h / 2]], ["left", [p.x - 9 - w, p.y - h / 2, p.x - 7, p.y + h / 2]]]
        : map.getZoom() < 6 && TINY.includes(n.name) ? []
        : NUDGE.map(([x, y]) => [[x, y], [p.x + x - w / 2, p.y + y - h / 2, p.x + x + w / 2, p.y + y + h / 2]])
          .filter(([[x, y]]) => { const q = map.containerPointToLatLng([p.x + x, p.y + y]); return !x && !y || inside(n.shape, q.lat, q.lng); });
      if (!n.city) span.style.margin = "0";
      const ok = spots.find(([, b]) => free(b, n.main ? taken[i] : null));
      if (ok) { taken.push(ok[1]); if (n.city) el.classList.toggle("left", ok[0] === "left"); else span.style.margin = `${ok[0][1]}px 0 0 ${ok[0][0]}px`; if (n.city && !n.main) taken.push([p.x - 6, p.y - 6, p.x + 6, p.y + 6]); }
      else if (n.main) span.style.display = "none"; else el.style.display = "none";
    });
  };
  map.on("zoomend resize", arrange); arrange();
}
function paint() {              // risk colours, cut to the shape of India
  const box = [6.5, 68, 37.3, 97.6], y = lat => Math.log(Math.tan(Math.PI / 4 + lat * Math.PI / 360)), W = 900;
  const top = y(box[2]), k = W / ((box[3] - box[1]) * Math.PI / 180), H = Math.round((top - y(box[0])) * k);
  const c = document.createElement("canvas"); c.width = W; c.height = H;
  const g = c.getContext("2d"), px = g.createImageData(W, H);
  const rgb = Object.fromEntries(Object.entries(COLORS).map(([n, h]) => [n, [1, 3, 5].map(i => parseInt(h.slice(i, i + 2), 16))]));
  for (let r = 0; r < H; r++) {
    const lat = (Math.atan(Math.exp(top - (r + .5) / k)) - Math.PI / 4) * 360 / Math.PI;
    for (let q = 0; q < W; q++) px.data.set([...rgb[stateOf(eriAt(lat, box[1] + (q + .5) / W * (box[3] - box[1])))], 255], 4 * (r * W + q));
  }
  g.putImageData(px, 0, 0);
  g.globalCompositeOperation = "destination-in";
  g.beginPath();
  for (const f of states.features) for (const ring of rings(f.geometry)) {
    ring.forEach(([lon, lat], i) => g[i ? "lineTo" : "moveTo"]((lon - box[1]) / (box[3] - box[1]) * W, (top - y(lat)) * k));
    g.closePath();
  }
  g.fill();
  shade?.remove();
  shade = L.imageOverlay(c.toDataURL(), [[box[0], box[1]], [box[2], box[3]]], {pane: "shade", opacity: .72}).addTo(map);
}
async function showMap() {
  const d = grid = await api("api/data.json");
  paint();
  let sum = 0, n = 0, top = {v: -1};
  for (let lat = 7; lat < 37; lat += .5) for (let lon = 68; lon < 97.5; lon += .5) if (stateAt(lat, lon)) {
    const v = eriAt(lat, lon); sum += v; n++; if (v > top.v) top = {v, lat, lon};
  }
  $("forecast").textContent = d.forecast_day;
  $("average").textContent = (sum / n).toFixed(2);
  $("hotspot").textContent = `Highest: ${top.v.toFixed(2)} in ${placeName(top.lat, top.lon)}`;
  $("hotspot").onclick = () => go([top.lat, top.lon]);
  $("stamp").textContent = `Data to ${d.last_day}. Updated ${new Date(d.updated * 1000).toLocaleString("en-IN", {day: "numeric", month: "short", hour: "numeric", minute: "2-digit"})}`;
  shown = d.updated;
}
function go(at, name = placeName(...at)) {
  here = at; hereName = name;
  $("city").value = CITIES[name] ? name : "";
  place = describe(...at); showPlace();
}
function showPlace() {
  const p = place;
  box?.remove();
  box = L.circleMarker([p.lat, p.lon], {radius: 9, color: "#fff", weight: 3, fill: false, interactive: false}).addTo(map);
  $("where").textContent = `${hereName} (${spot(p.lat, p.lon)})`;
  $("eri").textContent = p.eri.toFixed(2);
  $("state").replaceChildren(dot(p.state), p.state);
  $("reason").textContent = p.text + (p.missing ? " Live data is missing near here, so the map average was used." : "");
  $("hazards").replaceChildren(...p.hazards.slice(1).map(h => {
    const d = document.createElement("div"); d.className = "hz";
    const n = document.createElement("span"), b = document.createElement("div"), f = document.createElement("i"), v = document.createElement("span");
    n.textContent = h.name; f.style.width = `${h.p * 100}%`; b.append(f);
    v.textContent = h.p > 0 && h.p < .001 ? "<0.1%" : `${(h.p * 100).toFixed(1)}%`;
    d.append(n, b, v); return d;
  }));
  $("alert").textContent = p.alert === "Normal" ? "No hazard is above its alert limit." : `${p.alert} is above its alert limit.`;
  draw("radar", {type: "radar", data: {labels: p.components.map(c => c.name.split(" ")), datasets: [
    {label: "Forecast", data: p.components.map(c => c.value), borderColor: BLUE, backgroundColor: BLUE + "33", pointRadius: 4, pointBackgroundColor: BLUE},
    {label: "Latest day", data: p.components.map(c => c.today), borderColor: SOFT, borderDash: [5, 4], fill: false, pointRadius: 0}]},
    options: {scales: {r: {min: 0, max: 1, ticks: {stepSize: .25, callback: v => v.toFixed(2), backdropColor: "transparent"}, grid: {color: GRID}, angleLines: {color: GRID}, pointLabels: {color: SOFT, font: {size: 12}}}}, plugins: {legend: {position: "bottom"}}}});
  table($("parts"), ["Component", "Value", "Weight", "Adds"], p.components.map(c => ({cells: [c.name, c.value.toFixed(2), c.weight.toFixed(2), c.part.toFixed(3)]})));
  const w = p.week, n = w.length;
  draw("week", {type: "line", data: {labels: w.map(d => d.day.slice(0, 6)), datasets: [
    {label: "ERI", data: w.map(d => d.forecast ? null : d.eri), borderColor: BLUE, backgroundColor: BLUE + "22", fill: true, pointRadius: 4, pointBackgroundColor: BLUE},
    {label: "Forecast", data: w.map((d, i) => i >= n - 2 ? d.eri : null), borderColor: ORANGE, borderDash: [5, 4], pointRadius: w.map((d, i) => i === n - 1 ? 5 : 0), pointBackgroundColor: ORANGE}]},
    options: {scales: {y: {min: 0, max: 1, ticks: {stepSize: .25, callback: v => v.toFixed(2)}}, x: {grid: {display: false}}}, plugins: {legend: {position: "bottom"}, tooltip: {filter: i => !(i.datasetIndex === 1 && i.dataIndex === n - 2)}}}});
  showTrend();
}
function showTrend() {
  const t = place.trends[variable], n = t.now.length, bars = variable === "rain";
  const base = bars ? {type: "bar", borderRadius: 4, borderSkipped: "bottom"} : {type: "line", pointRadius: 0};
  const data = [{label: "Seasonal normal", type: "line", data: t.normal, borderColor: INK, borderDash: [5, 4], pointRadius: 0, order: 0},
    {...base, label: "Last 30 days", data: t.now.map((v, i) => i < n - 7 || (!bars && i === n - 7) ? v : null), borderColor: BLUE, backgroundColor: BLUE, order: 1},
    {...base, label: "Last 7 days", data: t.now.map((v, i) => i >= n - 7 ? v : null), borderColor: ORANGE, backgroundColor: ORANGE, order: 1}];
  if (bars) data.forEach((d, i) => { if (i) { d.grouped = false; d.maxBarThickness = 22; } });
  draw("trend", {data: {labels: place.days.map(d => d.slice(0, 6)), datasets: data},
    options: {scales: {x: {grid: {display: false}, ticks: {maxTicksLimit: 10, maxRotation: 0}}, y: {title: {display: true, text: VARS[variable][1]}}}, plugins: {legend: {position: "bottom"}}}});
}

async function showModel() {
  model ??= await api("api/model.json");
  const m = model, f = (v, d = 3) => v == null ? "n/a" : v.toFixed(d), s = m.split;
  $("split").textContent = `Trained on ${s.train.join(" to ")}, tuned on ${s.validation.join(" to ")}, tested on ${s.test_samples.toLocaleString("en-IN")} samples from ${s.test.join(" to ")}.`.replace(/(\d{4})-(\d\d)-(\d\d)/g, "$3/$2/$1");
  table($("scores"), ["Model", "ERI state accuracy", "ERI state macro F1", "ERI mean squared error", "Hazard accuracy", "Hazard macro F1"],
    m.models.map((r, i) => ({cls: i ? "" : "ours", cells: [r.model, f(r.state_accuracy), f(r.state_macro_f1), f(r.eri_mse, 5), f(r.hazard_accuracy), f(r.hazard_macro_f1)]})));
  draw("loss", {type: "line", data: {labels: m.history.map((_, i) => i + 1), datasets: [
    {label: "Training", data: m.history.map(h => h[0]), borderColor: BLUE, pointRadius: 0}, {label: "Validation", data: m.history.map(h => h[1]), borderColor: ORANGE, pointRadius: 0}]},
    options: {scales: {x: {title: {display: true, text: "Epoch"}, grid: {display: false}}, y: {title: {display: true, text: "Loss"}}}, plugins: {legend: {position: "bottom"}}}});
  confusion($("cm1"), m.states, m.state_confusion);
  confusion($("cm2"), m.hazard_names, m.hazard_confusion);
  table($("hz"), ["Hazard", "Precision", "Recall", "F1", "ROC AUC", "Average precision", "Test samples"],
    m.hazards.map(h => ({cells: [h.name, f(h.precision, 2), f(h.recall, 2), f(h.f1, 2), f(h.auc, 2), f(h.ap, 2), h.samples.toLocaleString("en-IN")]})));
  const usable = m.hazards.filter(h => h.roc.length);
  $("curvehz").replaceChildren(...usable.map(h => new Option(h.name)));
  $("curvehz").value = (usable.find(h => h.name !== "Normal") || usable[0])?.name;
  $("curvehz").onchange = showCurve;
  chips($("curvekind"), {roc: "ROC", pr: "Precision recall"}, curve, k => { curve = k; showCurve(); });
  showCurve();
}
function confusion(el, names, m) {
  const trs = table(el, ["Actual", ...names], m.map((r, i) => ({cells: [names[i], ...r.map(v => v.toLocaleString("en-IN"))]})));
  trs.forEach((tr, i) => { const sum = m[i].reduce((a, b) => a + b, 0) || 1;
    [...tr.cells].slice(1).forEach((c, k) => c.style.background = `rgba(51,140,237,${.6 * m[i][k] / sum})`); });
}
function showCurve() {
  const h = model.hazards.find(h => h.name === $("curvehz").value); if (!h) return;
  const xy = h[curve].map(([x, y]) => ({x, y})), [a, b] = curve === "roc" ? ["False positive rate", "True positive rate"] : ["Recall", "Precision"];
  const sets = [{label: h.name, data: xy, borderColor: BLUE, pointRadius: 0}];
  if (curve === "roc") sets.push({label: "Random guess", data: [{x: 0, y: 0}, {x: 1, y: 1}], borderColor: SOFT, borderDash: [5, 4], pointRadius: 0});
  draw("curve", {type: "line", data: {datasets: sets}, options: {interaction: {mode: "nearest", intersect: false},
    scales: {x: {type: "linear", min: 0, max: 1, title: {display: true, text: a}}, y: {min: 0, max: 1, title: {display: true, text: b}}}, plugins: {legend: {position: "bottom"}}}});
}

function say(text) { $("message").hidden = !text; $("message").textContent = text || ""; }
function tab(name) {
  for (const t of ["monitor", "model"]) { $(t).hidden = t !== name; $("tab-" + t).setAttribute("aria-selected", t === name); }
  if (name === "model") showModel().catch(e => say(e.message)); else map.invalidateSize();
}
async function poll() {
  let wait = 60000;
  try {
    const s = await api("api/status.json");
    $("demo").hidden = s.mode !== "demo";
    $("refresh").hidden = !s.server; $("refresh").disabled = s.busy;
    $("daily").hidden = s.server || s.mode === "demo";
    if (!s.server) wait = 1800000;
    if (s.busy) { wait = 1500; say(`Collecting live data: ${Math.round(s.progress * 100)}%. This can take up to 8 minutes.`); }
    else say(s.error ? `Live update failed: ${s.error}` : "");
    if (s.ready && !s.busy && s.updated !== shown) { await showMap(); go(here, hereName); }
  } catch (e) { say(`Could not load the data. ${e.message}`); wait = 5000; }
  clearTimeout(poll.timer); poll.timer = setTimeout(poll, wait);
}

$("legend").replaceChildren(...Object.keys(COLORS).map(s => { const li = document.createElement("li"); li.append(dot(s), `${s}, ${RANGES[s]}`); return li; }));
$("city").replaceChildren(new Option("Choose a city", ""), ...Object.keys(CITIES).sort().map(c => new Option(c)));
$("city").onchange = e => e.target.value && go(CITIES[e.target.value], e.target.value);
$("refresh").onclick = async () => { $("refresh").disabled = true; await fetch("api/refresh", {method: "POST"}); poll(); };
$("tab-monitor").onclick = () => tab("monitor");
$("tab-model").onclick = () => tab("model");
chips($("vars"), Object.fromEntries(Object.entries(VARS).map(([k, v]) => [k, v[0]])), variable, k => { variable = k; if (place) showTrend(); });
startMap().then(poll).catch(e => say(`The map could not load. ${e.message}`));
