"""Minimal read-only client for the ArcGIS REST API (ArcGIS Online and ArcGIS Enterprise).

Only GET/POST requests that read data are made: nothing in the source organisation is ever changed.
"""
import json
import math
import re
import time
from urllib.parse import urlparse

import requests

ITEM_ID = re.compile(r"\b([0-9a-f]{32})\b", re.I)


class ArcGISError(RuntimeError):
    pass


class FatalError(ArcGISError):
    """Errors that retrying will not fix (not found, no permission, bad request)."""


def parse_story_url(value, session=None):
    """Return (portal_url, item_id) from a story URL, a short arcg.is link or a bare item id."""
    value = value.strip()
    if re.fullmatch(r"[0-9a-f]{32}", value, re.I):
        return "https://www.arcgis.com", value.lower()
    if "arcg.is/" in value:  # short link: follow the redirect
        r = (session or requests).get(value, allow_redirects=True, timeout=30)
        value = r.url
    m = ITEM_ID.search(value)
    if not m:
        raise ArcGISError(f"no item id found in {value!r}")
    u = urlparse(value if "://" in value else "https://" + value)
    host = u.netloc.lower()
    if host.endswith(".maps.arcgis.com"):
        portal = f"https://{host}"
    elif host.endswith("arcgis.com"):  # storymaps.arcgis.com, www.arcgis.com
        portal = "https://www.arcgis.com"
    else:  # ArcGIS Enterprise: https://host/<webadaptor>/apps/storymaps/...
        parts = [p for p in u.path.split("/") if p]
        adaptor = parts[0] if parts and parts[0] not in ("apps", "sharing", "home") else ""
        portal = f"{u.scheme or 'https'}://{host}" + (f"/{adaptor}" if adaptor else "")
    return portal, m.group(1).lower()


class Client:
    def __init__(self, portal="https://www.arcgis.com", token=None, username=None, password=None, log=print, retries=4):
        self.portal = portal.rstrip("/")
        self.rest = self.portal + "/sharing/rest"
        self.s = requests.Session()
        self.s.headers["User-Agent"] = "storymap-to-maplibre (+https://github.com/alexpantaziss/storymap-to-maplibre)"
        self.token = token
        self.log = log
        self.retries = retries
        self.requests = 0
        if not token and username and password:
            self.token = self._generate_token(username, password)

    # -------------------------------------------------------------- low level
    def _generate_token(self, username, password):
        r = self.s.post(self.rest + "/generateToken", data={"username": username, "password": password, "referer": self.portal,
                                                            "expiration": 120, "f": "json"}, timeout=60)
        j = r.json()
        if "token" not in j:
            raise ArcGISError("could not sign in: " + json.dumps(j.get("error", j))[:300])
        return j["token"]

    def request(self, url, params=None, post=False, raw=False, timeout=120, auth=True):
        params = dict(params or {})
        if not raw:
            params.setdefault("f", "json")
        if self.token and auth and self._same_org(url):
            params["token"] = self.token
        last = None
        for attempt in range(self.retries):
            try:
                self.requests += 1
                r = self.s.post(url, data=params, timeout=timeout) if post else self.s.get(url, params=params, timeout=timeout)
                if r.status_code in (429, 500, 502, 503, 504):
                    raise ArcGISError(f"HTTP {r.status_code} for {url}")
                if r.status_code != 200:
                    raise FatalError(f"HTTP {r.status_code} for {url}")
                if raw:
                    return r.content
                j = r.json()
                if isinstance(j, dict) and "error" in j:
                    err = j["error"]
                    msg = f"{url}: {err.get('code')} {err.get('message')} {' '.join(err.get('details') or [])}".strip()
                    if err.get("code") in (400, 403, 404, 498, 499):
                        raise FatalError(msg)
                    raise ArcGISError(msg)
                return j
            except FatalError:
                raise
            except (requests.RequestException, ValueError, ArcGISError) as e:
                last = e
                time.sleep(1.5 * (attempt + 1))
        raise ArcGISError(str(last))

    def _same_org(self, url):
        """Send the token to the portal and to ArcGIS-hosted services, never to third-party servers."""
        host = urlparse(url).netloc.lower()
        return host == urlparse(self.portal).netloc.lower() or host.endswith(".arcgis.com") or host.endswith(".arcgisonline.com")

    # -------------------------------------------------------------- items
    def item(self, item_id):
        return self.request(f"{self.rest}/content/items/{item_id}")

    def item_data(self, item_id):
        try:
            data = self.request(f"{self.rest}/content/items/{item_id}/data", raw=True)
        except ArcGISError:
            return None
        try:
            return json.loads(data or b"null")
        except ValueError:
            return None

    def resources(self, item_id):
        out, start = [], 1
        while start > 0:
            j = self.request(f"{self.rest}/content/items/{item_id}/resources", {"start": start, "num": 100})
            out += j.get("resources", [])
            start = j.get("nextStart", -1)
        return out

    def resource(self, item_id, name):
        return self.request(f"{self.rest}/content/items/{item_id}/resources/{name}", raw=True)

    def download(self, url):
        return self.request(url, raw=True, auth=True)


# -------------------------------------------------------------------------------- Esri JSON -> GeoJSON
def _merc_to_ll(x, y):
    return [x / 20037508.342789244 * 180, math.degrees(math.atan(math.exp(y / 6378137.0))) * 2 - 90]


def _ring_area(r):
    return sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1)) / 2


def _inside(pt, ring):
    x, y = pt
    c = False
    for i in range(len(ring) - 1):
        (x1, y1), (x2, y2) = ring[i][:2], ring[i + 1][:2]
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-300) + x1:
            c = not c
    return c


def esri_geometry_to_geojson(g, wkid=4326, precision=6):
    """Convert an Esri JSON geometry (in WGS84 or Web Mercator) to a GeoJSON geometry."""
    if not g:
        return None
    merc = wkid in (102100, 102113, 3857, 900913)
    if not merc and wkid not in (4326, None):
        raise ArcGISError(f"unsupported spatial reference {wkid}")

    def pt(c):
        p = _merc_to_ll(c[0], c[1]) if merc else [c[0], c[1]]
        return [round(p[0], precision), round(p[1], precision)]

    if "x" in g:
        if g["x"] is None or (isinstance(g["x"], float) and math.isnan(g["x"])):
            return None
        return {"type": "Point", "coordinates": pt([g["x"], g["y"]])}
    if "points" in g:
        return {"type": "MultiPoint", "coordinates": [pt(c) for c in g["points"]]}
    if "paths" in g:
        paths = [[pt(c) for c in p] for p in g["paths"] if len(p) > 1]
        if not paths:
            return None
        return {"type": "LineString", "coordinates": paths[0]} if len(paths) == 1 else {"type": "MultiLineString", "coordinates": paths}
    if "rings" in g:
        rings = [[pt(c) for c in r] for r in g["rings"] if len(r) > 3]
        outers, holes = [], []
        for r in rings:  # Esri: outer rings clockwise (negative signed area), holes counter-clockwise
            (outers if _ring_area(r) < 0 else holes).append(r)
        if not outers:  # badly oriented data: treat everything as outer rings
            outers, holes = holes, []
        polys = [[o[::-1]] for o in outers]  # GeoJSON (RFC 7946): outer rings counter-clockwise
        for h in holes:
            host = next((p for p in polys if _inside(h[0], p[0])), polys[0])
            host.append(h[::-1])
        return {"type": "Polygon", "coordinates": polys[0]} if len(polys) == 1 else {"type": "MultiPolygon", "coordinates": polys}
    return None


def esri_features_to_geojson(features, wkid=4326, precision=6, keep=None):
    out = []
    for f in features:
        geom = esri_geometry_to_geojson(f.get("geometry"), wkid, precision)
        props = f.get("attributes") or {}
        if keep is not None:
            props = {k: v for k, v in props.items() if k in keep}
        out.append({"type": "Feature", "properties": props, "geometry": geom})
    return out


def geometry_kind(esri_type):
    return {"esriGeometryPoint": "point", "esriGeometryMultipoint": "point", "esriGeometryPolyline": "line",
            "esriGeometryPolygon": "polygon", "esriGeometryEnvelope": "polygon"}.get(esri_type)
