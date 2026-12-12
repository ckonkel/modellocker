"""Render demo.html to numbered PNG frames: python render.py <dir with demo.html and fonts> <seconds> <fps>."""
import pathlib
import sys

from playwright.sync_api import sync_playwright

folder, seconds, fps = pathlib.Path(sys.argv[1]), float(sys.argv[2]), int(sys.argv[3])
(folder / "frames").mkdir(exist_ok=True)
with sync_playwright() as p:
    page = p.chromium.launch().new_page(viewport={"width": 960, "height": 540}, device_scale_factor=1)
    page.goto((folder / "demo.html").as_uri())
    page.evaluate("document.fonts.ready")
    for i in range(int(seconds * fps)):
        page.evaluate(f"render({i / fps})")
        page.screenshot(path=str(folder / "frames" / f"{i:04d}.png"))
