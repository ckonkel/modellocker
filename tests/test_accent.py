"""Accent colour: a server default (graphite unless changed), per-browser choice, and CSS for every preset."""
import re
from pathlib import Path

import pytest

from modellocker.config import ACCENTS, Settings
from test_network import lib  # noqa: F401  (fixture)
from test_settings import SAME, _form

CSS = (Path(__file__).resolve().parents[1] / "modellocker" / "static" / "style.css").read_text(encoding="utf-8")


def test_default_is_graphite_and_every_page_carries_it(lib):  # noqa: F811
    page = lib["c"].get("/")
    assert lib["s"].accent == "graphite"
    assert '<html lang="en" data-accent="graphite" data-accent-default="graphite">' in page.text
    assert "data-accent-set" not in page.text               # the picker lives on the Settings page
    settings = lib["c"].get("/settings").text
    for a in ACCENTS + ["custom"]:                          # each preset, and any hue
        assert f'data-accent-set="{a}"' in settings
    assert 'title="Graphite (default)"' in settings and "<hsl-color-picker" in settings
    assert '/static/vendor/vanilla-colorful.js' in settings
    js = lib["c"].get("/static/vendor/vanilla-colorful.js")
    assert js.status_code == 200 and "MIT" in js.text[:200] and "hsl-color-picker" in js.text


def test_changing_the_default_reaches_pages(lib):  # noqa: F811
    c, s = lib["c"], lib["s"]
    r = c.post("/settings", headers=SAME, data=_form(s, MODELLOCKER_ACCENT="violet"), follow_redirects=False)
    assert r.status_code == 303 and s.accent == "violet"
    assert 'data-accent="violet" data-accent-default="violet"' in c.get("/").text
    r = c.post("/settings", headers=SAME, data=_form(s, MODELLOCKER_ACCENT="red"))
    assert r.status_code == 400 and s.accent == "violet"   # not a preset: nothing saved


def test_bad_environment_value_is_refused(monkeypatch):
    monkeypatch.setenv("MODELLOCKER_ACCENT", "neon")
    with pytest.raises(ValueError):
        Settings.from_env()
    monkeypatch.setenv("MODELLOCKER_ACCENT", "Berry")
    assert Settings.from_env().accent == "berry"


def test_every_preset_has_light_and_dark_colours():
    for a in ACCENTS:
        block = re.search(r':root\[data-accent="%s"\] \{([^}]*)\}' % a, CSS)
        assert block, a
        for var in ("--al", "--al-ink", "--al-soft", "--ad", "--ad-ink", "--ad-soft"):
            assert re.search(r"%s: #[0-9a-f]{3}(?:[0-9a-f]{3})?;" % var, block.group(1)), (a, var)
    assert "red" not in ACCENTS and "green" not in ACCENTS and "amber" not in ACCENTS   # those mean status


def test_static_assets_are_fingerprinted_and_cached(lib):
    """Pages link the stylesheet and script by content hash, cached for a year; Firefox would otherwise
    revalidate them on every page and flash a blank frame."""
    import re
    page = lib["c"].get("/").text
    css = re.search(r'href="(/static/style\.css\?v=[0-9a-f]{10})"', page)
    js = re.search(r'src="(/static/app\.js\?v=[0-9a-f]{10})"', page)
    assert css and js
    assert '<meta name="color-scheme" content="light dark">' in page
    r = lib["c"].get(css.group(1))
    assert r.status_code == 200 and "immutable" in r.headers["cache-control"]
    font = lib["c"].get("/static/inter-bold.woff2")
    assert font.headers["cache-control"] == "public, max-age=86400"


def test_first_frame_is_never_unstyled(lib):
    """Firefox can paint before the stylesheet: the page stays hidden until it applies, and the inline logo and
    wordmark carry their own size so they can never fill the screen."""
    page = lib["c"].get("/").text
    assert "body { visibility: hidden; }" in page
    assert 'class="logo" width="26" height="26"' in page and 'width="103" height="12.5"' in page
    css = lib["c"].get("/static/style.css").text
    assert "body { visibility: visible; }" in css and "font-display: swap" not in css


def test_connect_page_leads_with_loading_and_uses_real_aliases(lib):
    c = lib["c"]
    page = c.get("/connect").text
    assert page.index("Load a model") < page.index("Chat apps and coding tools") < page.index("Agents") < page.index("API keys")
    assert 'role="tablist"' in page and 'aria-selected="true"' in page and "LM Studio" in page
    assert "No aliases yet" in page or "/library/" in page
    assert '<details class="fold"' in page                      # activity and recipes are folded away


def test_ollama_commands_avoid_localhost(lib):  # noqa: F811
    # Ollama tries ::1 for "localhost" and its blob downloads don't fall back to 127.0.0.1, where the default
    # install listens, so a same-computer pull failed halfway. Commands name 127.0.0.1 instead.
    lib["s"].public_url = ""                                 # the address comes from the request, as on a fresh install
    page = lib["c"].get("/connect", headers={"host": "localhost:8770"}).text
    assert "ollama pull --insecure 127.0.0.1:8770/" in page and "ollama pull --insecure localhost" not in page
