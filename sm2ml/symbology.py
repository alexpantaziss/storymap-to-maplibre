"""Translate ArcGIS web map drawing info (renderers, symbols, labels, popups) into MapLibre GL layers.

The output of :func:`layer_style` is a plain dict that the viewer (``story.js``) adds to the map as is:

    {"kind": "fill" | "line" | "circle" | "icon" | "heatmap",
     "layers": [<MapLibre layer without id/source>, ...],
     "images": {"name": "data:image/png;base64,..."},       # picture markers
     "legend": [{"label": str, "fill": css, "stroke": css, "shape": "fill"|"line"|"dot"|"icon"|"ramp", ...}],
     "fields": [field names the style needs]}

Anything that cannot be translated is reported through the ``warn`` callback and replaced by a sensible default,
so a story always renders.
"""
import math
import re

PT = 1.333  # ArcGIS sizes are in points; MapLibre uses CSS pixels
DEFAULT_FILL = [8, 122, 150, 200]
DEFAULT_LINE = [8, 122, 150, 255]


# ---------------------------------------------------------------------------------------------------- colours
def css(c, alpha_mul=1.0):
    """ArcGIS colour [r, g, b, a(0-255)] or CIM colour object -> CSS rgba()."""
    if c is None:
        return "rgba(0,0,0,0)"
    if isinstance(c, dict):  # CIMRGBColor / CIMHSVColor ...: values with alpha 0-100
        v = list(c.get("values") or [0, 0, 0, 100])
        t = c.get("type", "CIMRGBColor")
        if t == "CIMHSVColor":
            v = _hsv(v)
        elif t == "CIMCMYKColor" and len(v) >= 4:
            cc, m, y, k = [x / 100 for x in v[:4]]
            v = [255 * (1 - cc) * (1 - k), 255 * (1 - m) * (1 - k), 255 * (1 - y) * (1 - k)] + list(v[4:5] or [100])
        a = (v[3] if len(v) > 3 else 100) / 100
        return f"rgba({round(v[0])},{round(v[1])},{round(v[2])},{_r(a * alpha_mul)})"
    if isinstance(c, str):
        return c
    c = list(c) + [255] * (4 - len(c))
    return f"rgba({round(c[0])},{round(c[1])},{round(c[2])},{_r(c[3] / 255 * alpha_mul)})"


def _hsv(v):
    h, s, val = v[0] / 360, v[1] / 100, v[2] / 100
    i = int(h * 6) % 6
    f = h * 6 - int(h * 6)
    p, q, t = val * (1 - s), val * (1 - f * s), val * (1 - (1 - f) * s)
    r, g, b = [(val, t, p), (q, val, p), (p, val, t), (p, q, val), (t, p, val), (val, p, q)][i]
    return [r * 255, g * 255, b * 255] + list(v[3:4] or [100])


def _r(x):
    return round(max(0.0, min(1.0, x)), 3)


# ---------------------------------------------------------------------------------------------------- symbols
def norm_symbol(sym, warn=lambda m: None):
    """Reduce any ArcGIS symbol to the handful of properties MapLibre can draw."""
    out = {"fill": None, "stroke": None, "width": 0.0, "size": 0.0, "dash": None, "icon": None, "shape": "circle"}
    if not sym:
        return out
    t = sym.get("type", "")
    if t == "CIMSymbolReference":
        return _norm_cim(sym.get("symbol") or {}, out, warn)
    if t == "esriSFS":
        out["fill"] = None if sym.get("style") == "esriSFSNull" else css(sym.get("color"))
        if sym.get("style") not in (None, "esriSFSSolid", "esriSFSNull"):
            # hatched fills: keep the colour, a bit lighter
            out["fill"] = css(sym.get("color"), 0.45)
        o = sym.get("outline") or {}
        if o and o.get("style") != "esriSLSNull":
            out["stroke"], out["width"] = css(o.get("color")), (o.get("width") or 0) * PT
            out["dash"] = _dash(o.get("style"))
    elif t == "esriSLS":
        if sym.get("style") != "esriSLSNull":
            out["stroke"], out["width"] = css(sym.get("color")), (sym.get("width") or 1) * PT
            out["dash"] = _dash(sym.get("style"))
    elif t == "esriSMS":
        out["fill"] = css(sym.get("color"))
        out["size"] = (sym.get("size") or 8) * PT
        out["shape"] = {"esriSMSSquare": "square", "esriSMSDiamond": "diamond", "esriSMSTriangle": "triangle",
                        "esriSMSCross": "cross", "esriSMSX": "x"}.get(sym.get("style"), "circle")
        o = sym.get("outline") or {}
        if o:
            out["stroke"], out["width"] = css(o.get("color")), (o.get("width") or 0) * PT
    elif t == "esriPMS":
        if sym.get("imageData"):
            out["icon"] = f"data:{sym.get('contentType') or 'image/png'};base64,{sym['imageData']}"
        elif sym.get("url", "").startswith(("http", "data:")):
            out["icon"] = sym["url"]
        out["size"] = max(sym.get("width") or 16, sym.get("height") or 16) * PT
    elif t == "esriPFS":
        warn("picture fill drawn as a plain fill")
        out["fill"] = "rgba(128,128,128,0.35)"
        o = sym.get("outline") or {}
        if o:
            out["stroke"], out["width"] = css(o.get("color")), (o.get("width") or 0) * PT
    elif t == "esriTS":
        pass
    else:
        warn(f"symbol type {t or '?'} not supported, default used")
        out["fill"], out["stroke"], out["width"], out["size"] = css(DEFAULT_FILL), css(DEFAULT_LINE), 1.0, 8.0
    return out


def _dash(style):
    return {"esriSLSDash": [3, 2], "esriSLSDot": [1, 2], "esriSLSDashDot": [3, 2, 1, 2], "esriSLSShortDash": [2, 2],
            "esriSLSLongDash": [6, 3], "esriSLSShortDot": [1, 1]}.get(style)


def _norm_cim(s, out, warn):
    layers = [l for l in s.get("symbolLayers") or [] if l.get("enable", True)]
    for l in layers:
        t = l.get("type")
        if t == "CIMSolidFill" and out["fill"] is None:
            out["fill"] = css(l.get("color"))
        elif t in ("CIMHatchFill", "CIMPictureFill", "CIMGradientFill") and out["fill"] is None:
            col = (l.get("lineSymbol") or {}).get("symbolLayers", [{}])[0].get("color") if t == "CIMHatchFill" else None
            out["fill"] = css(col, 0.45) if col else "rgba(128,128,128,0.35)"
        elif t == "CIMSolidStroke" and out["stroke"] is None:
            out["stroke"], out["width"] = css(l.get("color")), (l.get("width") or 1) * PT
            for e in l.get("effects") or []:
                if e.get("type") == "CIMGeometricEffectDashes":
                    out["dash"] = [max(0.5, x / max(l.get("width") or 1, 0.5)) for x in e.get("dashTemplate") or [3, 2]]
        elif t == "CIMVectorMarker" and not out["size"]:
            out["size"] = (l.get("size") or 8) * PT
            for g in l.get("markerGraphics") or []:
                sub = _norm_cim(g.get("symbol") or {}, {"fill": None, "stroke": None, "width": 0, "size": 0, "dash": None,
                                                         "icon": None, "shape": "circle"}, warn)
                out["fill"] = out["fill"] or sub["fill"]
                if sub["stroke"] and not out["stroke"]:
                    out["stroke"], out["width"] = sub["stroke"], sub["width"]
                geom = g.get("geometry") or {}
                if "rings" in geom and len(geom["rings"][0]) == 5:
                    out["shape"] = "square"
        elif t == "CIMPictureMarker" and not out["icon"]:
            url = l.get("url", "")
            if url.startswith("data:"):
                out["icon"] = url
            out["size"] = (l.get("size") or 16) * PT
        elif t == "CIMCharacterMarker" and not out["size"]:
            out["size"] = (l.get("size") or 10) * PT
            sub = (l.get("symbol") or {}).get("symbolLayers") or []
            for x in sub:
                if x.get("type") == "CIMSolidFill":
                    out["fill"] = out["fill"] or css(x.get("color"))
    if not layers:
        warn("empty CIM symbol")
    return out


# ---------------------------------------------------------------------------------------------------- renderers
def _classes(renderer, warn):
    """Return (field_expr, kind, classes, default) where classes = [(key, label, symbol)]."""
    t = renderer.get("type")
    if t == "uniqueValue":
        infos = list(renderer.get("uniqueValueInfos") or [])
        for g in renderer.get("uniqueValueGroups") or []:  # newer web maps
            for c in g.get("classes") or []:
                for vals in c.get("values") or []:
                    infos.append({"value": (renderer.get("fieldDelimiter") or ",").join(str(v) for v in vals),
                                  "label": c.get("label"), "symbol": c.get("symbol")})
        seen, uniq = set(), []
        for i in infos:
            k = str(i.get("value"))
            if k not in seen:
                seen.add(k)
                uniq.append(i)
        fields = [renderer.get(k) for k in ("field1", "field2", "field3") if renderer.get(k)]
        expr = _value_expression(renderer, warn)
        if expr is None and not fields:
            return None
        if expr is not None:
            expr = ["to-string", expr]
        else:
            if len(fields) == 1:
                expr = ["to-string", ["get", fields[0]]]
            else:
                delim = renderer.get("fieldDelimiter") or ","
                expr = ["concat"]
                for i, f in enumerate(fields):
                    if i:
                        expr.append(delim)
                    expr.append(["to-string", ["get", f]])
        classes = [(str(i.get("value")), i.get("label") or str(i.get("value")), i.get("symbol")) for i in uniq]
        return expr, "match", classes, (renderer.get("defaultSymbol"), renderer.get("defaultLabel"))
    if t == "classBreaks":
        field = renderer.get("field")
        expr = _value_expression(renderer, warn)
        if expr is None:
            if not field:
                return None
            expr = ["to-number", ["get", field]]
        if renderer.get("normalizationType") == "esriNormalizeByField" and renderer.get("normalizationField"):
            expr = ["/", expr, ["max", ["to-number", ["get", renderer["normalizationField"]]], 1e-12]]
        elif renderer.get("normalizationType") not in (None, "esriNormalizeByField"):
            warn(f"normalisation {renderer.get('normalizationType')} ignored")
        infos = sorted(renderer.get("classBreakInfos") or [], key=lambda c: c.get("classMaxValue", 0))
        classes, lo = [], renderer.get("minValue")
        for c in infos:
            mn = c.get("classMinValue", lo)
            classes.append((mn, c.get("label") or f"{_fmt(mn)} – {_fmt(c.get('classMaxValue'))}", c.get("symbol")))
            lo = c.get("classMaxValue")
        return expr, "step", classes, (renderer.get("defaultSymbol"), renderer.get("defaultLabel"))
    return None


def _value_expression(renderer, warn):
    """Translate trivial Arcade value expressions ($feature.NAME, $feature["NAME"])."""
    vx = renderer.get("valueExpression")
    if not vx:
        return None
    m = re.fullmatch(r"\s*(?:return\s+)?\$feature(?:\.(\w+)|\[\s*['\"]([^'\"]+)['\"]\s*\])\s*;?\s*", vx)
    if m:
        return ["get", m.group(1) or m.group(2)]
    warn("Arcade value expression not supported, default symbol used")
    return ["literal", "__arcade__"]


def _fmt(v):
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.3g}" if abs(v) < 1000 else f"{v:,.0f}"
    return str(v)


def _visual_variables(renderer):
    out = {}
    for vv in renderer.get("visualVariables") or []:
        if vv.get("type") == "colorInfo" and vv.get("stops") and vv.get("field"):
            out["color"] = vv
        elif vv.get("type") == "sizeInfo" and vv.get("field") and vv.get("minDataValue") is not None:
            out["size"] = vv
        elif vv.get("type") == "opacityInfo":
            pass
    return out


def _by_class(expr, kind, keys, values, default):
    """Build a match/step expression, collapsing to a constant when every class is the same."""
    if all(v == values[0] for v in values) and (default is None or default == values[0]):
        return values[0]
    if kind == "match":
        e = ["match", expr]
        for k, v in zip(keys, values):
            e += [k, v]
        e.append(default if default is not None else values[0])
        return e
    e = ["step", expr, default if default is not None else values[0]]
    for i, (k, v) in enumerate(zip(keys, values)):
        if i == 0:
            e[2] = v  # everything below the second break uses the first class
            continue
        e += [k, v]
    return e


def layer_style(renderer, geometry, opacity=1.0, labels=None, warn=lambda m: None):
    """Main entry point. geometry: 'point' | 'line' | 'polygon'."""
    renderer = renderer or {"type": "simple", "symbol": None}
    t = renderer.get("type")
    fields = set()
    images = {}
    legend = []

    if t == "heatmap":
        stops = renderer.get("colorStops") or []
        ramp = ["interpolate", ["linear"], ["heatmap-density"]]
        for s in stops:
            ramp += [s.get("ratio", 0), css(s.get("color"))]
        lay = {"type": "heatmap", "paint": {"heatmap-radius": (renderer.get("radius") or 10) * PT * 1.5, "heatmap-opacity": opacity}}
        if len(ramp) > 5:
            lay["paint"]["heatmap-color"] = ramp
        if renderer.get("field"):
            fields.add(renderer["field"])
            lay["paint"]["heatmap-weight"] = ["to-number", ["get", renderer["field"]], 1]
        legend.append({"shape": "ramp", "colors": [css(s.get("color")) for s in stops], "min": "", "max": ""})
        return {"kind": "heatmap", "layers": [lay], "images": {}, "legend": legend, "fields": sorted(fields)}

    if t not in ("simple", "uniqueValue", "classBreaks"):
        warn(f"renderer {t} drawn as a simple renderer")
    cls = _classes(renderer, warn) if t in ("uniqueValue", "classBreaks") else None
    if cls and not cls[2]:  # no classes: everything uses the default symbol
        cls = None
    if cls:
        expr, kind, classes, (def_sym, def_label) = cls
        fields |= set(_fields_in(expr))
        syms = [norm_symbol(c[2], warn) for c in classes]
        keys = [c[0] for c in classes]
        dsym = norm_symbol(def_sym, warn) if def_sym else None
        for (k, lab, _), s in zip(classes, syms):
            legend.append(_legend_item(lab, s, geometry))
        if dsym:
            legend.append(_legend_item(def_label or "Other", dsym, geometry))
    else:
        sym = renderer.get("symbol") or (renderer.get("defaultSymbol"))
        s = norm_symbol(sym, warn) if sym else _default_sym(geometry)
        classes, syms, keys, kind, expr, dsym = [None], [s], [None], None, None, None
        legend.append(_legend_item(renderer.get("label") or renderer.get("defaultLabel") or "", s, geometry))

    vv = _visual_variables(renderer)

    def prop(name, fallback):
        vals = [s[name] if s[name] is not None else fallback for s in syms]
        if kind is None:
            return vals[0]
        if dsym:
            dv = dsym[name] if dsym[name] is not None else fallback
        elif kind == "match":  # features without a class are not drawn, as in ArcGIS
            dv = "rgba(0,0,0,0)" if name in ("fill", "stroke") else 0
        else:
            dv = None
        return _by_class(expr, kind, keys, vals, dv)

    if "color" in vv:
        ci = vv["color"]
        fields.add(ci["field"])
        ramp = ["interpolate", ["linear"], ["to-number", ["get", ci["field"]]]]
        if ci.get("normalizationField"):
            fields.add(ci["normalizationField"])
            ramp[2] = ["/", ["to-number", ["get", ci["field"]]], ["max", ["to-number", ["get", ci["normalizationField"]]], 1e-12]]
        last = None
        for s in ci["stops"]:
            if last is not None and s["value"] <= last:
                continue
            ramp += [s["value"], css(s["color"])]
            last = s["value"]
        color_ramp = ramp if len(ramp) > 5 else css(ci["stops"][0]["color"])
        legend = [{"shape": "ramp", "colors": [css(s["color"]) for s in ci["stops"]],
                   "min": ci["stops"][0].get("label") or _fmt(ci["stops"][0]["value"]),
                   "max": ci["stops"][-1].get("label") or _fmt(ci["stops"][-1]["value"])}]
    else:
        color_ramp = None
    size_expr = None
    if "size" in vv and geometry != "polygon":
        si = vv["size"]
        fields.add(si["field"])
        mn, mx = si.get("minSize", 4), si.get("maxSize", 24)
        mn = mn if isinstance(mn, (int, float)) else 4
        mx = mx if isinstance(mx, (int, float)) else 24
        size_expr = ["interpolate", ["linear"], ["to-number", ["get", si["field"]]],
                     si["minDataValue"], mn * PT, si["maxDataValue"], mx * PT]

    out_layers = []
    if geometry == "polygon":
        fill = color_ramp or prop("fill", "rgba(0,0,0,0)")
        out_layers.append({"type": "fill", "paint": {"fill-color": fill, "fill-opacity": opacity, "fill-antialias": True}})
        width = prop("width", 0)
        if width != 0:
            line = {"type": "line", "paint": {"line-color": prop("stroke", "rgba(0,0,0,0)"), "line-width": width, "line-opacity": opacity},
                    "layout": {"line-join": "round"}}
            out_layers.append(line)
        kind_name = "fill"
    elif geometry == "line":
        line = {"type": "line", "paint": {"line-color": color_ramp or prop("stroke", css(DEFAULT_LINE)),
                                          "line-width": size_expr or prop("width", 1.3), "line-opacity": opacity},
                "layout": {"line-cap": "round", "line-join": "round"}}
        dashes = [s["dash"] for s in syms if s["dash"]]
        if dashes and len(set(map(tuple, dashes))) == 1 and len(dashes) == len(syms):
            line["paint"]["line-dasharray"] = dashes[0]
        out_layers.append(line)
        kind_name = "line"
    else:
        icons = [s["icon"] for s in syms]
        if any(icons) and not color_ramp:
            names = []
            for i, (s, k) in enumerate(zip(syms, keys)):
                name = f"img{i}"
                if s["icon"]:
                    images[name] = s["icon"]
                names.append(name if s["icon"] else "")
            img = _by_class(expr, kind, keys, names, "") if kind else names[0]
            sizes = [max(s["size"], 1) / 64 for s in syms]  # images are rasterised at 64 px by the viewer
            out_layers.append({"type": "symbol", "layout": {"icon-image": img, "icon-size": _by_class(expr, kind, keys, sizes, sizes[0]) if kind else sizes[0],
                                                            "icon-allow-overlap": True, "icon-ignore-placement": True},
                               "paint": {"icon-opacity": opacity}})
            kind_name = "icon"
        else:
            radius = size_expr if size_expr else _half(prop("size", 8))
            out_layers.append({"type": "circle", "paint": {
                "circle-color": color_ramp or prop("fill", css(DEFAULT_FILL)), "circle-radius": radius,
                "circle-stroke-color": prop("stroke", "rgba(0,0,0,0)"), "circle-stroke-width": prop("width", 0),
                "circle-opacity": opacity, "circle-stroke-opacity": opacity}})
            kind_name = "circle"

    if labels:
        lab = label_layer(labels, geometry, warn)
        if lab:
            out_layers.append(lab["layer"])
            fields |= set(lab["fields"])
    return {"kind": kind_name, "layers": out_layers, "images": images, "legend": legend, "fields": sorted(fields)}


def _half(v):
    if isinstance(v, (int, float)):
        return v / 2
    if isinstance(v, list) and v and v[0] in ("match", "step"):
        start = 3 if v[0] == "match" else 2
        out = list(v)
        if v[0] == "match":
            for i in range(start, len(v) - 1, 2):
                out[i] = _half(v[i])
            out[-1] = _half(v[-1])
        else:
            out[2] = _half(v[2])
            for i in range(4, len(v), 2):
                out[i] = _half(v[i])
        return out
    return v


def _default_sym(geometry):
    if geometry == "polygon":
        return {"fill": css(DEFAULT_FILL, 0.7), "stroke": "rgba(255,255,255,0.9)", "width": 0.8, "size": 0, "dash": None, "icon": None, "shape": "circle"}
    if geometry == "line":
        return {"fill": None, "stroke": css(DEFAULT_LINE), "width": 2, "size": 0, "dash": None, "icon": None, "shape": "circle"}
    return {"fill": css(DEFAULT_FILL), "stroke": "rgba(255,255,255,1)", "width": 1, "size": 8, "dash": None, "icon": None, "shape": "circle"}


def _legend_item(label, s, geometry):
    shape = "icon" if s["icon"] else {"polygon": "fill", "line": "line"}.get(geometry, "dot")
    item = {"label": label or "", "shape": shape, "fill": s["fill"], "stroke": s["stroke"], "width": round(s["width"] or 0, 2)}
    if s["icon"]:
        item["icon"] = s["icon"]
    return item


def _fields_in(expr):
    if isinstance(expr, list):
        if len(expr) == 2 and expr[0] == "get" and isinstance(expr[1], str):
            yield expr[1]
        for x in expr:
            yield from _fields_in(x)


# ---------------------------------------------------------------------------------------------------- labels
def label_layer(labeling_info, geometry, warn=lambda m: None):
    """First label class only; text from '[FIELD]' or '$feature.FIELD' expressions."""
    for li in labeling_info or []:
        expr = (li.get("labelExpressionInfo") or {}).get("expression") or li.get("labelExpression") or ""
        parts = re.findall(r"\$feature\.(\w+)|\$feature\[\s*['\"]([^'\"]+)['\"]\s*\]|\[(\w+)\]", expr)
        fields = [a or b or c for a, b, c in parts]
        if not fields:
            if expr:
                warn("label expression not supported")
            continue
        text = ["to-string", ["get", fields[0]]] if len(fields) == 1 else ["concat"] + sum(([["to-string", ["get", f]], " "] for f in fields), [])[:-1]
        sym = li.get("symbol") or {}
        color, size, halo, hw = "#222", 12, "rgba(255,255,255,0.9)", 1.2
        if sym.get("type") == "esriTS":
            color = css(sym.get("color") or [34, 34, 34, 255])
            size = ((sym.get("font") or {}).get("size") or 9) * PT
            if sym.get("haloColor") is not None:
                halo, hw = css(sym["haloColor"]), (sym.get("haloSize") or 1) * PT
        elif sym.get("type") == "CIMSymbolReference":
            ts = sym.get("symbol") or {}
            size = (ts.get("height") or 9) * PT
            sl = ((ts.get("symbol") or {}).get("symbolLayers") or [])
            if sl:
                color = css(sl[0].get("color"))
        layer = {"type": "symbol", "label": True,
                 "layout": {"text-field": text, "text-size": round(size, 1), "text-font": ["Noto Sans Regular"],
                            "text-max-width": 8, "text-optional": True},
                 "paint": {"text-color": color, "text-halo-color": halo, "text-halo-width": hw}}
        if geometry == "line":
            layer["layout"]["symbol-placement"] = "line"
        elif geometry == "point":
            layer["layout"]["text-offset"] = [0, 1.1]
            layer["layout"]["text-anchor"] = "top"
        sc = scale_range(li.get("minScale"), li.get("maxScale"))
        layer.update(sc)
        return {"layer": layer, "fields": fields}
    return None


# ---------------------------------------------------------------------------------------------------- popups
def popup_def(popup_info, fields_meta=None):
    """Keep the visible popup fields with their aliases and number formatting."""
    if not popup_info:
        return None
    aliases = {f["name"]: f.get("alias") or f["name"] for f in fields_meta or []}
    out = {"title": popup_info.get("title") or "", "fields": []}
    for fi in popup_info.get("fieldInfos") or []:
        if not fi.get("visible"):
            continue
        name = fi.get("fieldName", "")
        if name.startswith(("expression/", "relationships/")):
            continue
        f = {"name": name, "label": fi.get("label") or aliases.get(name, name)}
        fmt = fi.get("format") or {}
        if fmt.get("places") is not None:
            f["digits"] = fmt["places"]
        if fmt.get("dateFormat"):
            f["date"] = True
        out["fields"].append(f)
    desc = popup_info.get("description")
    if desc and not out["fields"]:
        out["html"] = desc
    for el in popup_info.get("popupElements") or []:
        if el.get("type") == "text" and el.get("text") and not out["fields"]:
            out["html"] = el["text"]
    return out


def popup_fields(p):
    if not p:
        return []
    names = [f["name"] for f in p["fields"]]
    for src in (p.get("title", ""), p.get("html", "")):
        names += re.findall(r"\{([^}{:]+)\}", src or "")
    return names


# ---------------------------------------------------------------------------------------------------- scale
WORLD_SCALE = 591657527.591555  # scale of zoom 0 at 96 dpi


def scale_to_zoom(scale):
    return max(0.0, min(24.0, math.log2(WORLD_SCALE / scale)))


def scale_range(min_scale, max_scale):
    """ArcGIS minScale (most zoomed out) / maxScale (most zoomed in) -> MapLibre minzoom / maxzoom."""
    out = {}
    if min_scale:
        out["minzoom"] = round(scale_to_zoom(min_scale), 2)
    if max_scale:
        out["maxzoom"] = round(scale_to_zoom(max_scale), 2)
    return out
