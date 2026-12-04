/* Nyckel front-end. Works in three modes:
   server — live API (/api/listings), statuses saved to the database
   static — encrypted data.enc.json (GitHub Pages), decrypted in-browser with WebCrypto
   demo   — window.NYCKEL_DEMO payload (preview), statuses kept in this browser */
{
const S = {data: [], cfg: null, health: [], mode: "server", hunt: "all", q: "", sort: "score",
  chips: new Set(["hideRisky"]), view: "map", sel: null, layers: {heat: true, rings: true, zones: true}, lang: "sv"};
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const esc = v => String(v ?? "").replace(/[&<>"']/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const sek = v => v ? Math.round(v).toLocaleString("sv-SE") + " kr" : "—";
const gcls = g => "g-" + (g === "A+" ? "Ap" : (g || "D"));
const HUNT = {one_bed: "1-bed", two_bed: "2-bed", room: "Room"};
const STATUSES = [["new", "New"], ["shortlist", "Shortlist"], ["contacted", "Contacted"], ["viewing", "Viewing"], ["applied", "Applied"], ["rejected", "Passed"], ["hidden", "Hide"]];
const ago = iso => { if (!iso) return ""; const h = (Date.now() - new Date(iso)) / 36e5;
  return h < 1 ? Math.max(1, Math.round(h * 60)) + " min ago" : h < 48 ? Math.round(h) + " h ago" : Math.round(h / 24) + " d ago"; };
const fmtDate = s => s ? new Date(s).toLocaleDateString("en-GB", {day: "numeric", month: "short"}) : "";
const toast = m => { const t = $("#toast"); t.textContent = m; t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("on"), 2600); };
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem("nyckel-" + k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem("nyckel-" + k, JSON.stringify(v)); } catch {} },
};

/* ---------------- data loading ---------------- */
async function boot() {
  Object.assign(S, store.get("ui", {}), {chips: new Set(store.get("chips", ["hideRisky"]))});
  if (window.NYCKEL_DEMO) { S.mode = "demo"; return load(window.NYCKEL_DEMO); }
  try {
    const r = await fetch("api/listings", {credentials: "same-origin"});
    if (r.status === 401) { location.href = "login"; return; }
    if (r.ok) return load(await r.json());
  } catch {}
  try {
    const r = await fetch("data.enc.json", {cache: "no-store"});
    if (r.ok) { S.mode = "static"; S.enc = await r.json(); $("#dlg-unlock").showModal(); return; }
  } catch {}
  $("#list").innerHTML = `<div class="empty">Couldn’t reach the Nyckel server.</div>`;
}

const b64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
async function unlock(pw) {
  const e = S.enc;
  const base = await crypto.subtle.importKey("raw", new TextEncoder().encode(pw), "PBKDF2", false, ["deriveKey"]);
  const key = await crypto.subtle.deriveKey({name: "PBKDF2", salt: b64(e.salt), iterations: e.iter, hash: "SHA-256"},
    base, {name: "AES-GCM", length: 256}, false, ["decrypt"]);
  const plain = await crypto.subtle.decrypt({name: "AES-GCM", iv: b64(e.iv)}, key, b64(e.ct));
  return JSON.parse(new TextDecoder().decode(plain));
}

function load(p) {
  S.data = p.listings || []; S.cfg = p.config; S.health = p.health || []; S.generated = p.generated;
  if (S.mode !== "server") {
    const local = store.get("status", {});
    S.data.forEach(d => Object.assign(d, local[d.uid] || {}));
  }
  if (S.mode === "demo") { const n = $("#demo-note"); n.hidden = false; n.textContent = p.note || "Sample data — your own server fills this from live sources."; }
  $("#sub").textContent = `Stockholm home radar · updated ${ago(S.generated) || "now"}`;
  initMap(); bindUI(); render(); route(); prefillFromQuery();
}

/* ---------------- filtering ---------------- */
function visible() {
  const q = S.q.trim().toLowerCase(), c = S.chips, now = Date.now();
  let v = S.data.filter(d => d.hunt && (c.has("outside") || !(d.flags || []).includes("outside-areas"))
    && (S.hunt === "all" || d.hunt === S.hunt)
    && d.status !== "hidden"
    && !(c.has("hideRisky") && d.scam_risk >= 40)
    && !(c.has("furnished") && !d.furnished)
    && !(c.has("bath") && !(d.own_bathroom || !d.shared))     // whole homes have their own bathroom
    && !(c.has("fits2") && !(d.flags || []).includes("fits-2"))
    && !(c.has("new24") && now - new Date(d.first_seen) > 864e5)
    && (!q || [d.title, d.address, d.district, d.source, d.description].join(" ").toLowerCase().includes(q)));
  const by = {score: d => -(d.score || 0), new: d => -new Date(d.first_seen), rent: d => d.rent || 1e9,
    deal: d => -(d.deal_pct ?? -99), commute: d => (d.min_kth ?? 99) + (d.min_sse ?? 99)}[S.sort];
  return v.sort((a, b) => by(a) - by(b));
}

/* ---------------- rendering ---------------- */
function medal(d) {
  return `<div class="medal ${gcls(d.grade)}" style="--p:${d.score || 0}"><b>${esc(d.grade || "?")}</b><small>${d.score ?? ""}</small></div>`;
}
function dealPill(d) {
  if (d.deal_pct == null) return "";
  if (d.deal_pct >= 4) return `<span class="deal">−${Math.round(d.deal_pct)}% vs market</span>`;
  if (d.deal_pct <= -8) return `<span class="deal bad">+${Math.round(-d.deal_pct)}% vs market</span>`;
  return "";
}
function tagList(d) {
  const t = [], f = d.flags || [], g = d.tags || [];
  if (d.furnished) t.push(["Furnished", "good"]);
  if (d.own_bathroom && d.shared) t.push(["Own bathroom", "good"]);
  if (f.includes("true-2-bed")) t.push(["True 2-bed", "good"]); else if (f.includes("fits-2") && d.hunt === "two_bed") t.push(["Living room as 2nd bedroom", ""]);
  if (g.includes("student")) t.push(["Student", ""]);
  if (f.includes("stretch")) t.push(["Over budget", "warn"]);
  if (f.includes("sqm-estimated")) t.push(["Size estimated", ""]);
  if (f.includes("no-location")) t.push(["Location unknown — not on map", ""]);
  if (f.includes("outside-areas")) t.push(["Outside your areas", "warn"]);
  if (d.scam_risk >= 25) t.push(["Scam signals", "warn"]);
  return t.map(([l, c]) => `<span class="tag ${c}">${esc(l)}</span>`).join("");
}
function card(d) {
  const ppm = d.rent && d.sqm && !d.shared ? `${Math.round(d.rent / d.sqm)} kr/m²` : "";
  const meta = [d.sqm ? `${Math.round(d.sqm)} m²` : "", d.rooms ? `${d.rooms} rok` : "", d.shared ? "Room" : "", d.district || ""].filter(Boolean).join(" · ");
  const st = d.status && d.status !== "new" ? `<span class="status-dot">${esc(STATUSES.find(s => s[0] === d.status)?.[1] || "")}</span>` : "";
  return `<div class="card ${S.sel === d.uid ? "sel" : ""}" role="listitem" tabindex="0" data-uid="${esc(d.uid)}">
    ${medal(d)}
    <div>
      <div class="price"><strong class="num">${sek(d.rent)}</strong><span class="ppm num">${ppm}</span>${dealPill(d)}</div>
      <div class="t">${esc(d.title)}</div>
      <div class="meta">${esc(meta)}${d.start_date ? ` · from ${fmtDate(d.start_date)}` : ""}${d.end_date ? ` → ${fmtDate(d.end_date)}` : ""}</div>
      ${d.min_kth != null ? `<div class="commute"><span><i>T</i>KTH ${d.min_kth} min</span><span><i>T</i>SSE ${d.min_sse} min</span></div>` : ""}
      <div class="tags">${tagList(d)}</div>
      <div class="src"><span>${esc(d.source)} · ${ago(d.first_seen)}</span>${st}</div>
    </div></div>`;
}

function renderHunts() {
  const all = S.data.filter(d => d.hunt && d.status !== "hidden" && (S.chips.has("outside") || !(d.flags || []).includes("outside-areas")));
  const tiles = [["all", "All hunts", null], ...Object.entries(S.cfg.hunts).map(([k, h]) => [k, HUNT[k], h.max_rent])];
  $("#hunts").innerHTML = tiles.map(([k, label, max]) => {
    const xs = all.filter(d => k === "all" || d.hunt === k);
    const best = xs.reduce((m, d) => (d.score || 0) > (m?.score || 0) ? d : m, null);
    return `<button class="hunt" data-hunt="${k}" aria-pressed="${S.hunt === k}">
      <span class="n">${xs.length}</span><b>${esc(label)}</b><span>${max ? "≤ " + sek(max) : best ? "best " + esc(best.grade) : "—"}</span></button>`;
  }).join("");
}

function renderList(v) {
  $("#list").innerHTML = `<div class="count">${v.length} listing${v.length === 1 ? "" : "s"}</div>` +
    (v.length ? v.map(card).join("") : `<div class="empty">Nothing matches these filters yet.<br>New ads arrive with every scan.</div>`);
}

function renderStats(v) {
  const live = S.data.filter(d => d.hunt && d.status !== "hidden" && (S.chips.has("outside") || !(d.flags || []).includes("outside-areas")));
  const fresh = live.filter(d => Date.now() - new Date(d.first_seen) < 864e5).length;
  const pp = live.filter(d => d.rent && d.sqm && !d.shared).map(d => d.rent / d.sqm).sort((a, b) => a - b);
  const med = pp.length ? Math.round(pp[Math.floor(pp.length / 2)]) : null;
  const best = v[0];
  $("#stats").innerHTML = `<div class="stat"><b class="num">${live.length}</b><span>live</span></div>
    <div class="stat"><b class="num">${fresh}</b><span>new 24 h</span></div>
    <div class="stat"><b class="num">${med ?? "—"}</b><span>median kr/m²</span></div>
    ${best ? `<div class="stat"><b class="num">${best.deal_pct != null ? "−" + Math.max(0, Math.round(best.deal_pct)) + "%" : best.grade}</b><span>top pick, ${esc(best.district || "")}</span></div>` : ""}`;
}

function render() {
  const v = visible();
  renderHunts(); renderList(v); renderStats(v); drawPins(v);
  if (S.view === "board") renderBoard();
  store.set("ui", {hunt: S.hunt, sort: S.sort, view: S.view, layers: S.layers});
  store.set("chips", [...S.chips]);
}

/* ---------------- map ---------------- */
let map, pinLayer, heatLayer, ringLayer, zoneLayer, pins = {};
function initMap() {
  map = L.map("map", {zoomControl: false, preferCanvas: false}).setView([59.334, 18.06], 12);
  L.control.zoom({position: "bottomright"}).addTo(map);
  if (S.mode !== "demo") {
    // OpenStreetMap tiles: free, no key. Dark mode = CSS-tinted to match the app.
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'}).addTo(map);
  }
  zoneLayer = L.layerGroup();
  Object.entries(S.cfg.areas).forEach(([name, a]) => {
    L.circle(a.center, {radius: a.radius * 1000, color: "#22a984", weight: 1, dashArray: "4 5",
      fillColor: "#22a984", fillOpacity: S.mode === "demo" ? .09 : .04, interactive: false}).addTo(zoneLayer);
    L.tooltip({permanent: true, direction: "center", className: "zone-label"}).setLatLng(a.center).setContent(esc(name)).addTo(zoneLayer);
  });
  const camps = Object.entries(S.cfg.campuses);
  const mid = [camps.reduce((s, c) => s + c[1][0], 0) / camps.length, camps.reduce((s, c) => s + c[1][1], 0) / camps.length];
  ringLayer = L.layerGroup();
  [[10, .8], [15, 3.3], [20, 5.4], [30, 9.6]].forEach(([m, km]) => {
    L.circle(mid, {radius: km * 1000, color: "#1d6fd6", weight: 1.5, dashArray: "2 6", fill: false, interactive: false}).addTo(ringLayer);
    const lat = mid[0] + km / 111.2;
    L.tooltip({permanent: true, direction: "center", className: "ring-label"}).setLatLng([lat, mid[1]]).setContent(`${m} min`).addTo(ringLayer);
  });
  camps.forEach(([n, c]) => L.marker(c, {icon: L.divIcon({className: "campus", html: `<div>${esc(n)}</div>`}), zIndexOffset: 1000, keyboard: false}).addTo(map));
  pinLayer = L.layerGroup().addTo(map);
  applyLayers();
}
function applyLayers() {
  [["zones", zoneLayer], ["rings", ringLayer]].forEach(([k, l]) => S.layers[k] ? l.addTo(map) : l.remove());
  if (heatLayer) S.layers.heat ? heatLayer.addTo(map) : heatLayer.remove();
  $$("[data-layer]").forEach(b => b.setAttribute("aria-pressed", !!S.layers[b.dataset.layer]));
}
function jitter(d) { // spread approx pins so they don't stack on the district centre
  if (!(d.flags || []).includes("approx-location")) return [d.lat, d.lng];
  let h = 0; for (const ch of d.uid) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return [d.lat + ((h % 100) - 50) / 9000, d.lng + (((h >> 7) % 100) - 50) / 5000];
}
function drawPins(v) {
  pinLayer.clearLayers(); pins = {};
  v.filter(d => d.lat != null).forEach(d => {
    const s = Math.round(20 + Math.max(0, (d.score || 40) - 40) * .42);
    const cls = `pin ${gcls(d.grade)} ${(d.flags || []).includes("approx-location") ? "approx" : ""} ${S.sel === d.uid ? "sel" : ""}`;
    const m = L.marker(jitter(d), {icon: L.divIcon({className: "", html: `<div class="${cls}" style="--s:${s}px">${esc(d.grade || "")}</div>`, iconSize: [s, s], iconAnchor: [s / 2, s / 2]}),
      zIndexOffset: d.score || 0, title: `${sek(d.rent)} · ${d.district || ""}`});
    m.bindTooltip(`<b>${sek(d.rent)}</b> · ${esc(d.district || "")}<br>${esc((d.title || "").slice(0, 60))}`, {className: "pt", direction: "top", offset: [0, -s / 2]});
    m.on("click", () => select(d.uid));
    m.addTo(pinLayer); pins[d.uid] = m;
  });
  if (heatLayer) heatLayer.remove();
  const hot = v.filter(d => d.lat != null && (d.score || 0) >= 62).map(d => [...jitter(d), Math.pow(((d.score || 0) - 55) / 45, 1.6)]);
  heatLayer = L.heatLayer(hot, {radius: 34, blur: 26, maxZoom: 15, minOpacity: .25,
    gradient: {.3: "#7cc8a8", .6: "#22a984", .85: "#d6962a", 1: "#f2d27a"}});
  if (S.layers.heat) heatLayer.addTo(map);
}

/* ---------------- drawer ---------------- */
function meter(d) {
  if (!d.rent || !d.expected_rent) return "";
  const pos = x => Math.max(2, Math.min(98, (x / d.expected_rent - .6) / .8 * 100));
  return `<div><h4>Price vs. market</h4><div class="meter">
    <div class="mk exp" style="left:${pos(d.expected_rent)}%"><span>market ≈ ${sek(d.expected_rent)}</span></div>
    <div class="mk" style="left:${pos(d.rent)}%"><span>${sek(d.rent)}</span></div></div></div>`;
}
function select(uid, fly = true) {
  const d = S.data.find(x => x.uid === uid); if (!d) return;
  S.sel = uid;
  $$(".card.sel").forEach(c => c.classList.remove("sel"));
  $(`.card[data-uid="${CSS.escape(uid)}"]`)?.classList.add("sel");
  if (fly && S.view === "map") {
    if (d.lat != null) {
      const off = innerWidth > 1100 ? $("#drawer").offsetWidth / 2 : 0;   // keep pin clear of the drawer
      const pt = map.project(jitter(d), Math.max(map.getZoom(), 15)).add([off, 0]);
      map.flyTo(map.unproject(pt, Math.max(map.getZoom(), 15)), Math.max(map.getZoom(), 15), {duration: .7});
      map.once("moveend", () => pins[uid]?.openTooltip());
      $$(".pin.sel").forEach(p => p.classList.remove("sel"));
      pins[uid]?.getElement()?.querySelector(".pin")?.classList.add("sel");
      if (matchMedia("(max-width:820px)").matches) $("#stage").scrollIntoView({behavior: "smooth"});
    } else toast("No exact address for this one — check the ad");
  }
  const parts = d.parts || {};
  const labels = {price: "Price", commute: "Commute", dates: "Dates", furnished: "Furnished", budget: "Budget", extras: "Extras"};
  const why = (d.reasons || []).map(r => `<li class="${r.startsWith("⚠") ? "w" : ""}">${esc(r.replace(/^⚠\s*/, "Warning: "))}</li>`).join("");
  const facts = [["Size", d.sqm ? `${Math.round(d.sqm)} m²${(d.flags || []).includes("sqm-estimated") ? " (est.)" : ""}` : "—"],
    ["Rooms", d.shared ? "Room in shared home" : d.rooms ? (d.rooms < 2 ? `${d.rooms} rok · studio-style (room + kitchen)` : `${d.rooms} rok · ${Math.floor(d.rooms) - 1} bedroom${d.rooms >= 3 ? "s" : ""} + living room`) : "—"],
    ["Furnished", d.furnished == null ? "Unknown" : d.furnished ? "Yes" : "No"],
    ["Bathroom", d.own_bathroom ? "Own" : d.own_bathroom === false ? "Shared" : d.shared ? "Ask" : "Own (whole home)"],
    ["Dates", `${d.start_date ? fmtDate(d.start_date) : "?"} → ${d.end_date ? fmtDate(d.end_date) : "open-ended"}`],
    ["Where", (d.address && d.district && d.address.includes(d.district) ? d.address : [d.address, d.district].filter(Boolean).join(" · ")) || "—"],
    ["Commute", d.min_kth != null ? `KTH ${d.min_kth} min (${d.km_kth} km) · SSE ${d.min_sse} min (${d.km_sse} km)` : "—"],
    ["Contact", d.contact || "—"], ["Found", `${d.source} · ${ago(d.first_seen)}`]];
  const imgs = (d.images || []).filter(u => /^https?:/.test(u));
  $("#drawer").innerHTML = `
    <div class="dw-head">${medal(d)}
      <div><h2 class="num">${sek(d.rent)}</h2><div class="meta">${esc(HUNT[d.hunt] || "")} · ${esc(d.district || "")} ${dealPill(d)}</div></div>
      <button class="icon-btn x" id="dw-x" aria-label="Close">✕</button></div>
    <div class="dw-body">
      ${imgs.length ? `<div class="gallery">${imgs.map(u => `<img loading="lazy" alt="" src="${esc(u)}">`).join("")}</div>` : ""}
      <div class="t" style="-webkit-line-clamp:4;font-size:16px">${esc(d.title)}</div>
      <div class="row"><a class="btn primary" href="${esc(d.url)}" target="_blank" rel="noopener">Open ad on ${esc(d.source.split(" · ")[0])}</a></div>
      ${meter(d)}
      <div><h4>Why this score · ${d.score}/100</h4><div class="bars">${Object.entries(labels).map(([k, l]) =>
        `<div class="bar"><span>${l}</span><div><i style="width:${parts[k] ?? 0}%"></i></div><em class="num">${parts[k] ?? "–"}</em></div>`).join("")}</div>
        ${why ? `<ul class="why">${why}</ul>` : ""}</div>
      <dl class="facts">${facts.map(([k, v]) => `<dt>${k}</dt><dd>${esc(v)}</dd>`).join("")}</dl>
      <div><h4>Pipeline</h4><div class="steps">${STATUSES.map(([k, l]) => `<button data-st="${k}" aria-pressed="${(d.status || "new") === k}">${l}</button>`).join("")}</div></div>
      <div class="pitch"><h4>Message to landlord</h4>
        <div class="seg" style="display:inline-flex;box-shadow:none;margin-bottom:8px"><button data-lang="sv" aria-pressed="${S.lang === "sv"}">Svenska</button><button data-lang="en" aria-pressed="${S.lang === "en"}">English</button></div>
        <textarea id="pitch" aria-label="Pitch message">${esc(S.lang === "sv" ? d.pitch_sv : d.pitch_en)}</textarea>
        <div class="row" style="margin-top:8px"><button class="btn" id="copy-pitch">Copy message</button><span class="meta">Edit freely — first replies win in Stockholm.</span></div></div>
      <div><h4>Notes</h4><textarea id="notes" rows="3" placeholder="Viewing time, landlord name, questions…">${esc(d.notes || "")}</textarea></div>
      <p class="safety">${d.scam_risk >= 25 ? "<b>Scam signals detected.</b> " : ""}Never pay a deposit or rent before you’ve seen the home in person and signed a contract. Prefer payment through Qasa or Samtrygg.</p>
    </div>`;
  $("#drawer").classList.add("open");
  $("#dw-x").onclick = closeDrawer;
  $$("[data-st]", $("#drawer")).forEach(b => b.onclick = () => setStatus(d, b.dataset.st));
  $$("[data-lang]", $("#drawer")).forEach(b => b.onclick = () => { S.lang = b.dataset.lang; select(uid, false); });
  $("#copy-pitch").onclick = async () => { try { await navigator.clipboard.writeText($("#pitch").value); toast("Message copied"); } catch { $("#pitch").select(); toast("Select-all done — press ⌘C"); } };
  $("#notes").onchange = e => save(d, {notes: e.target.value});
  if (location.hash !== "#l-" + uid) history.replaceState(null, "", "#l-" + uid);
}
function closeDrawer() { $("#drawer").classList.remove("open"); S.sel = null; $$(".card.sel").forEach(c => c.classList.remove("sel")); history.replaceState(null, "", location.pathname + location.search); }

async function save(d, patch) {
  Object.assign(d, patch);
  if (S.mode === "server") {
    try { await fetch(`api/listings/${encodeURIComponent(d.uid)}`, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(patch)}); }
    catch { toast("Couldn’t save — offline?"); }
  } else {
    const local = store.get("status", {}); local[d.uid] = {...(local[d.uid] || {}), ...patch}; store.set("status", local);
  }
}
function setStatus(d, st) { save(d, {status: st}); toast(`Moved to ${STATUSES.find(s => s[0] === st)[1]}`); render(); if (st === "hidden") closeDrawer(); else select(d.uid, false); }

/* ---------------- pipeline board ---------------- */
function renderBoard() {
  const items = S.data.filter(d => d.hunt);
  $("#board").innerHTML = STATUSES.filter(s => s[0] !== "hidden").map(([k, l]) => {
    const xs = items.filter(d => (d.status || "new") === k).sort((a, b) => (b.score || 0) - (a.score || 0)).slice(0, k === "new" ? 25 : 100);
    return `<div class="col" data-col="${k}"><h3><span>${l}</span><span>${items.filter(d => (d.status || "new") === k).length}</span></h3>
      ${xs.map(d => `<div class="mini" draggable="true" data-uid="${esc(d.uid)}"><b class="num">${sek(d.rent)}</b> <span class="meta">${esc(d.grade || "")} · ${esc(HUNT[d.hunt])}</span>
        <div>${esc(d.district || "")} · ${esc((d.title || "").slice(0, 46))}</div></div>`).join("")}</div>`;
  }).join("");
  $$(".mini").forEach(m => { m.ondragstart = e => e.dataTransfer.setData("text/plain", m.dataset.uid); m.onclick = () => select(m.dataset.uid, false); });
  $$(".col").forEach(c => {
    c.ondragover = e => { e.preventDefault(); c.classList.add("over"); };
    c.ondragleave = () => c.classList.remove("over");
    c.ondrop = e => { e.preventDefault(); c.classList.remove("over"); const d = S.data.find(x => x.uid === e.dataTransfer.getData("text/plain")); if (d) setStatus(d, c.dataset.col); };
  });
}

/* ---------------- dialogs ---------------- */
function healthDialog() {
  const h = S.health.map(r => `<li><span>${esc(r.source)}</span><span class="${r.ok ? "ok" : "err"}">${r.ok ? `✓ ${r.n} found · ${ago(r.ts)}` : "✕ " + esc((r.err || "").slice(0, 70))}</span></li>`).join("");
  const app = location.origin + location.pathname.replace(/\/$/, "");
  const bm = `javascript:(()=>{const t=String(getSelection()).trim()||document.title;window.open('${app}/?add=1&u='+encodeURIComponent(location.href)+'&t='+encodeURIComponent(t.slice(0,3000)))})()`;
  $("#health-body").innerHTML = `<h3>Sources</h3>${h ? `<ul class="health">${h}</ul>` : `<p class="meta">No scan has run yet.</p>`}
    <h4>Save-to-Nyckel bookmarklet</h4><p class="meta" style="margin:0 0 6px">Drag this to your bookmarks bar. On any ad on any site, select the text and click it.</p>
    <p><a class="btn" href="${esc(bm)}">＋ Nyckel</a></p>`;
  $("#dlg-health").showModal();
}
function prefillFromQuery() {
  const p = new URLSearchParams(location.search);
  if (p.get("add") && S.mode === "server") { $("#add-url").value = p.get("u") || ""; $("#add-text").value = p.get("t") || ""; $("#dlg-add").showModal(); history.replaceState(null, "", location.pathname); }
}
function route() { const m = location.hash.match(/^#l-([\w-]+)/); if (m) select(m[1]); }

/* ---------------- events ---------------- */
let bound = false;
function bindUI() {
  if (bound) return; bound = true;
  $("#hunts").onclick = e => { const b = e.target.closest("[data-hunt]"); if (b) { S.hunt = b.dataset.hunt; render(); } };
  $("#q").oninput = e => { S.q = e.target.value; render(); };
  $("#sort").value = S.sort; $("#sort").onchange = e => { S.sort = e.target.value; render(); };
  $$("#chips .chip").forEach(c => { c.setAttribute("aria-pressed", S.chips.has(c.dataset.chip));
    c.onclick = () => { const k = c.dataset.chip; S.chips.has(k) ? S.chips.delete(k) : S.chips.add(k); c.setAttribute("aria-pressed", S.chips.has(k)); render(); }; });
  $("#list").onclick = e => { const c = e.target.closest(".card"); if (c) select(c.dataset.uid); };
  $("#list").onkeydown = e => { if (e.key === "Enter") { const c = e.target.closest(".card"); if (c) select(c.dataset.uid); } };
  $$("[data-view]").forEach(b => b.onclick = () => { S.view = b.dataset.view; $$("[data-view]").forEach(x => x.setAttribute("aria-pressed", x === b));
    $("#board").hidden = S.view !== "board"; $("#legend").hidden = S.view === "board"; $(".toggles").hidden = S.view === "board"; render(); if (S.view === "map") map.invalidateSize(); });
  if (S.view === "board") $$("[data-view]")[1].click();
  $$("[data-layer]").forEach(b => b.onclick = () => { S.layers[b.dataset.layer] = !S.layers[b.dataset.layer]; applyLayers(); store.set("ui", {...store.get("ui", {}), layers: S.layers}); });
  $("#btn-add").onclick = () => S.mode === "server" ? $("#dlg-add").showModal() : toast("Adding ads works on your own Nyckel server");
  $("#btn-health").onclick = healthDialog;
  $("#btn-scrape").onclick = async () => {
    if (S.mode !== "server") return toast("Scans run on your Nyckel server / GitHub Action");
    const r = await fetch("api/scrape-now", {method: "POST"}).then(r => r.json()).catch(() => ({msg: "failed"})); toast(r.msg);
  };
  $("#add-form").onsubmit = async e => {
    if (e.submitter?.value === "cancel") return;
    e.preventDefault();
    const body = {text: $("#add-text").value, url: $("#add-url").value};
    const r = await fetch("api/ingest", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    if (!r.ok) return toast("Couldn’t parse that");
    const d = await r.json(); d.status = "new"; S.data = S.data.filter(x => x.uid !== d.uid).concat(d);
    $("#dlg-add").close(); $("#add-text").value = ""; $("#add-url").value = ""; render(); select(d.uid);
    toast(d.hunt ? `Scored ${d.grade} (${d.score})` : "Saved — outside your budget/areas");
  };
  window.addEventListener("hashchange", route);
  document.addEventListener("keydown", e => { if (e.key === "Escape" && $("#drawer").classList.contains("open")) closeDrawer(); });
}
$("#unlock-form").onsubmit = async e => {
  e.preventDefault();
  try { const p = await unlock($("#unlock-pw").value); $("#dlg-unlock").close(); load(p); }
  catch { $("#unlock-err").hidden = false; }
};
boot();
}
