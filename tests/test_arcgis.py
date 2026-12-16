from sm2ml.arcgis import esri_geometry_to_geojson, parse_story_url


def test_parse_story_urls():
    i = "0123456789abcdef0123456789abcdef"
    assert parse_story_url(i) == ("https://www.arcgis.com", i)
    assert parse_story_url(f"https://storymaps.arcgis.com/stories/{i}") == ("https://www.arcgis.com", i)
    assert parse_story_url(f"https://myorg.maps.arcgis.com/apps/storymaps/stories/{i}") == ("https://myorg.maps.arcgis.com", i)
    assert parse_story_url(f"https://gis.example.org/portal/apps/storymaps/stories/{i}") == ("https://gis.example.org/portal", i)


def test_point_web_mercator():
    g = esri_geometry_to_geojson({"x": 0, "y": 0}, 102100)
    assert g == {"type": "Point", "coordinates": [0.0, 0.0]}


def test_polygon_with_hole_and_orientation():
    outer = [[0, 0], [0, 10], [10, 10], [10, 0], [0, 0]]       # clockwise: Esri outer ring
    hole = [[2, 2], [8, 2], [8, 8], [2, 8], [2, 2]]            # counter-clockwise: Esri hole
    other = [[20, 0], [20, 5], [25, 5], [25, 0], [20, 0]]
    g = esri_geometry_to_geojson({"rings": [outer, hole, other]}, 4326)
    assert g["type"] == "MultiPolygon" and len(g["coordinates"]) == 2
    assert len(g["coordinates"][0]) == 2  # the hole belongs to the first polygon
    # GeoJSON outer rings are counter-clockwise
    r = g["coordinates"][0][0]
    area = sum(r[i][0] * r[i + 1][1] - r[i + 1][0] * r[i][1] for i in range(len(r) - 1))
    assert area > 0


def test_lines():
    g = esri_geometry_to_geojson({"paths": [[[0, 0], [1, 1]], [[2, 2], [3, 3]]]}, 4326)
    assert g["type"] == "MultiLineString"
