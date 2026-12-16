"""Convert an ArcGIS web map (operational layers + basemap) into self-hosted GeoJSON files and a map definition."""
import hashlib
import json
import os
import re

from .arcgis import ArcGISError, esri_features_to_geojson, geometry_kind
from .symbology import layer_style, popup_def, popup_fields, scale_range

ESRI = "https://services.arcgisonline.com/ArcGIS/rest/services"
BASEMAPS = {  # raster equivalents of the Esri basemaps (vector basemaps cannot be restyled for MapLibre reliably)
    "light-gray": {"tiles": [f"{ESRI}/Canvas/World_Light_Gray_Base/MapServer/tile/{{z}}/{{y}}/{{x}}"],
                   "labels": [f"{ESRI}/Canvas/World_Light_Gray_Reference/MapServer/tile/{{z}}/{{y}}/{{x}}"], "maxzoom": 16,
                   "attribution": "Esri, HERE, Garmin, © OpenStreetMap contributors"},
    "dark-gray": {"tiles": [f"{ESRI}/Canvas/World_Dark_Gray_Base/MapServer/tile/{{z}}/{{y}}/{{x}}"],
                  "labels": [f"{ESRI}/Canvas/World_Dark_Gray_Reference/MapServer/tile/{{z}}/{{y}}/{{x}}"], "maxzoom": 16,
                  "attribution": "Esri, HERE, Garmin, © OpenStreetMap contributors"},
    "imagery": {"tiles": [f"{ESRI}/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}"], "maxzoom": 19,
                "attribution": "Esri, Maxar, Earthstar Geographics, and the GIS User Community"},
    "hybrid": {"tiles": [f"{ESRI}/World_Imagery/MapServer/tile/{{z}}/{{y}}/{{x}}"],
               "labels": [f"{ESRI}/Reference/World_Boundaries_and_Places/MapServer/tile/{{z}}/{{y}}/{{x}}"], "maxzoom": 19,
               "attribution": "Esri, Maxar, Earthstar Geographics, and the GIS User Community"},
    "streets": {"tiles": [f"{ESRI}/World_Street_Map/MapServer/tile/{{z}}/{{y}}/{{x}}"], "maxzoom": 19,
                "attribution": "Esri, HERE, Garmin, USGS, © OpenStreetMap contributors"},
    "topographic": {"tiles": [f"{ESRI}/World_Topo_Map/MapServer/tile/{{z}}/{{y}}/{{x}}"], "maxzoom": 19,
                    "attribution": "Esri, HERE, Garmin, FAO, NOAA, USGS, © OpenStreetMap contributors"},
    "oceans": {"tiles": [f"{ESRI}/Ocean/World_Ocean_Base/MapServer/tile/{{z}}/{{y}}/{{x}}"],
               "labels": [f"{ESRI}/Ocean/World_Ocean_Reference/MapServer/tile/{{z}}/{{y}}/{{x}}"], "maxzoom": 13,
               "attribution": "Esri, GEBCO, NOAA, National Geographic, Garmin, HERE"},
    "terrain": {"tiles": [f"{ESRI}/World_Terrain_Base/MapServer/tile/{{z}}/{{y}}/{{x}}"],
                "labels": [f"{ESRI}/Reference/World_Reference_Overlay/MapServer/tile/{{z}}/{{y}}/{{x}}"], "maxzoom": 13,
                "attribution": "Esri, USGS, NOAA"},
    "osm": {"tiles": ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"], "maxzoom": 19,
            "attribution": "© OpenStreetMap contributors"},
    "none": {"tiles": [], "attribution": ""},
}
BASEMAP_HINTS = [("dark gray", "dark-gray"), ("dark_gray", "dark-gray"), ("light gray", "light-gray"), ("light_gray", "light-gray"),
                 ("canvas", "light-gray"), ("hybrid", "hybrid"), ("imagery", "imagery"), ("satellite", "imagery"), ("topo", "topographic"),
                 ("ocean", "oceans"), ("terrain", "terrain"), ("openstreetmap", "osm"), ("osm", "osm"), ("street", "streets"),
                 ("navigation", "streets"), ("human geography", "light-gray"), ("community", "streets")]


def basemap_from_webmap(base, override=None):
    if override:
        return dict(BASEMAPS[override], name=override)
    base = base or {}
    layers = base.get("baseMapLayers") or []
    title = (base.get("title") or "").lower()
    # a tiled map service that is not one of the known ones: use it directly
    tiled = [l for l in layers if l.get("layerType") == "ArcGISTiledMapServiceLayer" and l.get("url")]
    names = title + " " + " ".join(((l.get("url") or "") + " " + (l.get("styleUrl") or "") + " " + (l.get("title") or "")).lower() for l in layers)
    for hint, key in BASEMAP_HINTS:
        if hint in names:
            return dict(BASEMAPS[key], name=key)
    if tiled:
        base_l = [l for l in tiled if not l.get("isReference")]
        ref_l = [l for l in tiled if l.get("isReference")]
        return {"name": "custom", "tiles": [l["url"].rstrip("/") + "/tile/{z}/{y}/{x}" for l in base_l[:1]],
                "labels": [l["url"].rstrip("/") + "/tile/{z}/{y}/{x}" for l in ref_l[:1]], "maxzoom": 19,
                "attribution": base.get("title") or ""}
    return dict(BASEMAPS["light-gray"], name="light-gray")


def _opaque_to_jpeg(blob):
    """A PNG without transparent pixels (aerial photos, hillshades) is much smaller as a JPEG."""
    if not blob.startswith(b"\x89PNG") or len(blob) < 400_000:
        return blob
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(blob))
        if im.mode in ("RGBA", "LA", "P"):
            a = im.convert("RGBA").getchannel("A")
            if a.getextrema()[0] < 255:
                return blob
        buf = io.BytesIO()
        im.convert("RGB").save(buf, "JPEG", quality=85, progressive=True)
        return buf.getvalue() if buf.tell() < len(blob) else blob
    except Exception:
        return blob


def safe(s):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", s)[:60] or "layer"


class WebMapConverter:
    def __init__(self, client, site, report, all_fields=False, basemap=None, precision=5, max_features=200000, snapshot=True,
                 max_offset=0.00002):
        self.c, self.site, self.r, self.snapshot, self.max_offset = client, site, report, snapshot, max_offset
        self.all_fields, self.basemap, self.precision, self.max_features = all_fields, basemap, precision, max_features

    def convert(self, item_id):
        wm = self.c.item_data(item_id)
        if not wm:
            raise ArcGISError(f"web map {item_id} is not accessible")
        try:
            title = self.c.item(item_id).get("title") or item_id
        except ArcGISError:
            title = item_id
        self.item_id = item_id
        self.extent = None
        out = {"id": item_id, "title": title, "basemap": basemap_from_webmap(wm.get("baseMap"), self.basemap),
               "layers": {}, "order": []}
        vp = (wm.get("initialState") or {}).get("viewpoint") or {}
        if vp.get("targetGeometry", {}).get("xmin") is not None:
            out["extent"] = vp["targetGeometry"]
            self.extent = out["extent"]
        self.pending = []
        for lyr in wm.get("operationalLayers") or []:
            self._layer(lyr, out, None)
        self._fetch_pending()
        os.makedirs(os.path.join(self.site, "data", "maps"), exist_ok=True)
        with open(os.path.join(self.site, "data", "maps", f"{item_id}.json"), "w", encoding="utf8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        return out

    # ---------------------------------------------------------------- per layer
    def _layer(self, lyr, out, parent):
        lid = lyr.get("id") or safe(lyr.get("title", "layer"))
        while lid in out["layers"]:  # ids are unique in valid web maps; be safe with hand-edited ones
            lid += "_"
        title = lyr.get("title") or lid
        entry = {"title": title, "visible": lyr.get("visibility", True), "parent": parent, "parts": []}
        out["layers"][lid] = entry
        t = lyr.get("layerType") or ""
        warn = lambda m: self.r.warn(f"{title}: {m}")
        opacity = lyr.get("opacity", 1) if lyr.get("opacity") is not None else 1
        try:
            if t == "GroupLayer":
                entry["children"] = []
                for ch in lyr.get("layers") or []:
                    entry["children"].append(ch.get("id"))
                    self._layer(ch, out, lid)
                return
            if t in ("ArcGISFeatureLayer", "SubtypeGroupLayer", "OrientedImageryLayer", "") and (lyr.get("url") or lyr.get("itemId")) and "featureCollection" not in lyr:
                self._feature_service(lyr, lid, entry, opacity, warn)
            elif "featureCollection" in lyr:
                for i, sub in enumerate(lyr["featureCollection"].get("layers") or []):
                    self._feature_collection(sub, f"{lid}_{i}", entry, opacity, lyr, warn)
            elif t in ("ArcGISTiledMapServiceLayer", "ArcGISTiledImageServiceLayer"):
                self._raster(entry, [lyr["url"].rstrip("/") + "/tile/{z}/{y}/{x}"], opacity, lyr, warn)
            elif t == "ArcGISMapServiceLayer":
                vis = ",".join(str(x.get("id")) for x in lyr.get("layers") or [] if x.get("defaultVisibility", True))
                q = "&layers=show:" + vis if vis else ""
                self._raster(entry, [lyr["url"].rstrip("/") + "/export?bbox={bbox-epsg-3857}&bboxSR=3857&imageSR=3857&size=512,512"
                                     "&format=png32&transparent=true&dpi=96&f=image" + q], opacity, lyr, warn, size=512)
            elif t == "ArcGISImageServiceLayer":
                rr = lyr.get("layerDefinition", {}).get("renderingRule") or lyr.get("renderingRule")
                q = "&renderingRule=" + json.dumps(rr, separators=(",", ":")) if rr else ""
                self._raster(entry, [lyr["url"].rstrip("/") + "/exportImage?bbox={bbox-epsg-3857}&bboxSR=3857&imageSR=3857"
                                     "&size=512,512&format=jpgpng&f=image" + q], opacity, lyr, warn, size=512)
            elif t == "WebTiledLayer":
                tpl = lyr.get("templateUrl", "").replace("{level}", "{z}").replace("{col}", "{x}").replace("{row}", "{y}")
                subs = lyr.get("subDomains") or []
                urls = [tpl.replace("{subDomain}", s) for s in subs] if "{subDomain}" in tpl and subs else [tpl]
                self._raster(entry, urls, opacity, lyr, warn)
            elif t == "WMS":
                names = ",".join(lyr.get("visibleLayers") or [x["name"] for x in lyr.get("layers") or [] if x.get("name")])
                ver = lyr.get("version") or "1.3.0"
                crs = "CRS" if ver.startswith("1.3") else "SRS"
                url = (lyr.get("mapUrl") or lyr["url"]).split("?")[0]
                self._raster(entry, [f"{url}?SERVICE=WMS&REQUEST=GetMap&VERSION={ver}&LAYERS={names}&STYLES=&{crs}=EPSG:3857"
                                     "&BBOX={bbox-epsg-3857}&WIDTH=256&HEIGHT=256&FORMAT=image/png&TRANSPARENT=true"], opacity, lyr, warn)
            elif t in ("GeoJSON", "CSV"):
                self._file_layer(lyr, lid, entry, opacity, warn)
            elif t == "VectorTileLayer":
                warn("vector tile layers are not converted (skipped)")
            else:
                warn(f"layer type {t or '?'} not supported (skipped)")
        except ArcGISError as e:
            warn(f"could not be converted: {e}")
        if not entry["parts"] and t != "GroupLayer":
            entry["missing"] = True
        else:
            out["order"].append(lid)

    def _raster(self, entry, tiles, opacity, lyr, warn, size=256):
        if self.snapshot and "{bbox-epsg-3857}" in tiles[0] and "SERVICE=WMS" not in tiles[0]:
            try:
                return self._snapshot(entry, tiles[0], opacity, lyr)
            except (ArcGISError, ValueError, KeyError) as e:
                warn(f"could not save a copy of the image ({e}), it stays linked to the original service")
        part = {"raster": {"tiles": tiles, "tileSize": size}, "opacity": opacity}
        part.update(scale_range(lyr.get("minScale") or lyr.get("layerDefinition", {}).get("minScale"),
                                lyr.get("maxScale") or lyr.get("layerDefinition", {}).get("maxScale")))
        entry["parts"].append(part)
        entry["remote"] = True
        self.r.remote(entry["title"], tiles[0].split("?")[0])

    def _snapshot(self, entry, template, opacity, lyr):
        """Save one image of a map or image service over the web map extent, so the layer no longer needs the service."""
        ext = self.extent
        if not ext:
            info = self.c.request(lyr["url"].rstrip("/"))
            e = info.get("fullExtent") or info.get("extent") or {}
            wkid = (e.get("spatialReference") or {}).get("latestWkid") or (e.get("spatialReference") or {}).get("wkid")
            if wkid not in (3857, 102100) or e.get("xmin") is None:
                raise ArcGISError("no web mercator extent for the image")
            ext = e
        w, h = ext["xmax"] - ext["xmin"], ext["ymax"] - ext["ymin"]
        # a little larger than the initial view, so panning a bit still shows the image
        ext = {"xmin": ext["xmin"] - w * 0.25, "xmax": ext["xmax"] + w * 0.25, "ymin": ext["ymin"] - h * 0.25, "ymax": ext["ymax"] + h * 0.25}
        w, h = w * 1.5, h * 1.5
        px = 2400
        size = f"{px},{max(1, round(px * h / w))}" if w >= h else f"{max(1, round(px * w / h))},{px}"
        url = template.replace("{bbox-epsg-3857}", f"{ext['xmin']},{ext['ymin']},{ext['xmax']},{ext['ymax']}")
        url = re.sub(r"size=\d+,\d+", "size=" + size, url)
        blob = self.c.download(url)
        if not blob.startswith(b"\x89PNG") and not blob[:3] == b"\xff\xd8\xff":
            raise ArcGISError("the service did not return an image")
        blob = _opaque_to_jpeg(blob)
        name = hashlib.sha1(url.encode()).hexdigest()[:16] + (".png" if blob.startswith(b"\x89PNG") else ".jpg")
        os.makedirs(os.path.join(self.site, "data", "rasters"), exist_ok=True)
        with open(os.path.join(self.site, "data", "rasters", name), "wb") as f:
            f.write(blob)
        from .arcgis import _merc_to_ll
        (w0, s0), (e0, n0) = _merc_to_ll(ext["xmin"], ext["ymin"]), _merc_to_ll(ext["xmax"], ext["ymax"])
        part = {"image": {"url": f"data/rasters/{name}", "coordinates": [[w0, n0], [e0, n0], [e0, s0], [w0, s0]]}, "opacity": opacity}
        part.update(scale_range(lyr.get("minScale"), lyr.get("maxScale")))
        entry["parts"].append(part)
        self.r.layer(entry["title"] + " (image)", 1, len(blob))

    # ---------------------------------------------------------------- vector data
    def _feature_service(self, lyr, lid, entry, opacity, warn):
        url = lyr.get("url")
        if not url and lyr.get("itemId"):
            url = self.c.item(lyr["itemId"]).get("url")
            if url and not re.search(r"/\d+$", url):
                url = url.rstrip("/") + "/" + str(lyr.get("layerId", 0))
        if not url:
            raise ArcGISError("layer has no service URL")
        url = url.rstrip("/")
        info = self.c.request(url)
        if info.get("type") in ("Table", "Annotation Layer", "Annotation SubLayer"):
            warn(f"{info.get('type')} skipped")
            return
        ld = dict(info)
        ld.update({k: v for k, v in (lyr.get("layerDefinition") or {}).items() if v is not None})
        drawing = (lyr.get("layerDefinition") or {}).get("drawingInfo") or info.get("drawingInfo") or {}
        geom = geometry_kind(info.get("geometryType"))
        if not geom:
            warn("no geometry (skipped)")
            return
        popup = popup_def(lyr.get("popupInfo"), info.get("fields")) if not lyr.get("disablePopup") else None
        labels = drawing.get("labelingInfo") if lyr.get("showLabels") else None
        style = layer_style(drawing.get("renderer"), geom, opacity, labels, warn)
        fields = self._keep_fields(style, popup, info.get("fields"))
        where = ld.get("definitionExpression") or "1=1"
        part = {"geometry": geom, "style": style}
        if popup and (popup["fields"] or popup.get("html") or popup.get("title")):
            part["popup"] = popup
        part.update(scale_range(ld.get("minScale"), ld.get("maxScale")))
        entry["parts"].append(part)
        self.pending.append({"url": url, "where": where, "fields": fields, "info": info, "part": part, "entry": entry, "warn": warn})

    def _fetch_pending(self):
        """Query each feature service (and filter) once, with the fields every layer that uses it needs."""
        groups = {}
        for p in self.pending:
            groups.setdefault((p["url"], p["where"]), []).append(p)
        for (url, where), ps in groups.items():
            fields = None if any(p["fields"] is None for p in ps) else sorted(set().union(*[p["fields"] for p in ps]))
            try:
                feats = self._query(url, where, fields, ps[0]["info"], ps[0]["warn"])
            except ArcGISError as e:
                for p in ps:
                    p["warn"](f"could not be downloaded: {e}")
                    p["entry"]["parts"].remove(p["part"])
                    if not p["entry"]["parts"]:
                        p["entry"]["missing"] = True
                continue
            src = self._write_features(feats, url + "|" + where)
            for p in ps:
                p["part"]["source"] = src["path"]
                p["part"]["count"] = src["count"]
                self.r.layer(p["entry"]["title"], src["count"], src["size"])
            if src["size"] > 25_000_000:
                ps[0]["warn"](f"{src['size'] // 1_000_000} MB of data: the map will load slowly"
                              + (" and the file is too big for GitHub (100 MB)" if src["size"] > 100_000_000 else "")
                              + ". Try --max-offset 0.0001 to simplify the shapes more.")

    def _query(self, url, where, fields, info, warn):
        oid = info.get("objectIdField") or next((f["name"] for f in info.get("fields") or [] if f.get("type") == "esriFieldTypeOID"), None)
        out_fields = "*" if fields is None else ",".join(sorted(set(fields) | ({oid} if oid else set()))) or "*"
        try:
            ids = self.c.request(url + "/query", {"where": where, "returnIdsOnly": "true"}, post=True).get("objectIds") or []
        except ArcGISError:
            ids = None
        feats = []
        if ids is None:  # services without objectIds: page with resultOffset
            off, page = 0, info.get("maxRecordCount") or 1000
            while True:
                j = self.c.request(url + "/query", {"where": where, "outFields": out_fields, "outSR": 4326, "resultOffset": off,
                                                    "resultRecordCount": page, "returnGeometry": "true", **self._generalize(info)}, post=True)
                feats += j.get("features") or []
                if not j.get("exceededTransferLimit") or not j.get("features"):
                    break
                off += len(j["features"])
        else:
            ids = sorted(ids)
            if len(ids) > self.max_features:
                warn(f"{len(ids)} features, only the first {self.max_features} were kept")
                ids = ids[: self.max_features]
            batch = min(info.get("maxRecordCount") or 1000, 1000)
            for i in range(0, len(ids), batch):
                j = self.c.request(url + "/query", {"objectIds": ",".join(map(str, ids[i:i + batch])), "outFields": out_fields,
                                                    "outSR": 4326, "returnGeometry": "true", "geometryPrecision": self.precision,
                                                    **self._generalize(info)}, post=True)
                feats += j.get("features") or []
        keep = None if fields is None else set(fields)
        return esri_features_to_geojson(feats, 4326, self.precision, keep)

    def _generalize(self, info):
        """Simplify lines and polygons on the server (about 2 m by default): invisible on a web map, much smaller files."""
        if not self.max_offset or info.get("geometryType") in ("esriGeometryPoint", "esriGeometryMultipoint"):
            return {}
        return {"maxAllowableOffset": self.max_offset}

    def _feature_collection(self, sub, lid, entry, opacity, lyr, warn):
        ld = sub.get("layerDefinition") or {}
        fs = sub.get("featureSet") or {}
        geom = geometry_kind(ld.get("geometryType") or fs.get("geometryType"))
        if not geom:
            return
        wkid = (fs.get("spatialReference") or ld.get("spatialReference") or (ld.get("extent") or {}).get("spatialReference") or {}).get("wkid", 102100)
        drawing = ld.get("drawingInfo") or {}
        popup = popup_def(sub.get("popupInfo"), ld.get("fields")) if not lyr.get("disablePopup") else None
        style = layer_style(drawing.get("renderer"), geom, opacity * (sub.get("opacity", 1) or 1), drawing.get("labelingInfo") if lyr.get("showLabels") else None, warn)
        fields = self._keep_fields(style, popup, ld.get("fields"))
        feats = esri_features_to_geojson(fs.get("features") or [], wkid, self.precision, None if fields is None else set(fields))
        if not feats:  # sketch layers keep empty point/line/polygon sub-layers
            return
        self._write_part(lid, entry, feats, geom, style, popup, ld, ld)

    def _file_layer(self, lyr, lid, entry, opacity, warn):
        raw = self.c.download(lyr["url"])
        if lyr.get("layerType") == "GeoJSON":
            gj = json.loads(raw)
            feats = gj.get("features") or []
        else:
            import csv
            import io
            rows = list(csv.DictReader(io.StringIO(raw.decode("utf-8-sig"))))
            li = lyr.get("locationInfo") or {}
            lon, lat = li.get("longitudeFieldName"), li.get("latitudeFieldName")
            if not rows:
                return
            if not lon:
                lon = next((k for k in rows[0] if k.lower() in ("lon", "long", "longitude", "x", "lng")), None)
                lat = next((k for k in rows[0] if k.lower() in ("lat", "latitude", "y")), None)
            feats = []
            for r in rows:
                try:
                    feats.append({"type": "Feature", "properties": r, "geometry": {"type": "Point", "coordinates": [float(r[lon]), float(r[lat])]}})
                except (TypeError, ValueError, KeyError):
                    pass
        g0 = next((f["geometry"]["type"] for f in feats if f.get("geometry")), "Point")
        geom = "polygon" if "Polygon" in g0 else "line" if "Line" in g0 else "point"
        drawing = (lyr.get("layerDefinition") or {}).get("drawingInfo") or {}
        popup = popup_def(lyr.get("popupInfo")) if not lyr.get("disablePopup") else None
        style = layer_style(drawing.get("renderer"), geom, opacity, None, warn)
        self._write_part(lid, entry, feats, geom, style, popup, lyr.get("layerDefinition") or {}, {})

    def _keep_fields(self, style, popup, fields_meta):
        if self.all_fields:
            return None
        return sorted(set(style["fields"]) | set(popup_fields(popup)))

    def _write_features(self, feats, key):
        feats = [f for f in feats if f.get("geometry")]
        body = json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False, separators=(",", ":"))
        name = hashlib.sha1((key + body).encode("utf8")).hexdigest()[:16]
        path = os.path.join(self.site, "data", "layers", name + ".json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf8") as f:
            f.write(body)
        return {"path": f"data/layers/{name}.json", "count": len(feats), "size": len(body.encode("utf8"))}

    def _write_part(self, lid, entry, feats, geom, style, popup, ld, info):
        src = self._write_features(feats, self.item_id + lid)
        part = {"source": src["path"], "geometry": geom, "style": style, "count": src["count"]}
        if popup and (popup["fields"] or popup.get("html") or popup.get("title")):
            part["popup"] = popup
        part.update(scale_range(ld.get("minScale"), ld.get("maxScale")))
        entry["parts"].append(part)
        self.r.layer(entry["title"], src["count"], src["size"])
