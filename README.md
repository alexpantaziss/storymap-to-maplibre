# storymap-to-maplibre

Convert **ArcGIS StoryMaps** stories into static websites that use **MapLibre GL**, so you can host them yourself, for free, on GitHub Pages or any web server.

Your text, images, videos, charts and maps are downloaded once. After that the story no longer depends on an ArcGIS Online or ArcGIS Enterprise account: it keeps working when a licence ends, an organisation is closed (a university account after graduation, for example) or the content has to be removed to free storage.

- **No code to write.** Use this repository as a template, paste the link of a story and GitHub does the rest.
- **No AI and no paid services.** The conversion is plain, repeatable code. Public stories need no account at all.
- **Read only.** The tool only downloads. Nothing in the original ArcGIS organisation is changed.
- **Editable afterwards.** A browser editor (`editor.html`) lets you change text, images, map layers and views, and saves straight to GitHub.

> This is an independent open-source project. It is not affiliated with or endorsed by Esri. ArcGIS and ArcGIS StoryMaps are trademarks of Esri.

## Quick start (GitHub, no installation)

1. Click **Use this template** > **Create a new repository** (public, if you use a free GitHub account and want GitHub Pages).
2. In the new repository open **Settings > Pages** and set **Source** to **GitHub Actions**. You do this once.
3. Open **Actions > Convert stories > Run workflow**, paste the link of your story (for example `https://storymaps.arcgis.com/stories/0123456789abcdef0123456789abcdef`) and press **Run workflow**.
4. After a minute or two your story is online at `https://<your-user>.github.io/<repository>/`. The job summary shows a short conversion report.

To convert several stories, list them in [`stories.txt`](stories.txt), one per line, and save the file: the workflow converts every story that is not in the site yet.

### Private stories

Public stories need nothing else. For a story that is shared only with your organisation, add **repository secrets** (Settings > Secrets and variables > Actions):

| Secret | Value |
|---|---|
| `ARCGIS_TOKEN` | a token from your ArcGIS organisation, **or** |
| `ARCGIS_USERNAME` and `ARCGIS_PASSWORD` | an ArcGIS built-in account (not a single sign-on account) |

The credentials are used only to read the story, its web maps and their layers. Reading content from ArcGIS Online does not use credits.

> Convert your stories **before** the account or the organisation is closed: the tool needs access to the original content at the time of the conversion.

## Use it on your computer

```bash
pip install git+https://github.com/alexpantaziss/storymap-to-maplibre
sm2ml convert https://storymaps.arcgis.com/stories/<item id> --site site
sm2ml serve --site site        # preview at http://localhost:8000
```

Copy the `site` folder to any static host (GitHub Pages, Netlify, a university web server, a USB stick with a local server).

| Command | What it does |
|---|---|
| `sm2ml convert <links or ids>` | converts one or more stories into the site |
| `sm2ml build --config stories.txt` | converts the stories of a list that are not in the site yet |
| `sm2ml update-viewer` | updates the viewer and editor files of an existing site |
| `sm2ml serve` | previews the site locally |

Useful options: `--token` (or the `ARCGIS_TOKEN` variable) for private stories, `--basemap light-gray|dark-gray|imagery|hybrid|streets|topographic|oceans|terrain|osm|none` to choose another basemap, `--all-fields` to keep every attribute, `--max-offset` to simplify shapes more (default 0.00002 degrees, about 2 m) when a layer is very large, `--live-rasters` to keep image services linked instead of saving a copy, `--draft` to convert the latest draft, `--force` to convert again.

## What is converted

| ArcGIS StoryMaps | In the converted site |
|---|---|
| Cover, navigation, text, headings, lists, quotes, buttons, separators | yes |
| Images, galleries, videos, timelines, tables, embeds, credits | yes (media are downloaded) |
| Web maps: feature layers, feature collections, CSV and GeoJSON layers | yes: the features are saved as GeoJSON |
| Simple, unique values and class breaks renderers, colour and size variables, heat maps, labels, popups | yes, translated to MapLibre styles |
| Map actions in the text, swipe, sidecar (docked, floating, slideshow) | yes |
| Charts with their own data | yes (Chart.js) |
| Map and image services | a copy of the image over the map extent is saved (or kept linked with `--live-rasters`) |
| Tiled map services, WMS, web tiled layers | kept linked to the original server |
| Basemaps | an equivalent public Esri raster basemap (or `--basemap`) |
| Story themes | Summit, Obsidian (dark) and close equivalents of the other themes |
| Express maps, 3D scenes, vector tile layers, Arcade expressions | not yet: listed in the conversion report |
| Collections, briefings and classic Esri Story Maps (Cascade, Journal, Tour) | not supported |

Each conversion writes a report in `site/reports/<story>.md` with every layer, its size, what is still linked to an external server and what to check by hand.

### Privacy

By default only the attributes that a map really uses (symbols, labels, popup fields) are saved. Fields that were hidden in popups, such as names or identifiers, are **not** copied to the public site. Use `--all-fields` only if you want everything.

## The browser editor

Open `editor.html` on your site. You can:

- edit the text of every block with simple formatting and links,
- replace images (large photos are resized in the browser),
- choose the web map and the visible layers of each map, and set the view on a small map,
- add, move and delete blocks and sidecar slides, or start a new story.

**Save to GitHub** needs a fine-grained personal access token with *Contents: Read and write* on the repository. The token stays in your browser. The change is online in 1-2 minutes. Drafts are kept in the browser until you save.

## How it works

```
ArcGIS REST API (read only)            static site (site/)
 story JSON, media, charts  ──────►  data/stories/<story>.json, media/<story>/
 web maps                   ──────►  data/maps/<web map>.json  (MapLibre styles, legend, popups)
 feature layers             ──────►  data/layers/*.json         (GeoJSON, WGS84)
 image / map services       ──────►  data/rasters/*.png         (one image over the map extent)
                                      story.js renders everything with MapLibre GL and Chart.js
```

The site is plain HTML, CSS, JavaScript and JSON: no server, database or build step. MapLibre GL, Chart.js and fonts load from public CDNs; basemap tiles come from public Esri services (with attribution).

You can customise `site/data/site.json`:

```json
{ "title": "My stories", "intro": "Short text for the home page", "footer": "HTML shown at the end of every story", "linkOriginal": false }
```

## Development

```bash
pip install -e .[test]
pytest
```

The tests run a complete conversion against a small fake ArcGIS portal (`tests/mock_portal.py`), so they need no network.

## Licence

MIT. See [LICENSE](LICENSE). Map data and media keep the licences and terms of their owners and of the original services. Convert only content that you own or are allowed to republish, and keep the attributions.

---

## Στα ελληνικά

Το **storymap-to-maplibre** μετατρέπει ιστορίες **ArcGIS StoryMaps** σε στατικά websites με **MapLibre GL**, ώστε να τις φιλοξενείς μόνος σου, δωρεάν, π.χ. στο GitHub Pages. Είναι χρήσιμο όταν λήγει μια άδεια ArcGIS ή κλείνει ο λογαριασμός ενός πανεπιστημίου μετά το τέλος των σπουδών.

1. **Use this template** για να φτιάξεις δικό σου αποθετήριο.
2. **Settings > Pages > Source: GitHub Actions** (μία φορά).
3. **Actions > Convert stories > Run workflow** και επικόλληση του συνδέσμου της ιστορίας.

Για ιδιωτικές ιστορίες βάλε `ARCGIS_TOKEN` (ή `ARCGIS_USERNAME` και `ARCGIS_PASSWORD`) στα secrets του αποθετηρίου. Το εργαλείο μόνο διαβάζει, δεν αλλάζει τίποτα στον λογαριασμό ArcGIS και δεν καταναλώνει credits. Κάνε τη μετατροπή **πριν** κλείσει ο λογαριασμός. Μετά μπορείς να αλλάξεις κείμενα, εικόνες και χάρτες από το `editor.html`, που έχει και ελληνικό περιβάλλον.
