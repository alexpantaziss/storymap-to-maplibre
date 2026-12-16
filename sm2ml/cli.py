"""Command line interface: ``sm2ml convert``, ``sm2ml build``, ``sm2ml serve``."""
import argparse
import os
import sys

from . import __version__
from .arcgis import ITEM_ID, ArcGISError
from .story import StoryConverter, copy_viewer, load_index
from .webmap import BASEMAPS


def _converter(a):
    return StoryConverter(a.site, token=os.environ.get("ARCGIS_TOKEN") or a.token,
                          username=os.environ.get("ARCGIS_USERNAME"), password=os.environ.get("ARCGIS_PASSWORD"),
                          all_fields=a.all_fields, basemap=a.basemap, draft=a.draft, snapshot=not a.live_rasters, max_offset=a.max_offset)


def cmd_convert(a):
    conv = _converter(a)
    failed = 0
    for url in a.stories:
        try:
            conv.convert(url, slug=a.slug if len(a.stories) == 1 else None, force=a.force)
        except ArcGISError as e:
            failed += 1
            print(f"ERROR {url}: {e}", file=sys.stderr)
    return 1 if failed else 0


def cmd_config(a):
    """Convert every story listed in a config file (one URL or item id per line, # for comments)."""
    stories = []
    with open(a.config, encoding="utf8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if line:
                stories.append(line)
    def item_id(s):
        m = ITEM_ID.search(s)
        return m.group(1).lower() if m else None

    have = {item_id(c.get("source", "")) for c in load_index(a.site)} - {None}
    todo = [s for s in stories if a.force or item_id(s) is None or item_id(s) not in have]
    print(f"{len(stories)} stories in {a.config}, {len(todo)} to convert")
    a.stories, a.slug = todo, None
    return cmd_convert(a) if todo else 0


def cmd_update_viewer(a):
    copy_viewer(a.site, force=True)
    print(f"viewer files refreshed in {a.site}")
    return 0


def cmd_serve(a):
    import functools
    import http.server
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=a.site)
    print(f"http://localhost:{a.port}/")
    http.server.ThreadingHTTPServer(("", a.port), handler).serve_forever()


def main(argv=None):
    p = argparse.ArgumentParser(prog="sm2ml", description="Convert ArcGIS StoryMaps stories into a static MapLibre GL site.")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--site", default="site", help="output folder of the static site (default: site)")
        sp.add_argument("--token", help="ArcGIS token for private stories (or set ARCGIS_TOKEN / ARCGIS_USERNAME + ARCGIS_PASSWORD)")
        sp.add_argument("--basemap", choices=sorted(BASEMAPS), help="use this basemap instead of the one in each web map")
        sp.add_argument("--all-fields", action="store_true", help="keep every attribute (default: only the fields used by symbols, labels and popups)")
        sp.add_argument("--max-offset", type=float, default=0.00002,
                        help="simplify lines and polygons by this many degrees (default 0.00002, about 2 m; 0 keeps every vertex)")
        sp.add_argument("--live-rasters", action="store_true", help="keep image and map services linked to their server instead of saving a copy")
        sp.add_argument("--draft", action="store_true", help="convert the latest draft instead of the published story")
        sp.add_argument("--force", action="store_true", help="convert again stories and web maps already in the site (overwrites edits)")

    c = sub.add_parser("convert", help="convert one or more stories (URL, arcg.is link or item id)")
    c.add_argument("stories", nargs="+")
    c.add_argument("--slug", help="page name for the story (default: from its title)")
    common(c)
    c.set_defaults(fn=cmd_convert)

    b = sub.add_parser("build", help="convert the stories listed in a text file that are not yet in the site")
    b.add_argument("--config", default="stories.txt")
    common(b)
    b.set_defaults(fn=cmd_config)

    u = sub.add_parser("update-viewer", help="refresh the viewer and editor files of an existing site")
    u.add_argument("--site", default="site")
    u.set_defaults(fn=cmd_update_viewer)

    s = sub.add_parser("serve", help="preview the site locally")
    s.add_argument("--site", default="site")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=cmd_serve)

    a = p.parse_args(argv)
    sys.exit(a.fn(a) or 0)


if __name__ == "__main__":
    main()
