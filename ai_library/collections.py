"""Saved views (a named library filter) and collections (a hand-picked, named set of models with notes)."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, urlencode

from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import db

VIEW_KEYS = ("q", "category", "status", "fit", "view", "sort", "collection")


def slugify(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:48] or "collection"


def clean_query(qs: str) -> str:
    return urlencode([(k, v) for k, v in parse_qsl(qs.lstrip("?")) if k in VIEW_KEYS and v])


def sidebar(conn) -> dict:
    return {"views": conn.execute("SELECT * FROM saved_views ORDER BY name").fetchall(),
            "collections": conn.execute("SELECT c.*, (SELECT COUNT(*) FROM collection_models cm WHERE cm.collection_id=c.id) "
                                        "AS n FROM collections c ORDER BY c.name").fetchall()}


def get_or_create(conn, name: str, notes: str = "") -> int:
    name = name.strip()
    if not name:
        raise ValueError("collection name is required")
    slug = slugify(name)
    row = conn.execute("SELECT id FROM collections WHERE slug=?", (slug,)).fetchone()
    if row:
        return row["id"]
    return conn.execute("INSERT INTO collections(slug, name, notes, created_at) VALUES (?,?,?,?)",
                        (slug, name[:80], notes, db.now())).lastrowid


def add(conn, collection_id: int, model_id: int) -> None:
    conn.execute("INSERT OR IGNORE INTO collection_models(collection_id, model_id, added_at) VALUES (?,?,?)",
                 (collection_id, model_id, db.now()))


def router(conn, write_manifest) -> APIRouter:
    r = APIRouter()

    def back(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    @r.post("/views")
    def save_view(name: str = Form(...), query: str = Form("")):
        name = name.strip()[:60]
        if not name:
            raise HTTPException(400, "name the view")
        q = clean_query(query)
        conn.execute("INSERT INTO saved_views(name, query, created_at) VALUES (?,?,?) ON CONFLICT(name) DO UPDATE SET "
                     "query=excluded.query", (name, q, db.now()))
        return back(f"/?{q}")

    @r.post("/views/{view_id}/delete")
    def delete_view(view_id: int):
        conn.execute("DELETE FROM saved_views WHERE id=?", (view_id,))
        return back("/")

    @r.post("/collections")
    def add_to_collection(model_id: int = Form(...), name: str = Form(...)):
        try:
            cid = get_or_create(conn, name)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        add(conn, cid, model_id)
        write_manifest()
        return back(f"/model/{model_id}")

    @r.post("/collections/{slug}/remove")
    def remove_from_collection(slug: str, model_id: int = Form(...)):
        conn.execute("DELETE FROM collection_models WHERE model_id=? AND collection_id=(SELECT id FROM collections WHERE slug=?)",
                     (model_id, slug))
        write_manifest()
        return back(f"/model/{model_id}")

    @r.post("/collections/{slug}/edit")
    def edit_collection(slug: str, name: str = Form(...), notes: str = Form("")):
        conn.execute("UPDATE collections SET name=?, notes=? WHERE slug=?", (name.strip()[:80] or slug, notes, slug))
        write_manifest()
        return back(f"/?collection={slug}")

    @r.post("/collections/{slug}/delete")
    def delete_collection(slug: str):
        conn.execute("DELETE FROM collection_models WHERE collection_id=(SELECT id FROM collections WHERE slug=?)", (slug,))
        conn.execute("DELETE FROM collections WHERE slug=?", (slug,))
        write_manifest()
        return back("/")

    return r
