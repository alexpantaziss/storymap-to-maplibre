"""Download an ArcGIS StoryMaps story with its media and web maps, and add it to a static site."""
import datetime
import hashlib
import io
import json
import os
import re
import shutil
import unicodedata
from importlib import resources

from .arcgis import ArcGISError, Client, parse_story_url
from .webmap import WebMapConverter

GREEK = dict(zip("αβγδεζηθικλμνξοπρσςτυφχψω", ["a", "v", "g", "d", "e", "z", "i", "th", "i", "k", "l", "m", "n", "x", "o", "p",
                                                  "r", "s", "s", "t", "y", "f", "ch", "ps", "o"]))
VIEWER_FILES = ["story.js", "story.css", "editor.js", "editor.css", "i18n.js"]


class Report:
    def __init__(self, log=print):
        self.log = log
        self.warnings, self.layers, self.remotes, self.media, self.missing_media = [], [], [], 0, []

    def warn(self, msg):
        if msg not in self.warnings:
            self.warnings.append(msg)
            self.log("  ! " + msg)

    def layer(self, title, n, size):
        self.layers.append((title, n, size))
        self.log(f"  layer {title}: {n} features, {size // 1024} KB")

    def remote(self, title, url):
        self.remotes.append((title, url))

    def markdown(self, title, slug, source):
        out = [f"# Conversion report: {title}", "", f"- Source: {source}", f"- Page: `{slug}.html`",
               f"- Converted: {datetime.datetime.now(datetime.timezone.utc):%Y-%m-%d %H:%M} UTC", f"- Media files: {self.media}", ""]
        if self.layers:
            out += ["## Map layers saved with the site", "", "| Layer | Features | Size |", "|---|---:|---:|"]
            out += [f"| {t} | {n} | {s // 1024} KB |" for t, n, s in self.layers] + [""]
        if self.remotes:
            out += ["## Layers still loaded from their original server", "",
                    "These are tiled or image services. They keep working only while the original service is online.", ""]
            out += [f"- {t}: `{u}`" for t, u in self.remotes] + [""]
        if self.missing_media:
            out += ["## Media that could not be downloaded", ""] + [f"- `{m}`" for m in self.missing_media] + [""]
        out += ["## Things to check", ""] + ([f"- {w}" for w in self.warnings] or ["- Nothing: everything was converted."]) + [""]
        return "\n".join(out)


def slugify(text, fallback):
    t = unicodedata.normalize("NFKD", (text or "").lower())
    t = "".join(c for c in t if not unicodedata.combining(c))
    t = "".join(GREEK.get(c, c) for c in t)
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:60].strip("-") or fallback


def strip_html(s):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s or "")).strip()


def copy_viewer(site, force=True):
    """Copy the viewer, editor and page templates into the site."""
    pkg = resources.files("sm2ml") / "viewer"
    os.makedirs(os.path.join(site, "assets"), exist_ok=True)
    for name in VIEWER_FILES:
        with (pkg / name).open("rb") as src, open(os.path.join(site, "assets", name), "wb") as dst:
            shutil.copyfileobj(src, dst)
    for name in ("index.html", "editor.html", "story.html"):
        dst = os.path.join(site, name)
        if force or not os.path.exists(dst):
            with (pkg / name).open("rb") as src, open(dst, "wb") as out:
                shutil.copyfileobj(src, out)
    open(os.path.join(site, ".nojekyll"), "a").close()
    write_site_config(site)


def write_site_config(site):
    """data/site.json: site title and, on GitHub, where the editor saves."""
    p = os.path.join(site, "data", "site.json")
    cfg = {}
    if os.path.exists(p):
        with open(p, encoding="utf8") as f:
            cfg = json.load(f)
    cfg.setdefault("title", "Stories")
    repo = os.environ.get("GITHUB_REPOSITORY")
    if repo and "/" in repo:
        owner, name = repo.split("/", 1)
        base = os.path.relpath(os.path.abspath(site), os.environ.get("GITHUB_WORKSPACE", os.getcwd())).replace(os.sep, "/")
        cfg["github"] = {"owner": owner, "repo": name, "branch": os.environ.get("GITHUB_REF_NAME") or "main",
                         "base": "" if base == "." else base}
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=1)


def update_maps_index(site):
    d = os.path.join(site, "data", "maps")
    out = []
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if name.endswith(".json") and name != "index.json":
            with open(os.path.join(d, name), encoding="utf8") as f:
                m = json.load(f)
            out.append({"id": m["id"], "title": m.get("title") or m["id"]})
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "index.json"), "w", encoding="utf8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)


def story_page(site, slug, title, lang):
    pkg = resources.files("sm2ml") / "viewer"
    tpl = (pkg / "story.html").read_text(encoding="utf8")
    html = tpl.replace('<html lang="en">', f'<html lang="{lang}">').replace("<title>Story</title>", f"<title>{_esc(title)}</title>")
    html = html.replace("<body>", f'<body data-story="{slug}">', 1)
    with open(os.path.join(site, f"{slug}.html"), "w", encoding="utf8") as f:
        f.write(html)


def _esc(s):
    return (s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def load_index(site):
    p = os.path.join(site, "data", "index.json")
    if os.path.exists(p):
        with open(p, encoding="utf8") as f:
            return json.load(f)
    return []


def save_index(site, index):
    os.makedirs(os.path.join(site, "data"), exist_ok=True)
    with open(os.path.join(site, "data", "index.json"), "w", encoding="utf8") as f:
        json.dump(index, f, ensure_ascii=False, indent=1)


class StoryConverter:
    def __init__(self, site, token=None, username=None, password=None, log=print, all_fields=False, basemap=None,
                 max_image=2400, draft=False, snapshot=True, max_offset=0.00002):
        self.site, self.token, self.username, self.password, self.log = site, token, username, password, log
        self.all_fields, self.basemap, self.max_image, self.draft, self.snapshot = all_fields, basemap, max_image, draft, snapshot
        self.max_offset = max_offset

    # ------------------------------------------------------------------ public
    def convert(self, url, slug=None, force=False, summary=None):
        portal, item_id = parse_story_url(url)
        self.c = Client(portal, self.token, self.username, self.password, log=self.log)
        rep = Report(self.log)
        item = self.c.item(item_id)
        if item.get("type") != "StoryMap":
            if "Story Map" in (item.get("typeKeywords") or []):
                raise ArcGISError("this is a classic Esri Story Map (Cascade, Journal, Tour...): only ArcGIS StoryMaps stories are supported")
            raise ArcGISError(f"{item_id} is a {item.get('type')}, not an ArcGIS StoryMaps story")
        story = self._story_json(item_id)
        title = strip_html(item.get("title")) or item_id
        slug = slug or slugify(title, item_id[:8])
        index = load_index(self.site)
        if not force and any(c["slug"] == slug for c in index):
            raise ArcGISError(f"'{slug}' is already in the site. Use --force to convert it again (this overwrites edits).")
        self.log(f"Converting “{title}” ({item_id}) -> {slug}")
        self.slug = slug
        copy_viewer(self.site, force=False)

        self._media(item_id, story, rep)
        self._charts(item_id, story, rep)
        self._webmaps(story, rep, force)
        self._unsupported(story, rep)

        root = story["nodes"][story["root"]]
        cfg = root.get("config") or {}
        lang = (cfg.get("storyLocale") or item.get("culture") or "en")[:2].lower()
        cover = next((n for n in story["nodes"].values() if n.get("type") == "storycover"), {"data": {}})
        theme = next((r["data"] for r in story["resources"].values() if r.get("type") == "story-theme"), {})
        out = {"slug": slug, "lang": lang, "root": story["root"], "nodes": story["nodes"], "resources": story["resources"],
               "actions": story.get("actions", []),
               "source": {"itemId": item_id, "portal": portal, "url": f"{portal}/apps/storymaps/stories/{item_id}" if "www.arcgis.com" not in portal else f"https://storymaps.arcgis.com/stories/{item_id}",
                          "title": title, "owner": item.get("owner"), "converted": datetime.date.today().isoformat(),
                          "theme": theme.get("themeId", "summit")}}
        os.makedirs(os.path.join(self.site, "data", "stories"), exist_ok=True)
        with open(os.path.join(self.site, "data", "stories", f"{slug}.json"), "w", encoding="utf8") as f:
            json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
        story_page(self.site, slug, title, lang)

        meta = (root.get("data") or {}).get("metaSettings") or {}
        img = self._src(story, meta.get("imageResourceId")) or self._cover_image(story, cover)
        card = {"slug": slug, "title": title, "summary": summary or strip_html(meta.get("description") or cover["data"].get("summary") or item.get("snippet")),
                "byline": strip_html(cover["data"].get("byline")), "lang": lang, "image": img, "source": out["source"]["url"]}
        index = [c for c in index if c["slug"] != slug] + [card]
        save_index(self.site, index)

        os.makedirs(os.path.join(self.site, "reports"), exist_ok=True)
        md = rep.markdown(title, slug, out["source"]["url"])
        with open(os.path.join(self.site, "reports", f"{slug}.md"), "w", encoding="utf8") as f:
            f.write(md)
        self.log(f"Done: {slug}.html ({self.c.requests} requests, {len(rep.warnings)} things to check)")
        return slug, rep

    # ------------------------------------------------------------------ story json
    def _story_json(self, item_id):
        data = None if self.draft else self.c.item_data(item_id)
        if not (isinstance(data, dict) and data.get("nodes") and data.get("root")):
            names = [r["resource"] for r in self.c.resources(item_id)]
            drafts = sorted(n for n in names if re.fullmatch(r"draft(_\d+)?\.json", n))
            pick = "published_data.json" if "published_data.json" in names and not self.draft else (drafts[-1] if drafts else None)
            if not pick:
                raise ArcGISError("the story has no published or draft content that can be read")
            data = json.loads(self.c.resource(item_id, pick))
            self.log(f"  using {pick}")
        return data

    # ------------------------------------------------------------------ media
    def _media(self, item_id, story, rep):
        mdir = os.path.join(self.site, "media", self.slug)
        os.makedirs(mdir, exist_ok=True)
        for rid, r in story["resources"].items():
            d = r.get("data") or {}
            if r.get("type") not in ("image", "video", "audio"):
                continue
            name, blob = None, None
            try:
                if d.get("provider") == "item-resource" and d.get("resourceId"):
                    name = d["resourceId"]
                    blob = self.c.resource(item_id, name)
                elif d.get("provider") == "uri" and d.get("src"):
                    if d["src"].startswith("data:"):
                        continue
                    ext = os.path.splitext(d["src"].split("?")[0])[1][:5] or ".jpg"
                    name = hashlib.sha1(d["src"].encode()).hexdigest()[:16] + ext
                    blob = self.c.download(d["src"])
            except ArcGISError as e:
                rep.missing_media.append(f"{name or rid}: {e}")
                rep.warn(f"media {name or rid} could not be downloaded")
                continue
            if not name or blob is None:
                continue
            name = re.sub(r"[^A-Za-z0-9._-]", "_", name)
            blob = self._shrink(name, blob)
            with open(os.path.join(mdir, name), "wb") as f:
                f.write(blob)
            d["src"] = f"media/{self.slug}/{name}"
            d["provider"] = "local"
            rep.media += 1

    def _shrink(self, name, blob):
        if not self.max_image or not name.lower().endswith((".jpg", ".jpeg", ".png", ".webp")) or len(blob) < 600_000:
            return blob
        try:
            from PIL import Image
            im = Image.open(io.BytesIO(blob))
            if max(im.size) <= self.max_image:
                return blob
            im.thumbnail((self.max_image, self.max_image))
            buf = io.BytesIO()
            if name.lower().endswith((".jpg", ".jpeg")):
                im.convert("RGB").save(buf, "JPEG", quality=84, progressive=True)
            else:
                im.save(buf, im.format or "PNG")
            return buf.getvalue() if buf.tell() < len(blob) else blob
        except Exception:
            return blob

    def _charts(self, item_id, story, rep):
        for n in story["nodes"].values():
            if n.get("type") != "chart":
                continue
            r = story["resources"].get((n.get("data") or {}).get("chart")) or {}
            name = (r.get("data") or {}).get("resourceId")
            if not name:
                rep.warn("a chart has no data and is shown as its title")
                continue
            try:
                j = json.loads(self.c.resource(item_id, name))
            except (ArcGISError, ValueError):
                rep.warn(f"chart {name} could not be downloaded")
                continue
            cfg = j.get("config") if isinstance(j.get("config"), dict) else j.get("chartConfig") or j
            n["data"]["chartConfig"] = cfg
            title = ((cfg.get("title") or {}).get("content") or {}).get("text") if isinstance(cfg, dict) else None
            n["data"]["chartTitle"] = title or j.get("title") or ""
            if not ((cfg.get("iLayer") or {}).get("featureCollection") if isinstance(cfg, dict) else None):
                rep.warn(f"chart “{n['data']['chartTitle']}” reads a live layer: only its title is shown")

    # ------------------------------------------------------------------ maps
    def _webmaps(self, story, rep, force):
        ids = sorted({(r.get("data") or {}).get("itemId") for r in story["resources"].values()
                      if r.get("type") == "webmap" and (r.get("data") or {}).get("itemId")})
        wmc = WebMapConverter(self.c, self.site, rep, all_fields=self.all_fields, basemap=self.basemap, snapshot=self.snapshot,
                              max_offset=self.max_offset)
        for wid in ids:
            path = os.path.join(self.site, "data", "maps", f"{wid}.json")
            if os.path.exists(path) and not force:
                self.log(f"  web map {wid}: already in the site")
                continue
            self.log(f"  web map {wid}")
            try:
                wmc.convert(wid)
            except ArcGISError as e:
                rep.warn(f"web map {wid} could not be converted: {e}")
        update_maps_index(self.site)

    def _unsupported(self, story, rep):
        known = {"story", "storycover", "navigation", "text", "image", "video", "audio", "embed", "webmap", "swipe", "immersive",
                 "immersive-slide", "immersive-narrative-panel", "gallery", "timeline", "timeline-event", "separator", "credits",
                 "attribution", "table", "chart", "button", "action-button", "code", "briefing-slide"}
        for n in story["nodes"].values():
            t = n.get("type")
            if t in ("tour", "tour-map"):
                if t == "tour":
                    rep.warn("guided map tours are not supported yet and are skipped")
            elif t not in known:
                rep.warn(f"block type “{t}” is not supported yet and is skipped")
            if t == "embed" and (n.get("data") or {}).get("url", "").find("arcgis.com") >= 0:
                rep.warn(f"embedded ArcGIS app {n['data']['url']} still points to the original organisation")
        for r in story["resources"].values():
            if r.get("type") == "expressmap":
                rep.warn("express maps are not converted yet (shown empty)")

    @staticmethod
    def _src(story, rid):
        r = story["resources"].get(rid or "") or {}
        return (r.get("data") or {}).get("src") if (r.get("data") or {}).get("provider") == "local" else None

    def _cover_image(self, story, cover):
        for cid in cover.get("children", []):
            d = (story["nodes"].get(cid) or {}).get("data") or {}
            for k in ("image", "thumbnail"):
                s = self._src(story, d.get(k))
                if s:
                    return s
        return None
