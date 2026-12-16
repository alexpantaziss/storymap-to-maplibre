/* storymap-to-maplibre viewer.
 * Renders a converted ArcGIS StoryMaps story (data/stories/<slug>.json) with MapLibre GL and Chart.js.
 * Map definitions come from data/maps/<webmap id>.json, written by the converter.
 * MIT License.
 */
(function () {
  "use strict";

  const PARAMS = new URLSearchParams(location.search);
  const SLUG = document.body.dataset.story || PARAMS.get("s");
  const PREVIEW = PARAMS.has("preview") && window.parent !== window ? window.parent.EDITOR_PREVIEW : null;
  const I18N = window.smI18n || { t: k => k };
  let LANG = document.documentElement.lang || "en";
  const t = k => I18N.t(k, LANG);
  const GLYPHS = "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf";

  let S, INDEX, SITE;
  const geojsonCache = {};
  const mapDefs = {};
  const nodeMaps = {};        // nodeId -> controller {apply(mapData)}
  const slideRegistry = {};   // immersive-slide nodeId -> {sidecar, index}

  // ------------------------------------------------------------------ helpers
  const el = (tag, cls, html) => { const e = document.createElement(tag); if (cls) e.className = cls; if (html != null) e.innerHTML = html; return e; };
  const node = id => S.nodes[id];
  const res = id => S.resources[id];
  const src = rid => { const r = res(rid); return r && r.data && r.data.src; };
  const mercToLL = (x, y) => [x / 20037508.34 * 180, Math.atan(Math.exp(y / 20037508.34 * Math.PI)) * 360 / Math.PI - 90];
  const esc = s => String(s == null ? "" : s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  function richText(html) {
    if (!html) return "";
    return html
      .replace(/<span class="sm-text-color-([0-9a-fA-F]{6})">/g, '<span style="color:#$1">')
      .replace(/<span data-action-type="map-action" id="(a-[\w-]+)">/g, '<span class="map-action" data-action="$1" role="button" tabindex="0">')
      // newer StoryMaps mark map actions as text-style actions: make them clickable when an action exists
      .replace(/<span data-action-type="text-style-action" id="(a-[\w-]+)">/g, (m, id) =>
        (S && (S.actions || []).some(a => a.data && a.data.actionId === id)) ? `<span class="map-action" data-action="${id}" role="button" tabindex="0">` : "<span>")
      .replace(/<a /g, '<a target="_blank" rel="noopener" ');
  }
  function sizeClass(n) {
    const sz = (n.config || {}).size;
    return sz === "full" ? "full" : sz === "wide" ? "wide" : sz === "small" ? "small" : "";
  }
  function strip(html) { const d = el("div"); d.innerHTML = html || ""; return d.textContent.trim(); }
  async function getJSON(url) { const r = await fetch(url); if (!r.ok) throw new Error(url + " " + r.status); return r.json(); }

  function lightbox(url) {
    const lb = el("div", "lightbox"); const im = el("img"); im.src = url; lb.appendChild(im);
    lb.addEventListener("click", () => lb.remove()); document.body.appendChild(lb);
  }

  // ------------------------------------------------------------------ media elements
  function imageEl(n) {
    const d = n.data || {};
    const url = src(d.expressImage) || src(d.image);
    const fig = el("figure");
    if (!url) return fig;
    const im = el("img"); im.loading = "lazy"; im.src = url; im.alt = strip(d.alt || d.caption || "");
    if (d.isExpandable !== false) { im.classList.add("expandable"); im.addEventListener("click", () => lightbox(url)); }
    fig.appendChild(im);
    if (d.caption || d.attribution) {
      fig.appendChild(el("figcaption", null, richText(d.caption || "") + (d.attribution ? `<span class="credit">${richText(d.attribution)}</span>` : "")));
    }
    return fig;
  }
  function videoEl(n, opts) {
    const d = n.data || {};
    const v = el("video");
    v.src = src(d.video); v.poster = src(d.thumbnail) || "";
    v.playsInline = true; v.preload = "metadata";
    if (opts && opts.background) { v.muted = true; v.loop = true; v.autoplay = true; v.setAttribute("muted", ""); }
    else { v.controls = true; }
    if (d.alt) v.setAttribute("aria-label", d.alt);
    return v;
  }
  function embedEl(n) {
    const d = n.data || {};
    const fig = el("figure");
    const m = (d.url || "").match(/(?:v=|youtu\.be\/|embed\/)([\w-]{11})/);
    if (m) {
      const w = el("div", "embed-wrap");
      w.innerHTML = `<iframe src="https://www.youtube-nocookie.com/embed/${m[1]}" title="${(d.title || "").replace(/"/g, "&quot;")}" allow="accelerometer; encrypted-media; picture-in-picture" allowfullscreen loading="lazy"></iframe>`;
      fig.appendChild(w);
    } else {
      fig.appendChild(el("p", null, `<a href="${d.url}" target="_blank" rel="noopener">${d.title || d.url}</a>`));
    }
    if (d.caption) fig.appendChild(el("figcaption", null, richText(d.caption)));
    return fig;
  }

  // ------------------------------------------------------------------ charts
  function chartEl(n) {
    const box = el("div", "chart-block"); const cv = el("canvas"); box.appendChild(cv);
    const cfg = n.data.chartConfig;
    if (!cfg || !window.Chart) { box.textContent = n.data.chartTitle || ""; return box; }
    const layer = cfg.iLayer.featureCollection.layers ? cfg.iLayer.featureCollection.layers[0] : cfg.iLayer.featureCollection;
    const rows = layer.featureSet.features.map(f => f.attributes);
    const x = cfg.series[0].x;
    const rgba = c => c ? `rgba(${c[0]},${c[1]},${c[2]},${(c[3] == null ? 255 : c[3]) / 255})` : "#087a96";
    const datasets = cfg.series.map(s => ({ label: s.name, data: rows.map(r => r[s.y]), backgroundColor: rgba(s.fillSymbol && s.fillSymbol.color) }));
    const title = (cfg.title && cfg.title.content && cfg.title.content.text) || n.data.chartTitle || "";
    requestAnimationFrame(() => new Chart(cv, {
      type: "bar",
      data: { labels: rows.map(r => r[x]), datasets },
      options: {
        responsive: true, maintainAspectRatio: false, indexAxis: cfg.rotated ? "y" : "x",
        plugins: { title: { display: !!title, text: title, font: { family: "Noto Sans", size: 16, weight: "bold" }, color: "#002625" },
          legend: { position: "bottom", labels: { font: { family: "Noto Sans" } } } },
        scales: { x: { ticks: { font: { family: "Noto Sans" } } }, y: { beginAtZero: true, ticks: { font: { family: "Noto Sans" } } } }
      }
    }));
    return box;
  }

  function tableEl(n) {
    const d = n.data; const t = el("table", "data");
    for (let r = 0; r < d.numRows; r++) {
      const tr = el("tr");
      for (let c = 0; c < d.numColumns; c++) {
        const cell = ((d.cells || {})[r] || {})[c] || {};
        const td = el("td", null, richText(cell.value || ""));
        if (cell.textAlignment) td.style.textAlign = cell.textAlignment;
        tr.appendChild(td);
      }
      t.appendChild(tr);
    }
    return t;
  }

  // ------------------------------------------------------------------ maps
  function webglOK() {
    try { const c = document.createElement("canvas"); return !!(c.getContext("webgl2") || c.getContext("webgl")); } catch (e) { return false; }
  }
  const mapDef = id => mapDefs[id] || (mapDefs[id] = getJSON(`data/maps/${id}.json`).catch(() => null));
  const loadGeoJSON = url => geojsonCache[url] || (geojsonCache[url] = getJSON(url));

  // leaves of the web map that are visible for a story map state, bottom to top
  function visibleLeaves(def, mapLayers) {
    const byId = {}, byTitle = {};
    (mapLayers || []).forEach(l => { if (l.id != null) byId[l.id] = l.visible; if (l.title != null && !(l.title in byTitle)) byTitle[l.title] = l.visible; });
    const vis = id => {
      const e = def.layers[id]; if (!e) return false;
      const v = id in byId ? byId[id] : (e.title in byTitle ? byTitle[e.title] : e.visible);
      return !!v && (!e.parent || vis(e.parent));
    };
    return [...new Set(def.order)].filter(id => !def.layers[id].children && !def.layers[id].missing && vis(id));
  }

  function baseStyle(bm) {
    bm = bm || {};
    const tiles = bm.tiles || [], labels = bm.labels || [];
    return {
      version: 8, glyphs: GLYPHS,
      sources: {
        basemap: { type: "raster", tileSize: 256, maxzoom: bm.maxzoom || 19, tiles: tiles.length ? tiles : ["data:,"], attribution: bm.attribution || "" },
        labels: { type: "raster", tileSize: 256, maxzoom: bm.maxzoom || 19, tiles: labels.length ? labels : ["data:,"] }
      },
      layers: [{ id: "background", type: "background", paint: { "background-color": "#eef1f0" } },
        { id: "basemap", type: "raster", source: "basemap", layout: { visibility: tiles.length ? "visible" : "none" } },
        { id: "labels", type: "raster", source: "labels", layout: { visibility: labels.length ? "visible" : "none" } }]
    };
  }
  function setBasemap(map, bm) {
    const key = JSON.stringify(bm || {});
    if (map.__bm === key) return; map.__bm = key;
    bm = bm || {};
    for (const [id, tiles] of [["basemap", bm.tiles || []], ["labels", bm.labels || []]]) {
      const s = map.getSource(id);
      if (tiles.length && s && s.setTiles) s.setTiles(tiles);
      map.setLayoutProperty(id, "visibility", tiles.length ? "visible" : "none");
    }
  }

  async function addImages(map, images) {
    for (const [name, url] of Object.entries(images || {})) {
      const key = "i" + hash(url);
      if (map.hasImage(key)) continue;
      const img = await new Promise((ok, ko) => { const i = new Image(); i.onload = () => ok(i); i.onerror = ko; i.src = url; }).catch(() => null);
      if (!img || map.hasImage(key)) continue;
      const c = el("canvas"); const k = 64 / Math.max(img.width, img.height); c.width = Math.max(1, Math.round(img.width * k)); c.height = Math.max(1, Math.round(img.height * k));
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      map.addImage(key, c.getContext("2d").getImageData(0, 0, c.width, c.height), { pixelRatio: 1 });
      images[name] = key;
    }
  }
  function hash(s) { let h = 0; for (let i = 0; i < s.length; i++) h = (h * 31 + s.charCodeAt(i)) | 0; return (h >>> 0).toString(36); }
  function renameImages(v, names) {
    if (typeof v === "string") return names[v] || v;
    if (Array.isArray(v)) return v.map(x => renameImages(x, names));
    return v;
  }

  // Add the MapLibre sources and layers of one web map layer. Returns the MapLibre layer ids, bottom to top.
  async function ensureLayer(map, def, lid) {
    const key = def.id + "|" + lid;
    map.__lyr = map.__lyr || {};
    if (map.__lyr[key]) return map.__lyr[key];
    const entry = def.layers[lid]; const ids = [];
    map.__lyr[key] = ids; // claim before awaiting, so concurrent calls do not add twice
    for (let i = 0; i < entry.parts.length; i++) {
      const p = entry.parts[i]; const sid = `${key}|${i}`;
      const zoom = {}; if (p.minzoom != null) zoom.minzoom = p.minzoom; if (p.maxzoom != null) zoom.maxzoom = p.maxzoom;
      if (p.image) {
        if (!map.getSource(sid)) map.addSource(sid, { type: "image", url: p.image.url, coordinates: p.image.coordinates });
        map.addLayer(Object.assign({ id: sid + "#0", type: "raster", source: sid, paint: { "raster-opacity": p.opacity == null ? 1 : p.opacity, "raster-fade-duration": 0 } }, zoom));
        ids.push(sid + "#0");
        continue;
      }
      if (p.raster) {
        if (!map.getSource(sid)) map.addSource(sid, { type: "raster", tiles: p.raster.tiles, tileSize: p.raster.tileSize || 256 });
        map.addLayer(Object.assign({ id: sid + "#0", type: "raster", source: sid, paint: { "raster-opacity": p.opacity == null ? 1 : p.opacity } }, zoom));
        ids.push(sid + "#0");
        continue;
      }
      const gj = await loadGeoJSON(p.source);
      if (!map.getSource(sid)) map.addSource(sid, { type: "geojson", data: gj });
      const names = {}; const imgs = Object.assign({}, p.style.images || {});
      await addImages(map, imgs); Object.keys(p.style.images || {}).forEach(k => { names[k] = imgs[k]; });
      p.style.layers.forEach((L, j) => {
        const spec = JSON.parse(JSON.stringify(L)); const isLabel = !!spec.label; delete spec.label;
        if (spec.layout && spec.layout["icon-image"] != null) spec.layout["icon-image"] = renameImages(spec.layout["icon-image"], names);
        const id = `${sid}#${j}`;
        map.addLayer(Object.assign({}, zoom, spec, { id, source: sid }));
        if (isLabel) map.__labels = (map.__labels || new Set()).add(id);
        else if (p.popup) { map.__popups = map.__popups || {}; map.__popups[id] = p.popup; }
        ids.push(id);
      });
    }
    return ids;
  }

  function fmtValue(v, f) {
    if (v == null || v === "") return "";
    if (f && f.date && typeof v === "number") return new Date(v).toLocaleDateString(LANG);
    if (typeof v === "number") return f && f.digits != null ? v.toLocaleString(LANG, { minimumFractionDigits: f.digits, maximumFractionDigits: f.digits }) : v.toLocaleString(LANG, { maximumFractionDigits: 3 });
    return esc(v);
  }
  const fillTemplate = (tpl, p) => (tpl || "").replace(/\{([^}{]+)\}/g, (m, k) => p[k] == null ? "" : esc(p[k]));
  function popupHTML(def, p) {
    let html = def.title ? `<b>${fillTemplate(def.title, p)}</b>` : "";
    if (def.fields && def.fields.length) {
      const rows = def.fields.filter(f => p[f.name] != null && p[f.name] !== "").map(f => `<tr><td>${esc(f.label)}</td><td>${fmtValue(p[f.name], f)}</td></tr>`);
      if (rows.length) html += `<table>${rows.join("")}</table>`;
    } else if (def.html) {
      html += `<div>${def.html.replace(/\{([^}{]+)\}/g, (m, k) => p[k] == null ? "" : esc(p[k]))}</div>`;
    }
    return html;
  }
  function bindPopups(map) {
    map.on("click", e => {
      const ids = Object.keys(map.__popups || {}).filter(id => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
      if (!ids.length) return;
      const f = map.queryRenderedFeatures(e.point, { layers: ids })[0];
      if (!f) return;
      const html = popupHTML(map.__popups[f.layer.id], f.properties);
      if (html) new maplibregl.Popup({ maxWidth: "320px" }).setLngLat(e.lngLat).setHTML(html).addTo(map);
    });
    map.on("mousemove", e => {
      const ids = Object.keys(map.__popups || {}).filter(id => map.getLayer(id) && map.getLayoutProperty(id, "visibility") !== "none");
      map.getCanvas().style.cursor = ids.length && map.queryRenderedFeatures(e.point, { layers: ids }).length ? "pointer" : "";
    });
  }

  function legendSwatch(it) {
    if (it.shape === "ramp") return `<div class="grad" style="background:linear-gradient(to right,${it.colors.join(",")})"></div><div class="grad-l"><span>${esc(it.min)}</span><span>${esc(it.max)}</span></div>`;
    if (it.shape === "icon") return `<img class="sw" src="${it.icon}" alt="">`;
    if (it.shape === "line") return `<span class="sw line" style="background:${it.stroke || "#888"};height:${Math.max(2, Math.min(6, it.width || 2))}px"></span>`;
    const border = it.stroke && it.width ? `border:${Math.min(3, Math.max(1, it.width))}px solid ${it.stroke};` : "";
    return `<span class="sw ${it.shape === "dot" ? "dot" : ""}" style="background:${it.fill || "transparent"};${border}"></span>`;
  }
  function legendHTML(def, leaves) {
    const out = [];
    const seen = new Set();
    const push = h => { if (!seen.has(h)) { seen.add(h); out.push(h); } };
    [...leaves].reverse().forEach(lid => {
      const e = def.layers[lid];
      e.parts.forEach(p => {
        if (p.raster || p.image || !p.style) return;
        const items = p.style.legend || [];
        if (!items.length) return;
        if (items.length === 1 && items[0].shape !== "ramp" && !items[0].label) {
          push(`<div class="lg-row">${legendSwatch(items[0])}<span>${esc(e.title)}</span></div>`);
          return;
        }
        push(`<div class="lg-title">${esc(e.title)}</div>` + items.map(it => it.shape === "ramp" ? legendSwatch(it) : `<div class="lg-row">${legendSwatch(it)}<span>${esc(it.label)}</span></div>`).join(""));
      });
    });
    return out.join("");
  }

  // A map controller: one MapLibre map that can be switched between web maps and layer states.
  function createMap(container, opts) {
    if (!webglOK()) {
      container.appendChild(el("div", "map-error", t("This map needs WebGL. Turn on hardware acceleration in your browser settings.")));
      return { map: null, ready: Promise.resolve(), show: async () => {} };
    }
    const map = new maplibregl.Map({ container, style: baseStyle(opts && opts.basemap), center: [0, 20], zoom: 1, attributionControl: { compact: true },
      cooperativeGestures: !!(opts && opts.cooperative), fadeDuration: 0 });
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    const legend = el("div", "map-legend"); legend.style.display = "none"; container.appendChild(legend);
    const ready = new Promise(r => map.on("load", () => { map.resize(); r(); }));
    bindPopups(map);
    let state = null;
    return {
      map, ready,
      async show(mapId, layers, extent, showLegend, fitPadding) {
        await ready;
        const token = state = {};
        const def = await mapDef(mapId);
        if (!def) { legend.innerHTML = esc(t("Map not available")); legend.style.display = ""; return; }
        setBasemap(map, def.basemap);
        const leaves = visibleLeaves(def, layers);
        for (const lid of leaves) {   // bottom to top: each moved layer goes on top of the previous ones
          const ids = await ensureLayer(map, def, lid);
          ids.forEach(id => { if (map.getLayer(id)) map.moveLayer(id); });
        }
        if (token !== state) return; // superseded while loading
        if (map.getLayer("labels")) map.moveLayer("labels");
        (map.__labels || new Set()).forEach(id => map.getLayer(id) && map.moveLayer(id));
        const want = new Set(leaves.flatMap(l => map.__lyr[def.id + "|" + l] || []));
        Object.values(map.__lyr || {}).flat().forEach(id => map.getLayer(id) && map.setLayoutProperty(id, "visibility", want.has(id) ? "visible" : "none"));
        const ext = extent && extent.xmin != null ? extent : def.extent;
        if (ext && ext.xmin != null) {
          const ll = (ext.spatialReference || {}).wkid === 4326;
          const sw = ll ? [ext.xmin, ext.ymin] : mercToLL(ext.xmin, ext.ymin), ne = ll ? [ext.xmax, ext.ymax] : mercToLL(ext.xmax, ext.ymax);
          map.fitBounds([sw, ne], { padding: fitPadding || 20, duration: opts && opts.animate === false ? 0 : 1400, essential: true });
        }
        const lg = legendHTML(def, leaves);
        legend.innerHTML = lg; legend.style.display = showLegend !== false && lg ? "" : "none";
      }
    };
  }

  function mapIdOf(n) { const r = res(n.data.map); return (r && r.data.itemId) || n.data.map; }
  function defaultLayers(n) { const r = res(n.data.map); return (r && r.data.mapLayers) || null; }
  function extentOf(n) { const r = res(n.data.map); return n.data.extent || (r && r.data.extent); }

  function webmapBlock(n) {
    const wrap = el("div", "map-block");
    let ctl = null;
    const show = (layers, extent) => { if (!ctl) ctl = createMap(wrap, { cooperative: true }); return ctl.show(mapIdOf(n), layers, extent, n.data.isShowingLegend !== false); };
    io(wrap, () => show(n.data.mapLayers || defaultLayers(n), extentOf(n)));
    nodeMaps[n.id] = { apply: md => show(md.mapLayers || n.data.mapLayers || defaultLayers(n), md.extent || extentOf(n)) };
    const fig = el("figure"); fig.appendChild(wrap);
    if (n.data.caption) fig.appendChild(el("figcaption", null, richText(n.data.caption)));
    return fig;
  }

  function io(target, cb) { // run once when visible
    const ob = new IntersectionObserver(es => { if (es.some(e => e.isIntersecting)) { ob.disconnect(); cb(); } }, { rootMargin: "200px" });
    ob.observe(target);
  }

  // ------------------------------------------------------------------ swipe
  function swipeBlock(n) {
    const box = el("div", "swipe");
    const ids = [n.data.contents["0"], n.data.contents["1"]];
    const panes = ids.map((id, i) => { const p = el("div", "pane" + (i ? " top" : "")); box.appendChild(p); return p; });
    const handle = el("div", "handle"); box.appendChild(handle);
    const kinds = ids.map(id => node(id).type);
    let ctls = [];
    if (kinds.every(k => k === "webmap")) {
      io(box, async () => {
        ctls = panes.map(p => createMap(p, { cooperative: true, animate: false }));
        ids.forEach((id, i) => { const m = node(id); ctls[i].show(mapIdOf(m), m.data.mapLayers || defaultLayers(m), extentOf(m), i === 1); });
        // keep both maps in sync
        let syncing = false;
        ctls.forEach((c, i) => c.map && c.map.on("move", () => {
          if (syncing) return; syncing = true;
          const o = ctls[1 - i].map, m = c.map; if (o) o.jumpTo({ center: m.getCenter(), zoom: m.getZoom(), bearing: m.getBearing(), pitch: m.getPitch() });
          syncing = false;
        }));
        ids.forEach(async (id, i) => {
          const m = node(id); const def = await mapDef(mapIdOf(m));
          const names = def ? visibleLeaves(def, m.data.mapLayers || defaultLayers(m)).reverse().map(l => def.layers[l].title) : [];
          box.appendChild(el("div", "tag " + (i ? "r" : "l"), esc([...new Set(names)].slice(0, 2).join(" + ") || strip(m.data.caption))));
        });
      });
    } else {
      ids.forEach((id, i) => { const m = node(id); const im = el("img"); im.loading = "lazy"; im.src = src(m.data.expressImage) || src(m.data.image); im.alt = strip(m.data.alt || ""); panes[i].appendChild(im); });
    }
    let dragging = false;
    const setPos = clientX => {
      const r = box.getBoundingClientRect(); const pct = Math.min(98, Math.max(2, (clientX - r.left) / r.width * 100));
      handle.style.left = pct + "%"; panes[1].style.clipPath = `inset(0 0 0 ${pct}%)`;
    };
    handle.addEventListener("pointerdown", e => { dragging = true; handle.setPointerCapture(e.pointerId); });
    handle.addEventListener("pointermove", e => { if (dragging) setPos(e.clientX); });
    handle.addEventListener("pointerup", () => { dragging = false; });
    const fig = el("figure"); fig.appendChild(box);
    return fig;
  }

  // ------------------------------------------------------------------ sidecar (immersive)
  function sidecarBlock(n) {
    const d = n.data || {};
    const floating = false; // floating panels are shown as a separate text column so the page scrolls easily
    const sec = el("section", "sidecar " + (floating ? "floating" : (d.subtype === "docked-panel" || d.subtype === "floating-panel") ? "docked" : "slideshow") + (d.narrativePanelPosition === "end" ? " pos-end" : ""));
    const media = el("div", "sc-media"); const panels = el("div", "sc-panels");
    sec.append(media, panels);
    const slides = n.children.map(id => node(id));
    let mapCtl = null, mapStage = null;
    const stages = [];
    const sc = { sec, slides, active: -1, replaced: {} };

    function mediaNodeOf(i) {
      const s = slides[i];
      const rep = sc.replaced[s.id];
      if (rep) return node(rep);
      return node(s.children.find(c => node(c).type !== "immersive-narrative-panel"));
    }
    function stageFor(i) {
      const m = mediaNodeOf(i); if (!m) return null;
      if (m.type === "webmap") {
        if (!mapStage) { mapStage = el("div", "stage"); media.appendChild(mapStage); mapCtl = createMap(mapStage, { cooperative: true }); }
        return { el: mapStage, run: () => mapCtl.show(mapIdOf(m), m.data.mapLayers || defaultLayers(m), extentOf(m), m.data.isShowingLegend !== false,
          floating && innerWidth > 860 ? { top: 30, bottom: 30, right: 30, left: d.narrativePanelPosition === "end" ? 30 : Math.min(480, innerWidth * 0.36) } : 24) };
      }
      const key = m.id;
      let st = stages.find(s => s.key === key);
      if (!st) {
        const e = el("div", "stage");
        if (m.type === "image") { const im = el("img"); im.src = src(m.data.expressImage) || src(m.data.image); im.alt = strip(m.data.alt || ""); e.appendChild(im); }
        else if (m.type === "video") { e.appendChild(videoEl(m, { background: true })); }
        else if (m.type === "chart") { e.appendChild(chartEl(m)); }
        else if (m.type === "swipe") { e.appendChild(swipeBlock(m)); }
        media.appendChild(e); st = { key, el: e }; stages.push(st);
      }
      return { el: st.el, run: () => {} };
    }
    function activate(i, force) {
      if (i === sc.active && !force) return;
      sc.active = i;
      const st = stageFor(i);
      media.querySelectorAll(".stage").forEach(s => s.classList.toggle("on", st && s === st.el));
      media.querySelectorAll("video").forEach(v => { if (st && st.el.contains(v)) v.play().catch(() => {}); else v.pause(); });
      if (st) st.run();
    }
    sc.activate = activate;

    slides.forEach((s, i) => {
      slideRegistry[s.id] = { sc, index: i };
      const panelNode = s.children.map(node).find(c => c.type === "immersive-narrative-panel");
      const step = el("div", "sc-step"); const panel = el("div", "panel");
      if (panelNode) (panelNode.children || []).forEach(cid => renderInto(panel, cid, true));
      if (!panel.textContent.trim() && !panel.querySelector("img,video,table")) panel.classList.add("empty");
      step.appendChild(panel); panels.appendChild(step);
      const m = s.children.map(node).find(c => c.type === "webmap");
      if (m) nodeMaps[m.id] = { apply: md => { activate(i, true); mapCtl && mapCtl.show(mapIdOf(m), md.mapLayers || m.data.mapLayers || defaultLayers(m), md.extent || extentOf(m), true); } };
    });
    const steps = [...panels.children];
    const ob = new IntersectionObserver(es => {
      es.forEach(e => { if (e.isIntersecting) activate(steps.indexOf(e.target)); });
    }, { rootMargin: "-45% 0px -45% 0px" });
    steps.forEach(s => ob.observe(s));
    io(sec, () => activate(0));
    return sec;
  }

  // ------------------------------------------------------------------ generic renderer
  function renderInto(parent, id, inPanel) {
    const n = node(id); if (!n) return; n.id = id;
    const d = n.data || {};
    const sc = sizeClass(n);
    switch (n.type) {
      case "text": {
        const t = d.type || "paragraph";
        if (!d.text || !strip(d.text)) { if (!inPanel) return; return; }
        let e;
        if (t === "bullet-list") e = el("ul", null, richText(d.text));
        else if (t === "numbered-list") e = el("ol", null, richText(d.text));
        else if (t === "quote") e = el("blockquote", null, richText(d.text) + (d.attribution ? `<span class="attr">${richText(d.attribution)}</span>` : ""));
        else if (/^h[1-6]$/.test(t)) e = el(t, null, richText(d.text));
        else e = el("p", null, richText(d.text));
        if (!inPanel) e.classList.add("block"); if (sc && !inPanel) e.classList.add(sc);
        if (d.textAlignment === "center") e.classList.add("center");
        if (d.textSize === "large") e.classList.add("large-text");
        e.id = id; parent.appendChild(e); return;
      }
      case "image": {
        const f = imageEl(n);
        const cfg = n.config || {};
        if (cfg.size === "float") { f.classList.add("float-end"); parent.appendChild(f); return; }
        if (!inPanel) f.classList.add("block"); if (sc) f.classList.add(sc);
        parent.appendChild(f); return;
      }
      case "video": {
        const f = el("figure", inPanel ? "" : "block " + sc); const v = videoEl(n);
        if (d.autoplay) { v.muted = true; v.loop = d.loop !== false; v.autoplay = true; v.setAttribute("muted", ""); }
        f.appendChild(v); if (d.caption || d.alt) f.appendChild(el("figcaption", null, richText(d.caption || d.alt))); parent.appendChild(f); return;
      }
      case "embed": { const f = embedEl(n); f.className = inPanel ? "" : "block " + (sc || "wide"); parent.appendChild(f); return; }
      case "webmap": { const f = webmapBlock(n); f.className = "block " + (sc || "wide"); parent.appendChild(f); return; }
      case "swipe": { const f = swipeBlock(n); f.className = "block " + (sc || "wide"); if (d.caption) f.appendChild(el("figcaption", null, richText(d.caption))); parent.appendChild(f); return; }
      case "chart": { const f = el("figure", "block " + (sc || "wide")); f.appendChild(chartEl(n)); parent.appendChild(f); return; }
      case "table": { const f = el("div", "block " + sc); f.appendChild(tableEl(n)); parent.appendChild(f); return; }
      case "separator": { parent.appendChild(el("div", "clear")); parent.appendChild(el("hr", "separator")); return; }
      case "gallery": {
        const g = el("div", "block gallery " + (sc || "wide"));
        n.children.forEach(cid => { const c = node(cid); const url = src(c.data.expressImage) || src(c.data.image); if (!url) return;
          const im = el("img", "expandable"); im.loading = "lazy"; im.src = url; im.alt = strip(c.data.alt || ""); im.title = strip(c.data.attribution || "");
          im.addEventListener("click", () => lightbox(url)); g.appendChild(im); });
        const fig = el("figure", "block " + (sc || "wide")); g.classList.remove("block"); fig.appendChild(g);
        const credits = [...new Set(n.children.map(cid => node(cid).data.attribution).filter(Boolean))];
        if (d.caption || credits.length) fig.appendChild(el("figcaption", null, richText(d.caption || "") + (credits.length ? `<span class="credit">${credits.map(richText).join(" · ")}</span>` : "")));
        parent.appendChild(fig); return;
      }
      case "timeline": {
        const t = el("div", "block timeline " + sc);
        n.children.forEach(eid => { const ev = el("div", "event"); (node(eid).children || []).forEach(c => renderInto(ev, c, true)); t.appendChild(ev); });
        parent.appendChild(t); return;
      }
      case "immersive": { parent.appendChild(el("div", "clear")); parent.appendChild(sidecarBlock(n)); return; }
      case "button": {
        const w = el("div", "block standard story-button"); const a = el("a", "btn", d.text || "Link");
        a.href = d.link || "#"; a.target = "_blank"; a.rel = "noopener"; w.appendChild(a); parent.appendChild(w); return;
      }
      case "action-button": {  // a button that changes a map or the media of a sidecar slide
        const w = el("div", "block standard story-button"); const b = el("button", "btn action-btn", esc(strip(d.text || d.label || "▶")));
        b.type = "button"; b.dataset.node = n.id; w.appendChild(b); parent.appendChild(w); return;
      }
      case "credits": {
        const c = el("section", "credits");
        n.children.forEach(cid => {
          const k = node(cid);
          if (k.type === "attribution") c.appendChild(el("div", "attr-row", `<b>${strip(k.data.content)}</b>${richText(k.data.attribution)}`));
          else renderInto(c, cid, false);
        });
        parent.appendChild(c); return;
      }
      default:
        (n.children || []).forEach(cid => renderInto(parent, cid, inPanel));
    }
  }

  function coverBlock(n) {
    const d = n.data;
    const sec = el("header", "cover " + (d.type === "sidebyside" ? "sidebyside" : "") + (d.titlePanelVerticalPosition === "top" ? " top" : ""));
    const media = el("div", "cover-media");
    (n.children || []).forEach(cid => { const c = node(cid);
      if (c.type === "video") media.appendChild(videoEl(c, { background: true }));
      else if (c.type === "image") { const im = el("img"); im.src = src(c.data.expressImage) || src(c.data.image); im.alt = ""; media.appendChild(im); } });
    const txt = el("div", "cover-text");
    txt.appendChild(el("h1", null, richText(d.title)));
    if (d.summary) txt.appendChild(el("p", "summary", richText(d.summary)));
    if (d.byline) txt.appendChild(el("div", "byline", richText(d.byline)));
    sec.append(media, txt);
    return sec;
  }

  function headerBar(storyNode, navNode) {
    const h = el("div", "site-header");
    const logo = src(storyNode.data.storyLogoResource);
    const home = el("a", "home", (logo ? `<img src="${logo}" alt="">` : "") + `<span>${esc((SITE && SITE.title) || t("Home"))}</span>`); home.href = "index.html";
    h.appendChild(home);
    if (navNode) {
      const nav = el("nav");
      navNode.data.links.filter(l => !l.isHidden).forEach(l => {
        const t = node(l.nodeId); if (!t) return;
        const label = l.customText || strip(t.data.text);
        if (!label) return;
        const a = el("a", null, label); a.href = "#" + l.nodeId; nav.appendChild(a);
      });
      h.appendChild(nav);
    }
    const card = (INDEX || []).find(c => c.slug === SLUG);
    if (card && card.translations) {
      const names = { el: "Ελληνικά", en: "English" };
      const sw = el("div", "lang-switch");
      sw.appendChild(el("button", "lang-cur", `🌐 ${LANG.toUpperCase()} <span aria-hidden="true">▾</span>`));
      const menu = el("div", "lang-menu");
      Object.entries(card.translations).forEach(([lg, slug]) => {
        const a = el("a", lg === LANG ? "on" : "", names[lg] || lg); a.href = slug + ".html"; a.lang = lg; menu.appendChild(a);
      });
      sw.appendChild(menu); h.appendChild(sw);
    }
    return h;
  }

  function runAction(a) {
    if (a.event === "WebMap_UpdateData" && nodeMaps[a.target]) nodeMaps[a.target].apply(a.data.mapData);
    if (a.event === "ImmersiveSlide_ReplaceMedia" && slideRegistry[a.target]) {
      const r = slideRegistry[a.target]; r.sc.replaced[a.target] = a.data.media; r.sc.activate(r.index, true);
    }
  }
  function bindActions() {
    const byId = {};
    (S.actions || []).forEach(a => { if (a.data && a.data.actionId) byId[a.data.actionId] = a; });
    document.querySelectorAll(".map-action").forEach(span => {
      const a = byId[span.dataset.action]; if (!a) return;
      const run = () => {
        document.querySelectorAll(`.map-action`).forEach(s => { if (s.closest(".panel") === span.closest(".panel")) s.classList.remove("on"); });
        span.classList.add("on");
        runAction(a);
      };
      span.addEventListener("click", run);
      span.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); run(); } });
    });
    document.querySelectorAll(".action-btn").forEach(b => {
      const acts = (S.actions || []).filter(a => a.origin === b.dataset.node);
      if (!acts.length) { b.disabled = true; return; }
      b.addEventListener("click", () => acts.forEach(runAction));
    });
  }

  function navHighlight() {
    const links = [...document.querySelectorAll(".site-header nav a")];
    const targets = links.map(a => document.getElementById(a.getAttribute("href").slice(1))).filter(Boolean);
    const ob = new IntersectionObserver(es => es.forEach(e => {
      if (e.isIntersecting) links.forEach(a => a.classList.toggle("active", a.getAttribute("href") === "#" + e.target.id));
    }), { rootMargin: "-10% 0px -80% 0px" });
    targets.forEach(t => ob.observe(t));
  }

  // ------------------------------------------------------------------ boot
  async function boot() {
    const main = document.querySelector("main");
    main.innerHTML = `<div class="loading">${t("Loading…")}</div>`;
    [S, INDEX, SITE] = await Promise.all([PREVIEW ? Promise.resolve(PREVIEW()) : getJSON(`data/stories/${SLUG}.json`),
      getJSON("data/index.json").catch(() => []), getJSON("data/site.json").catch(() => ({}))]);
    if (S.lang && S.lang !== LANG) { LANG = S.lang; document.documentElement.lang = LANG; }
    document.body.classList.add("theme-" + ((S.source && S.source.theme) || "summit"));
    Object.entries(S.nodes).forEach(([id, n]) => { n.id = id; });
    const storyNode = node(S.root);
    const kids = storyNode.children.map(id => node(id));
    const coverNode = kids.find(k => k.type === "storycover");
    const navNode = kids.find(k => k.type === "navigation");
    main.innerHTML = "";
    document.body.insertBefore(headerBar(storyNode, navNode), main);
    if (coverNode) main.appendChild(coverBlock(coverNode));
    storyNode.children.forEach(id => { const k = node(id); if (k && k.type !== "storycover" && k.type !== "navigation") renderInto(main, id, false); });
    const note = el("footer", "origin-note");
    if (SITE && SITE.footer) note.innerHTML = SITE.footer;
    else if (S.source) note.innerHTML = esc(t("Originally published with ArcGIS StoryMaps.")) + (SITE && SITE.linkOriginal === false || !S.source.url ? "" : ` (<a href="${esc(S.source.url)}" target="_blank" rel="noopener">${esc(t("original"))}</a>)`) + " " + esc(t("Self-hosted with MapLibre GL, converted with storymap-to-maplibre."));
    if (note.innerHTML) main.appendChild(note);
    document.title = strip(coverNode ? coverNode.data.title : "") || document.title;
    bindActions();
    navHighlight();
  }
  boot().catch(e => { document.querySelector("main").innerHTML = `<div class="loading">Error: ${esc(e.message)}</div>`; console.error(e); });
})();
