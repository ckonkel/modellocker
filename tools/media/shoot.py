"""Every screenshot the README, posters and videos use, from a running ModelLocker with demo data.

    python tools/media/shoot.py http://ml-media-app:8080

Writes docs/library.png and docs/screenshots/*.png (README), and tools/media/work/*.png (inputs for the posters
and the video). Run it through make-media.sh, which starts the app and fills it with demo data first.
"""
import pathlib
import sys

from playwright.sync_api import sync_playwright

base = sys.argv[1].rstrip("/")
repo = pathlib.Path(__file__).resolve().parents[2]
docs, work = repo / "docs", repo / "tools" / "media" / "work"
(docs / "screenshots").mkdir(parents=True, exist_ok=True)
work.mkdir(parents=True, exist_ok=True)
FEATURED, BIG = "Inkling", "Qwen4-35B"     # demo models: no person's photo as the publisher avatar


def model_href(page, needle):
    page.goto(base + "/?view=rows", wait_until="networkidle")
    links = page.eval_on_selector_all("a[href^='/model/']", "els => els.map(e => [e.getAttribute('href'), e.innerText])")
    return next(h for h, t in links if needle in t)


with sync_playwright() as p:
    browser = p.chromium.launch()

    def context(scheme="light", width=1080, height=675, mobile=False, machine="my-pc"):
        opts = dict(viewport={"width": width, "height": height}, device_scale_factor=2, color_scheme=scheme,
                    reduced_motion="reduce")      # no half-finished animations in a still
        if mobile:
            opts.update(is_mobile=True, has_touch=True)
        ctx = browser.new_context(**opts)
        page = ctx.new_page()
        page.goto(f"{base}/machines/use?name={machine}&next=/", wait_until="networkidle")
        return ctx, page

    def shot(out, path, height=675, scheme="light", width=1080, machine="my-pc", clip=None, element=None, mobile=False):
        ctx, page = context(scheme, width, height, mobile, machine)
        page.goto(base + path, wait_until="networkidle")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(300)
        if element:
            panel = page.locator(element[0], has_text=element[1]).first.locator("xpath=..")
            panel.evaluate("el => el.querySelectorAll(':scope > p').forEach(p => p.remove())")   # keep it compact
            panel.screenshot(path=out)
        else:
            page.screenshot(path=out, clip=clip)
        print("saved", pathlib.Path(out).relative_to(repo))
        ctx.close()

    ctx, page = context()
    featured, big = model_href(page, FEATURED), model_href(page, BIG)
    waiting = model_href(page, "gemma-4-12b")                 # has an update waiting
    ctx.close()

    # README
    # 1440 wide so the library shows every column (Format hides below 1200 px, Scores below 1400 px)
    shot(docs / "library.png", "/?view=rows", 810, width=1440)
    shot(docs / "screenshots/library-dark.png", "/?view=rows", 810, scheme="dark", width=1440)
    shot(docs / "screenshots/library-cards.png", "/?view=cards", 810, width=1440)
    shot(docs / "screenshots/model.png", waiting, 760)
    shot(docs / "screenshots/machines.png", "/machines", 900)
    shot(docs / "screenshots/starter.png", "/starter", 760)
    shot(docs / "screenshots/connect.png", "/connect", 675)
    shot(docs / "screenshots/storage.png", "/storage", 675)
    shot(docs / "screenshots/aliases.png", "/aliases", 760)
    shot(docs / "screenshots/jobs.png", "/jobs", 450)
    # Never shoot live search results: they are whatever the Hub is trending that day.
    shot(docs / "screenshots/add.png", "/add", 675)
    shot(docs / "screenshots/harnesses.png", "/connect#harnesses", 760)

    # posters and video
    shot(work / "library.png", "/?view=rows", 810, width=1440)
    shot(work / "starter.png", "/starter", 760)
    shot(work / "mobile.png", "/?view=cards", 844, width=390, mobile=True)
    shot(docs / "screenshots/mobile.png", "/?view=cards", 844, width=390, mobile=True)
    shot(work / "machines-top.png", "/machines", 900, clip={"x": 250, "y": 165, "width": 775, "height": 380})
    for scheme in ("light", "dark"):
        shot(work / f"runs-ws-{scheme}-c.png", big, 900, scheme, machine="workstation", element=("h3", "Runs on"))
    browser.close()
