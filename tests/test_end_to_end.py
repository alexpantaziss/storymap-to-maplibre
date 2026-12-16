"""Convert a small synthetic story from the fake portal in tests/mock_portal.py and check the site."""
import base64
import json
import os
import socket
import sys
import threading
from http.server import ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(__file__))
import mock_portal  # noqa: E402

from sm2ml.story import StoryConverter  # noqa: E402

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==")
STORY_ID, MAP_ID = "a" * 32, "b" * 32


def square(x, y, d=0.01):
    return {"type": "Polygon", "coordinates": [[[x, y], [x + d, y], [x + d, y + d], [x, y + d], [x, y]]]}


def fixtures(tmp, port):
    data = os.path.join(tmp, "data")
    os.makedirs(data)
    zones = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": f"Zone {i}", "risk": 1 + i % 3, "secret": "do not copy"}, "geometry": square(23.7 + i * 0.012, 37.98)}
        for i in range(450)]}  # more than maxRecordCount (200): forces batching
    pts = {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"kind": "school" if i % 2 else "park"}, "geometry": {"type": "Point", "coordinates": [23.72 + i * 0.001, 37.99]}}
        for i in range(30)]}
    json.dump(zones, open(os.path.join(data, "zones.geojson"), "w"))
    json.dump(pts, open(os.path.join(data, "places.geojson"), "w"))
    base = f"http://127.0.0.1:{port}/arcgis/rest/services"
    fill = lambda c: {"type": "esriSFS", "style": "esriSFSSolid", "color": c, "outline": {"type": "esriSLS", "color": [255, 255, 255, 255], "width": 0.5}}
    webmap = {"operationalLayers": [
        {"id": "zones", "title": "Risk zones", "layerType": "ArcGISFeatureLayer", "url": f"{base}/zones/FeatureServer/0", "visibility": True,
         "layerDefinition": {"drawingInfo": {"renderer": {"type": "uniqueValue", "field1": "risk", "uniqueValueInfos": [
             {"value": "1", "label": "Low", "symbol": fill([0, 160, 0, 255])}, {"value": "2", "label": "Medium", "symbol": fill([240, 160, 0, 255])},
             {"value": "3", "label": "High", "symbol": fill([200, 0, 0, 255])}]}}},
         "popupInfo": {"title": "{name}", "fieldInfos": [{"fieldName": "risk", "label": "Risk", "visible": True}, {"fieldName": "secret", "visible": False}]}},
        {"id": "grp", "title": "Places", "layerType": "GroupLayer", "visibility": True, "layers": [
            {"id": "high", "title": "High risk only", "layerType": "ArcGISFeatureLayer", "url": f"{base}/zones/FeatureServer/0", "visibility": False,
             "layerDefinition": {"definitionExpression": "risk = 3"}},
            {"id": "places", "title": "Places", "layerType": "ArcGISFeatureLayer", "url": f"{base}/places/FeatureServer/0", "visibility": True}]},
        {"id": "img", "title": "Satellite index", "layerType": "ArcGISImageServiceLayer", "url": f"{base}/index/ImageServer", "visibility": False},
        {"id": "vt", "title": "Vector tiles", "layerType": "VectorTileLayer", "styleUrl": "https://example.com/style.json"}],
        "baseMap": {"title": "Dark Gray Canvas", "baseMapLayers": []},
        "initialState": {"viewpoint": {"targetGeometry": {"xmin": 2630000, "ymin": 4560000, "xmax": 2655000, "ymax": 4585000, "spatialReference": {"wkid": 102100}}}}}
    nodes = {
        "n-root": {"type": "story", "data": {"metaSettings": {"description": "A test story"}}, "config": {"storyLocale": "el"},
                   "children": ["n-cover", "n-nav", "n-h2", "n-text", "n-map", "n-side", "n-img", "n-credits"]},
        "n-cover": {"type": "storycover", "data": {"type": "minimal", "title": "Θερμικός κίνδυνος: δοκιμή", "byline": "Test author"}, "children": ["n-cimg"]},
        "n-cimg": {"type": "image", "data": {"image": "r-cover"}},
        "n-nav": {"type": "navigation", "data": {"links": [{"nodeId": "n-h2"}]}},
        "n-h2": {"type": "text", "data": {"type": "h2", "text": "Introduction"}},
        "n-text": {"type": "text", "data": {"type": "paragraph", "text": "Show <span data-action-type=\"map-action\" id=\"a-1\">high risk</span>."}},
        "n-map": {"type": "webmap", "data": {"map": "r-map", "mapLayers": [{"id": "zones", "title": "Risk zones", "visible": True}], "caption": "Zones"}, "config": {"size": "wide"}},
        "n-side": {"type": "immersive", "data": {"type": "sidecar", "subtype": "docked-panel"}, "children": ["n-s1", "n-s2"]},
        "n-s1": {"type": "immersive-slide", "data": {}, "children": ["n-m1", "n-p1"]},
        "n-m1": {"type": "webmap", "data": {"map": "r-map"}},
        "n-p1": {"type": "immersive-narrative-panel", "data": {}, "children": ["n-t1"]},
        "n-t1": {"type": "text", "data": {"type": "paragraph", "text": "Slide one"}},
        "n-s2": {"type": "immersive-slide", "data": {}, "children": ["n-m2", "n-p2"]},
        "n-m2": {"type": "image", "data": {"image": "r-photo"}},
        "n-p2": {"type": "immersive-narrative-panel", "data": {}, "children": ["n-t2"]},
        "n-t2": {"type": "text", "data": {"type": "paragraph", "text": "Slide two"}},
        "n-img": {"type": "image", "data": {"image": "r-photo", "caption": "A photo"}},
        "n-credits": {"type": "credits", "children": []},
        "n-odd": {"type": "mystery-block", "data": {}}}
    nodes["n-root"]["children"].append("n-odd")
    story = {"root": "n-root", "nodes": nodes, "actions": [
        {"origin": "n-text", "event": "WebMap_UpdateData", "target": "n-map",
         "data": {"actionId": "a-1", "mapData": {"mapLayers": [{"id": "zones", "title": "Risk zones", "visible": False}, {"id": "high", "visible": True}, {"id": "grp", "visible": True}]}}}],
        "resources": {"r-map": {"type": "webmap", "data": {"itemId": MAP_ID, "type": "Web Map"}},
                      "r-cover": {"type": "image", "data": {"resourceId": "cover.png", "provider": "item-resource"}},
                      "r-photo": {"type": "image", "data": {"resourceId": "photo.png", "provider": "item-resource"}},
                      "r-gone": {"type": "image", "data": {"resourceId": "missing.png", "provider": "item-resource"}},
                      "r-theme": {"type": "story-theme", "data": {"themeId": "obsidian"}}}}
    png = os.path.join(tmp, "p.png")
    open(png, "wb").write(PNG)
    os.makedirs(os.path.join(tmp, "rasters"))
    open(os.path.join(tmp, "rasters", "index.png"), "wb").write(PNG)
    return {"data_dir": data, "raster_dir": os.path.join(tmp, "rasters"), "items": {
        STORY_ID: {"info": {"id": STORY_ID, "type": "StoryMap", "title": "Θερμικός κίνδυνος: δοκιμή", "owner": "me"}, "data": story,
                   "resources": {"cover.png": png, "photo.png": png}, "private": True},
        MAP_ID: {"info": {"id": MAP_ID, "type": "Web Map", "title": "Test map"}, "data": webmap}}}


def test_convert_story(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    mock_portal.FIX = fixtures(str(tmp_path), port)
    srv = ThreadingHTTPServer(("127.0.0.1", port), mock_portal.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    site = str(tmp_path / "site")
    try:
        conv = StoryConverter(site, token="secret-token", log=lambda *a: None)
        slug, rep = conv.convert(f"http://127.0.0.1:{port}/apps/storymaps/stories/{STORY_ID}")
    finally:
        srv.shutdown()
    assert slug == "thermikos-kindynos-dokimi"
    for f in ("index.html", "editor.html", "story.html", f"{slug}.html", "assets/story.js", "assets/i18n.js", "data/site.json", ".nojekyll"):
        assert os.path.exists(os.path.join(site, f)), f
    story = json.load(open(os.path.join(site, "data", "stories", f"{slug}.json"), encoding="utf8"))
    assert story["lang"] == "el" and story["source"]["theme"] == "obsidian"
    assert story["resources"]["r-photo"]["data"]["src"] == f"media/{slug}/photo.png"
    assert os.path.exists(os.path.join(site, "media", slug, "photo.png"))
    m = json.load(open(os.path.join(site, "data", "maps", f"{MAP_ID}.json"), encoding="utf8"))
    assert m["basemap"]["name"] == "dark-gray"
    zones = m["layers"]["zones"]["parts"][0]
    gj = json.load(open(os.path.join(site, zones["source"]), encoding="utf8"))
    assert len(gj["features"]) == 450                       # batched queries
    assert "secret" not in gj["features"][0]["properties"]  # only the fields that are drawn or shown
    high = m["layers"]["high"]["parts"][0]
    assert high["count"] == 150 and m["layers"]["high"]["parent"] == "grp"   # definition expression honoured
    assert "image" in m["layers"]["img"]["parts"][0]       # image service saved as a picture
    assert m["layers"]["vt"].get("missing")
    assert zones["popup"]["fields"] == [{"name": "risk", "label": "Risk"}]
    index = json.load(open(os.path.join(site, "data", "index.json"), encoding="utf8"))
    assert index[0]["slug"] == slug and index[0]["image"] == f"media/{slug}/cover.png"
    assert any("mystery-block" in w for w in rep.warnings) and any("Vector tiles" in w for w in rep.warnings)
    assert any("missing.png" in m for m in rep.missing_media)
    report = open(os.path.join(site, "reports", f"{slug}.md"), encoding="utf8").read()
    assert "Things to check" in report
    maps_index = json.load(open(os.path.join(site, "data", "maps", "index.json"), encoding="utf8"))
    assert maps_index == [{"id": MAP_ID, "title": "Test map"}]
