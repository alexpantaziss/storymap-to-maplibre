"""A tiny fake ArcGIS portal + feature service for end-to-end tests.

It serves real captured StoryMaps stories (from a local folder), synthetic web maps whose layers are
GeoJSON files exposed as feature services (with Esri JSON queries, object id batching and paging),
and item resources (images, videos, charts).

    python tests/mock_portal.py --fixtures <dir> --port 8765
"""
import argparse
import json
import math
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

FIX = None
PORT = 8765


def ring_area(r):
    return sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1)) / 2


def to_merc(c):
    return [c[0] * 20037508.342789244 / 180, math.log(math.tan((90 + c[1]) * math.pi / 360)) * 6378137.0]


def esri_geom(g, merc=False):
    f = to_merc if merc else (lambda c: c)
    t, c = g["type"], g["coordinates"]
    if t == "Point":
        x, y = f(c)
        return {"x": x, "y": y}
    if t == "MultiPoint":
        return {"points": [f(p) for p in c]}
    if t == "LineString":
        return {"paths": [[f(p) for p in c]]}
    if t == "MultiLineString":
        return {"paths": [[f(p) for p in l] for l in c]}
    polys = [c] if t == "Polygon" else c
    rings = []
    for poly in polys:
        for i, r in enumerate(poly):
            r = [f(p) for p in r]
            cw = ring_area(r) < 0
            if (i == 0) != cw:  # Esri: outer rings clockwise, holes counter-clockwise
                r = r[::-1]
            rings.append(r)
    return {"rings": rings}


def field_type(v):
    if isinstance(v, bool) or v is None:
        return "esriFieldTypeString"
    if isinstance(v, int):
        return "esriFieldTypeInteger"
    if isinstance(v, float):
        return "esriFieldTypeDouble"
    return "esriFieldTypeString"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, ctype="application/json", code=200):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        self.route(parse_qs(self.rfile.read(n).decode()))

    def do_GET(self):
        self.route(parse_qs(urlparse(self.path).query))

    def route(self, q):
        q = {k: v[0] for k, v in q.items()}
        path = urlparse(self.path).path
        items = FIX["items"]
        m = re.fullmatch(r"/sharing/rest/content/items/(\w+)(/data|/resources|/resources/(.+))?", path)
        if m:
            item = items.get(m.group(1))
            if not item:
                return self.send({"error": {"code": 400, "message": "Item does not exist or is inaccessible."}})
            if item.get("private") and q.get("token") != "secret-token":
                return self.send({"error": {"code": 403, "message": "You do not have permissions to access this resource or perform this operation."}})
            if not m.group(2):
                return self.send(item["info"])
            if m.group(2) == "/data":
                return self.send(item["data"])
            if m.group(2) == "/resources":
                return self.send({"total": len(item.get("resources", {})), "start": 1, "num": 100, "nextStart": -1,
                                  "resources": [{"resource": k} for k in item.get("resources", {})]})
            name = m.group(3)
            blob = resource(item, name)
            if blob is None:
                return self.send({"error": {"code": 404, "message": "Resource does not exist"}}, code=404)
            ext = os.path.splitext(name)[1].lower()
            return self.send(blob, {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                                    ".mp4": "video/mp4", ".json": "application/json", ".svg": "image/svg+xml"}.get(ext, "application/octet-stream"))
        m = re.fullmatch(r"/arcgis/rest/services/(\w+)/FeatureServer/0(/query)?", path)
        if m:
            return self.feature_service(m.group(1), bool(m.group(2)), q)
        m = re.fullmatch(r"/arcgis/rest/services/(\w+)/ImageServer(/exportImage)?", path)
        if m:
            png = os.path.join(FIX.get("raster_dir", ""), m.group(1) + ".png")
            if not os.path.exists(png):
                return self.send({"error": {"code": 500, "message": "Image service not available"}})
            if not m.group(2):
                return self.send({"name": m.group(1), "fullExtent": {"xmin": 2630000, "ymin": 4560000, "xmax": 2655000, "ymax": 4585000, "spatialReference": {"wkid": 102100}}})
            with open(png, "rb") as f:
                return self.send(f.read(), "image/png")
        return self.send({"error": {"code": 404, "message": "not found"}}, code=404)

    def feature_service(self, name, query, q):
        fc = load_fc(name)
        feats = fc["features"]
        geom = feats[0]["geometry"]["type"] if feats else "Point"
        gtype = {"Point": "esriGeometryPoint", "MultiPoint": "esriGeometryMultipoint", "LineString": "esriGeometryPolyline",
                 "MultiLineString": "esriGeometryPolyline", "Polygon": "esriGeometryPolygon", "MultiPolygon": "esriGeometryPolygon"}[geom]
        props = feats[0]["properties"] if feats else {}
        fields = [{"name": "OBJECTID", "type": "esriFieldTypeOID", "alias": "OBJECTID"}] + \
                 [{"name": k, "type": field_type(v), "alias": k.replace("_", " ").title()} for k, v in props.items()]
        if not query:
            return self.send({"type": "Feature Layer", "name": name, "geometryType": gtype, "objectIdField": "OBJECTID",
                              "fields": fields, "maxRecordCount": 200, "drawingInfo": {"renderer": {"type": "simple", "symbol": None}}})
        where = q.get("where", "1=1")
        sel = list(enumerate(feats, start=1))
        mw = re.fullmatch(r"\s*(\w+)\s*=\s*'?([^']*)'?\s*", where)
        if where.strip() != "1=1" and mw:
            sel = [(i, f) for i, f in sel if str(f["properties"].get(mw.group(1))) == mw.group(2)]
        if q.get("returnIdsOnly") == "true":
            return self.send({"objectIdFieldName": "OBJECTID", "objectIds": [i for i, _ in sel]})
        if q.get("objectIds"):
            ids = set(int(x) for x in q["objectIds"].split(","))
            sel = [(i, f) for i, f in sel if i in ids]
        if len(sel) > 200:
            return self.send({"error": {"code": 400, "message": "too many features requested"}})
        out_fields = q.get("outFields", "*")
        keep = None if out_fields == "*" else set(out_fields.split(","))
        merc = q.get("outSR") not in ("4326", None)
        res = []
        for i, f in sel:
            attrs = dict(f["properties"], OBJECTID=i)
            if keep is not None:
                attrs = {k: v for k, v in attrs.items() if k in keep}
            res.append({"attributes": attrs, "geometry": esri_geom(f["geometry"], merc)})
        self.send({"geometryType": gtype, "spatialReference": {"wkid": 4326}, "features": res})


_fc_cache = {}


def load_fc(name):
    if name not in _fc_cache:
        with open(os.path.join(FIX["data_dir"], name + ".geojson"), encoding="utf8") as f:
            _fc_cache[name] = json.load(f)
    return _fc_cache[name]


def resource(item, name):
    r = item.get("resources", {}).get(name)
    if isinstance(r, (dict, list)):
        return json.dumps(r).encode()
    if isinstance(r, str) and os.path.exists(r):
        with open(r, "rb") as f:
            return f.read()
    return None


def serve(fixtures, port):
    global FIX, PORT
    PORT = port
    with open(fixtures, encoding="utf8") as f:
        FIX = json.load(f)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--fixtures", required=True)
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    serve(a.fixtures, a.port)
