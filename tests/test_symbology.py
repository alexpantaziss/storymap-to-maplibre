from sm2ml.symbology import css, layer_style, norm_symbol, popup_def, scale_range


def test_css_colours():
    assert css([255, 0, 0, 255]) == "rgba(255,0,0,1.0)"
    assert css([0, 0, 255, 0]) == "rgba(0,0,255,0.0)"
    assert css({"type": "CIMRGBColor", "values": [10, 20, 30, 50]}) == "rgba(10,20,30,0.5)"


def test_simple_fill():
    r = {"type": "simple", "symbol": {"type": "esriSFS", "style": "esriSFSSolid", "color": [200, 0, 0, 255],
                                      "outline": {"type": "esriSLS", "color": [0, 0, 0, 255], "width": 1}}}
    s = layer_style(r, "polygon", opacity=0.5)
    fill, line = s["layers"]
    assert fill["type"] == "fill" and fill["paint"]["fill-color"] == "rgba(200,0,0,1.0)" and fill["paint"]["fill-opacity"] == 0.5
    assert line["type"] == "line" and abs(line["paint"]["line-width"] - 1.333) < 1e-6


def test_unique_values_match_expression():
    sym = lambda c: {"type": "esriSMS", "style": "esriSMSCircle", "color": c, "size": 6}
    r = {"type": "uniqueValue", "field1": "kind", "uniqueValueInfos": [
        {"value": "a", "label": "A", "symbol": sym([255, 0, 0, 255])}, {"value": "b", "label": "B", "symbol": sym([0, 0, 255, 255])}]}
    s = layer_style(r, "point")
    c = s["layers"][0]["paint"]["circle-color"]
    assert c[0] == "match" and c[1] == ["to-string", ["get", "kind"]] and c[2:6] == ["a", "rgba(255,0,0,1.0)", "b", "rgba(0,0,255,1.0)"]
    assert c[-1] == "rgba(0,0,0,0)"  # unmatched values are not drawn, as in ArcGIS
    assert [i["label"] for i in s["legend"]] == ["A", "B"] and s["fields"] == ["kind"]


def test_class_breaks_step_expression():
    sym = lambda c: {"type": "esriSFS", "style": "esriSFSSolid", "color": c}
    r = {"type": "classBreaks", "field": "v", "minValue": 0, "classBreakInfos": [
        {"classMaxValue": 10, "symbol": sym([1, 1, 1, 255])}, {"classMaxValue": 20, "symbol": sym([2, 2, 2, 255])},
        {"classMaxValue": 30, "symbol": sym([3, 3, 3, 255])}]}
    c = layer_style(r, "polygon")["layers"][0]["paint"]["fill-color"]
    assert c == ["step", ["to-number", ["get", "v"]], "rgba(1,1,1,1.0)", 10, "rgba(2,2,2,1.0)", 20, "rgba(3,3,3,1.0)"]


def test_colour_ramp_visual_variable():
    r = {"type": "simple", "symbol": {"type": "esriSFS", "color": [0, 0, 0, 255]},
         "visualVariables": [{"type": "colorInfo", "field": "t", "stops": [{"value": 1, "color": [255, 255, 255, 255]}, {"value": 5, "color": [255, 0, 0, 255]}]}]}
    s = layer_style(r, "polygon")
    assert s["layers"][0]["paint"]["fill-color"][:3] == ["interpolate", ["linear"], ["to-number", ["get", "t"]]]
    assert s["legend"][0]["shape"] == "ramp"


def test_cim_symbol():
    sym = {"type": "CIMSymbolReference", "symbol": {"type": "CIMPolygonSymbol", "symbolLayers": [
        {"type": "CIMSolidStroke", "enable": True, "width": 0.7, "color": {"type": "CIMRGBColor", "values": [0, 0, 0, 100]}},
        {"type": "CIMSolidFill", "enable": True, "color": {"type": "CIMRGBColor", "values": [0, 128, 0, 100]}}]}}
    n = norm_symbol(sym)
    assert n["fill"] == "rgba(0,128,0,1.0)" and n["stroke"] == "rgba(0,0,0,1.0)"


def test_picture_marker_becomes_icon():
    r = {"type": "simple", "symbol": {"type": "esriPMS", "imageData": "iVBORw0KGgo=", "contentType": "image/png", "width": 20, "height": 20}}
    s = layer_style(r, "point")
    assert s["kind"] == "icon" and s["images"]["img0"].startswith("data:image/png;base64,")


def test_arcade_field_expression_and_unsupported_warning():
    warnings = []
    r = {"type": "uniqueValue", "valueExpression": "$feature.TYPE", "uniqueValueInfos": [{"value": "x", "symbol": {"type": "esriSLS", "color": [1, 2, 3, 255], "width": 1}}]}
    s = layer_style(r, "line", warn=warnings.append)
    assert s["layers"][0]["paint"]["line-color"][1] == ["to-string", ["get", "TYPE"]] and not warnings
    layer_style({"type": "uniqueValue", "valueExpression": "IIf($feature.a > 1, 'x', 'y')", "uniqueValueInfos": []}, "line", warn=warnings.append)
    assert warnings


def test_labels_and_popups():
    s = layer_style(None, "polygon", labels=[{"labelExpressionInfo": {"expression": "$feature.NAME"}, "symbol": {"type": "esriTS", "color": [0, 0, 0, 255], "font": {"size": 9}}}])
    lab = s["layers"][-1]
    assert lab["type"] == "symbol" and lab["layout"]["text-field"] == ["to-string", ["get", "NAME"]] and "NAME" in s["fields"]
    p = popup_def({"title": "{NAME}", "fieldInfos": [{"fieldName": "pop", "label": "Population", "visible": True, "format": {"places": 0}},
                                                      {"fieldName": "secret", "visible": False}]})
    assert p == {"title": "{NAME}", "fields": [{"name": "pop", "label": "Population", "digits": 0}]}


def test_scale_range():
    z = scale_range(577790.554289, 4513.988705)
    assert abs(z["minzoom"] - 10) < 0.01 and abs(z["maxzoom"] - 17) < 0.01
