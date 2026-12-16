"""Screenshots of a converted site, for the temporary live test (not part of the package)."""
import asyncio, functools, http.server, sys, threading, json
from playwright.async_api import async_playwright
site = sys.argv[1]
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8123), functools.partial(http.server.SimpleHTTPRequestHandler, directory=site))
threading.Thread(target=srv.serve_forever, daemon=True).start()
index = json.load(open(f"{site}/data/index.json"))
async def main():
    async with async_playwright() as p:
        b = await p.chromium.launch(args=["--use-gl=swiftshader", "--enable-webgl", "--ignore-gpu-blocklist"])
        log = []
        for c in index:
            pg = await b.new_page(viewport={"width": 1400, "height": 850})
            pg.on("console", lambda m: log.append(f"{c['slug']} {m.type}: {m.text[:200]}") if m.type in ("error", "warning") else None)
            pg.on("pageerror", lambda e: log.append(f"{c['slug']} pageerror: {str(e)[:300]}"))
            await pg.goto(f"http://127.0.0.1:8123/{c['slug']}.html"); await pg.wait_for_timeout(4000)
            await pg.screenshot(path=f"live-results/{c['slug']}_0.png")
            shots = ["document.querySelector('.map-block') && document.querySelector('.map-block').scrollIntoView({block:'center'})",
                     "document.querySelectorAll('.sc-step')[1] && document.querySelectorAll('.sc-step')[1].scrollIntoView()",
                     "document.querySelectorAll('.sc-step')[4] && document.querySelectorAll('.sc-step')[4].scrollIntoView()",
                     "document.querySelector('.swipe') && document.querySelector('.swipe').scrollIntoView({block:'center'})"]
            for i, js in enumerate(shots, 1):
                await pg.evaluate(js); await pg.wait_for_timeout(9000)
                await pg.screenshot(path=f"live-results/{c['slug']}_{i}.png")
            await pg.close()
        open("live-results/console.txt", "w").write("\n".join(log))
        await b.close()
asyncio.run(main())
