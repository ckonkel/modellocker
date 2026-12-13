"""Render the poster pages to 2160x2700 PNGs (social: 1280x640). Usage: python render.py <dir> poster fit social

<dir> holds the .html pages, the Inter fonts, logo.svg and the screenshots they show (make-media.sh copies them in).
"""
import functools
import http.server
import sys
import threading

from playwright.sync_api import sync_playwright

d, names = sys.argv[1], sys.argv[2:]
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=d)
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 8999), handler)
threading.Thread(target=srv.serve_forever, daemon=True).start()
with sync_playwright() as p:
    b = p.chromium.launch()
    for name in names:
        w, h, scale = {"social": (1280, 640, 1)}.get(name, (1080, 1350, 2))   # social: the GitHub preview, 1280x640
        pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale)
        pg.goto(f"http://127.0.0.1:8999/{name}.html", wait_until="networkidle")
        pg.evaluate("Promise.all([document.fonts.ready, ...[...document.images].map(i => i.decode().catch(() => 0))])")
        pg.wait_for_timeout(300)
        pg.screenshot(path=f"{d}/{name}.png")
        print("rendered", name)
    b.close()
srv.shutdown()
