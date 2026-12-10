"""Web UI and JSON API."""
from __future__ import annotations

import json
import logging
import re
from pathlib import PurePosixPath
from pathlib import Path
from typing import Any, Callable
import threading
from urllib.parse import quote, urlencode, urlparse

import httpx
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import db, fetch, prune, sources
from .config import CATEGORIES, EVAL_MODES, STATUSES, VARIANTS, Settings
from .worker import Worker
from . import benchmarks as benchmod
from . import evals as evalmod
from . import ollama as ollamamod
from . import serve
from . import hfapi
from . import agent as agentmod
from . import registry as registrymod
from . import fit as fitmod

HERE = Path(__file__).parent
EDITABLE = ["name", "category", "publisher", "base_model", "variant", "modality", "license", "params",
            "active_params", "context_len", "quant", "est_memory", "engines", "limitations", "priority",
            "status", "retention_reason", "notes", "include_patterns", "eval_mode"]
log = logging.getLogger("ai_library.web")


def human(n: int | float | None) -> str:
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1000 or unit == "TB":
            return f"{n:.0f} {unit}" if unit in ("B", "KB") else f"{n:.1f} {unit}"
        n /= 1000
    return f"{n:.1f} TB"


class ThreadConn:
    """One SQLite connection per thread (request handlers run in a thread pool)."""

    def __init__(self, path: Path):
        self.path = path
        self.local = threading.local()
        db.connect(path).close()

    def __getattr__(self, name: str):
        c = getattr(self.local, "c", None)
        if c is None:
            c = self.local.c = db.connect(self.path)
        return getattr(c, name)


def default_notify(settings: Settings) -> Callable[[str], None] | None:
    if not settings.notify_url:
        return None

    def send(text: str) -> None:
        try:
            httpx.post(settings.notify_url, json={"text": text}, timeout=15)
        except Exception:
            log.exception("notify failed")
    return send


def create_app(settings: Settings, *, start_worker: bool = True, api_factory: Callable | None = None,
               download: Callable | None = None, http_factory: Callable | None = None) -> FastAPI:
    settings.ensure_dirs()
    conn = ThreadConn(settings.db_path)
    app = FastAPI(title="AI library", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    templates = Jinja2Templates(directory=HERE / "templates")
    templates.env.filters["human"] = human
    templates.env.globals.update(CATEGORIES=CATEGORIES, STATUSES=STATUSES, VARIANTS=VARIANTS, EVAL_MODES=EVAL_MODES,
                                 EVAL_DEFAULT=settings.evals, RUNNER=settings.runner_name,
                                 RUNNER_SPEC=f"{settings.runner_vram_gb:g} GB VRAM · {settings.runner_ram_gb:g} GB RAM")
    runner = fitmod.Runner(settings.runner_name, settings.runner_vram_gb, settings.runner_ram_gb)

    if api_factory is None:
        from huggingface_hub import HfApi, hf_hub_download
        api_factory = HfApi
        download = hf_hub_download
    if http_factory is None:
        http_factory = lambda: httpx.Client(headers={"User-Agent": "ai-library/1.0"})  # noqa: E731

    worker = Worker(settings, api_factory, download, http_factory, default_notify(settings))
    pusher = Worker(settings, api_factory, download, http_factory, push_lane=True)
    app.state.worker = worker
    app.state.pusher = pusher
    app.state.conn = conn
    if start_worker:
        worker.start()
        pusher.start()

    @app.middleware("http")
    async def same_origin_posts(request: Request, call_next):
        # Basic auth is sent by the browser on cross-site requests too; refuse POSTs from other origins.
        # Agents and scripts (no Origin/Referer) may POST to the machine endpoints; browsers always send Origin.
        if request.method == "POST":
            origin = request.headers.get("origin") or request.headers.get("referer") or ""
            host = request.headers.get("host", "")
            machine = request.url.path == "/mcp" or request.url.path.startswith("/api/")
            if (origin or not machine) and urlparse(origin).netloc != host:
                return PlainTextResponse("cross-origin request refused", status_code=403)
        return await call_next(request)

    def render(request: Request, name: str, **ctx: Any) -> HTMLResponse:
        unseen = conn.execute("SELECT COUNT(*) FROM events WHERE seen=0").fetchone()[0]
        running = conn.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('queued','running')").fetchone()[0]
        found = conn.execute("SELECT COUNT(*) FROM models WHERE status='discovered'").fetchone()[0]
        return templates.TemplateResponse(request, name, {"unseen": unseen, "running_jobs": running, "discovered_count": found,
                                                          "side_usage": prune.usage(conn, settings), **ctx})

    def model_or_404(model_id: int):
        m = conn.execute("SELECT * FROM models WHERE id=?", (model_id,)).fetchone()
        if m is None:
            raise HTTPException(404)
        return m

    def queue(kind: str, model_id: int | None, revision: str = "", revision_id: int | None = None,
              params: dict | None = None) -> int:
        return conn.execute("INSERT INTO jobs(kind, model_id, revision_id, requested_revision, params, created_at, updated_at) "
                     "VALUES (?,?,?,?,?,?,?)", (kind, model_id, revision_id, revision, json.dumps(params) if params else "",
                                               db.now(), db.now())).lastrowid

    def base_url(request: Request) -> str:
        return settings.public_url or str(request.base_url).rstrip("/")

    def file_url(request: Request, rev_id: int, relpath: str) -> str:
        return f"{base_url(request)}/files/{rev_id}/{quote(relpath)}"

    def network_info(request: Request, rev, category: str) -> dict:
        """What another machine needs to load this revision: main file, projector, URLs."""
        files = serve.revision_files(conn, rev["id"])
        main = serve.primary_file(category, files)
        proj = serve.projector_file(files) if category.startswith("llm") else None
        info = {"main": main, "projector": proj, "url": file_url(request, rev["id"], main) if main else "",
                "projector_url": file_url(request, rev["id"], proj) if proj else "",
                "gguf": bool(main and main.lower().endswith(".gguf")), "sharded": bool(main and serve.is_sharded(main))}
        info["ollama_ok"] = info["gguf"] and not info["sharded"]
        return info

    def model_fit(m) -> dict:
        rev = conn.execute("SELECT id FROM revisions WHERE model_id=? AND status!='deleted' ORDER BY id DESC LIMIT 1",
                           (m["id"],)).fetchone()
        files = conn.execute("SELECT relpath, size FROM files WHERE revision_id=?", (rev["id"],)).fetchall() if rev else []
        try:
            est = float(m["est_memory"]) if m["est_memory"] else None
        except ValueError:
            est = None
        return fitmod.assess(m["category"], [(f["relpath"], f["size"]) for f in files], est, runner)

    def model_bench(m, fit: dict, rows) -> dict:
        ev = evalmod.resolve(m["eval_mode"] or "", settings.evals, fit["level"], rows)
        shown = ev["rows"]
        url = next((r["url"] for r in shown if r["url"]), "")
        tip = benchmod.tip(shown) if shown else ""
        if ev["note"]:
            tip = (ev["note"] + "\n" + tip).strip()
        return {**ev, "summary": benchmod.summary(shown) if shown else "", "tip": tip, "url": url}

    def back(url: str) -> RedirectResponse:
        return RedirectResponse(url, status_code=303)

    @app.get("/healthz")
    def healthz():
        conn.execute("SELECT 1").fetchone()
        return {"ok": True, "worker": worker.is_alive() if start_worker else None,
                "pusher": pusher.is_alive() if start_worker else None}

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, q: str = "", category: str = "", status: str = "", fit: str = "", view: str = "",
              sort: str = "name"):
        view = view if view in ("cards", "rows") else request.cookies.get("ail_view", "cards")
        sql = ("SELECT m.*, (SELECT COALESCE(SUM(size),0) FROM revisions r WHERE r.model_id=m.id AND r.status!='deleted') AS size, "
               "(SELECT COUNT(*) FROM revisions r WHERE r.model_id=m.id AND r.status!='deleted') AS nrev, "
               "(SELECT MAX(r.downloaded_at) FROM revisions r WHERE r.model_id=m.id) AS newest, "
               "(SELECT group_concat(a.name || CASE WHEN a.profile='default' THEN '' ELSE '@' || a.profile END, ', ') "
               "FROM aliases a JOIN revisions r ON r.id=a.revision_id WHERE r.model_id=m.id) AS aliases "
               "FROM models m WHERE m.status!='discovered'")
        everything = conn.execute(sql + " ORDER BY m.name").fetchall()
        fits = {m["id"]: model_fit(m) for m in everything}
        fitcount = {"gpu": 0, "offload": 0}
        tops: dict[str, int] = {}
        for m in everything:
            tops[m["category"].split("/")[0]] = tops.get(m["category"].split("/")[0], 0) + 1
            if fits[m["id"]]["level"] in fitcount:
                fitcount[fits[m["id"]]["level"]] += 1
        ql = q.lower()
        top = category.split("/")[0]
        models = [m for m in everything
                  if (not q or any(ql in (m[k] or "").lower() for k in ("name", "repo_id", "notes", "base_model", "publisher")))
                  and (not category or m["category"] == category or m["category"].startswith(category + "/"))
                  and (not status or m["status"] == status)
                  and (fit != "gpu" or fits[m["id"]]["level"] == "gpu")
                  and (fit != "any" or fits[m["id"]]["level"] in ("gpu", "offload"))]
        subcats: dict[str, int] = {}
        if top:
            for m in everything:
                if m["category"].startswith(top + "/"):
                    subcats[m["category"]] = subcats.get(m["category"], 0) + 1
        if sort == "size":
            models.sort(key=lambda m: -(m["size"] or 0))
        elif sort == "recent":
            models.sort(key=lambda m: m["newest"] or m["created_at"] or "", reverse=True)
        else:
            sort = "name"
        discovered = conn.execute("SELECT COUNT(*) FROM models WHERE status='discovered'").fetchone()[0]
        updates = conn.execute("SELECT COUNT(*) FROM models WHERE upstream_state='update-available'").fetchone()[0]
        scores = benchmod.by_key(conn)
        benches = {m["id"]: model_bench(m, fits[m["id"]], scores.get(m["key"])) for m in models}
        params = {"q": q, "category": category, "status": status, "fit": fit, "view": view, "sort": sort}

        def qs(**changes: str) -> str:
            merged = {**params, **changes}
            return urlencode({k: v for k, v in merged.items() if v and not (k == "sort" and v == "name")})
        resp = render(request, "index.html", models=models, fits=fits, benches=benches, q=q, category=category,
                      status=status, fit=fit, view=view, sort=sort, params=params, qs=qs, total=len(everything),
                      tops=sorted(tops.items(), key=lambda kv: -kv[1]), subcats=sorted(subcats.items()),
                      fitcount=fitcount, updates=updates, discovered=discovered, usage=prune.usage(conn, settings))
        resp.set_cookie("ail_view", view, max_age=365 * 86400, samesite="lax")
        return resp

    @app.get("/add", response_class=HTMLResponse)
    def add_form(request: Request, error: str = ""):
        return render(request, "add.html", error=error)

    @app.post("/add")
    def add(source: str = Form(...), category: str = Form(...), include_patterns: str = Form(""),
            variant: str = Form(""), priority: str = Form("normal"), notes: str = Form(""),
            download_now: str = Form("")):
        try:
            src = sources.parse(source)
        except ValueError as exc:
            return back(f"/add?error={quote(str(exc))}")
        if category not in CATEGORIES:
            return back("/add?error=unknown category")
        existing = conn.execute("SELECT id FROM models WHERE key=?", (src.key,)).fetchone()
        if existing:
            conn.execute("UPDATE models SET status=CASE WHEN status='discovered' THEN 'approved' ELSE status END, "
                         "category=?, include_patterns=?, track=1 WHERE id=?", (category, include_patterns, existing["id"]))
            model_id = existing["id"]
        else:
            cur = conn.execute(
                "INSERT INTO models(key, source, repo_id, name, category, publisher, variant, priority, notes, "
                "include_patterns, civitai_version, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (src.key, src.source, src.repo_id, src.name or src.repo_id, category,
                 src.repo_id.split("/")[0] if src.source == "hf" else "", variant, priority, notes,
                 include_patterns, src.revision if src.source == "civitai" else "", "approved", db.now()))
            model_id = cur.lastrowid
            db.event(conn, "added", src.key, model_id)
        if download_now:
            queue("download", model_id, src.revision if src.source == "hf" else "")
        db.write_manifest(conn, settings.root)
        return back(f"/model/{model_id}")

    @app.get("/model/{model_id}", response_class=HTMLResponse)
    def model_page(request: Request, model_id: int):
        m = model_or_404(model_id)
        revs = conn.execute("SELECT * FROM revisions WHERE model_id=? ORDER BY downloaded_at DESC", (model_id,)).fetchall()
        files = {r["id"]: conn.execute("SELECT * FROM files WHERE revision_id=? ORDER BY relpath", (r["id"],)).fetchall()
                 for r in revs if r["status"] != "deleted"}
        aliases = conn.execute("SELECT a.*, r.revision FROM aliases a JOIN revisions r ON r.id=a.revision_id "
                               "WHERE r.model_id=?", (model_id,)).fetchall()
        events = conn.execute("SELECT * FROM events WHERE model_id=? ORDER BY id DESC LIMIT 50", (model_id,)).fetchall()
        jobs = conn.execute("SELECT * FROM jobs WHERE model_id=? ORDER BY id DESC LIMIT 10", (model_id,)).fetchall()
        fit = model_fit(m)
        bench = model_bench(m, fit, benchmod.by_key(conn).get(m["key"]))
        nets = {r["id"]: network_info(request, r, m["category"]) for r in revs if r["status"] == "present"}
        suggested = m["name"].lower().removesuffix("-gguf").replace(" ", "-")[:60]
        latest = next((r for r in revs if r["status"] == "present"), None)
        use = None
        if latest is not None and m["source"] == "hf":
            try:
                use = use_info(base_url(request), m["repo_id"])
            except LookupError:
                use = None
        size = sum(r["size"] or 0 for r in revs if r["status"] == "present")
        return render(request, "model.html", fit=fit, bench=bench, nets=nets, suggested=suggested, use=use, latest=latest,
                      size=size,
                      ollama_targets=settings.ollama_targets, m=m, revs=revs, files=files, aliases=aliases, events=events, jobs=jobs)

    @app.post("/model/{model_id}/edit")
    async def edit(request: Request, model_id: int):
        model_or_404(model_id)
        form = await request.form()
        updates = {k: str(form[k]) for k in EDITABLE if k in form}
        if updates.get("category") and updates["category"] not in CATEGORIES:
            raise HTTPException(400, "unknown category")
        if updates.get("status") and updates["status"] not in STATUSES:
            raise HTTPException(400, "unknown status")
        if updates.get("eval_mode") and updates["eval_mode"] not in EVAL_MODES:
            raise HTTPException(400, "unknown eval mode")
        updates["track"] = "1" if form.get("track") else "0"
        conn.execute(f"UPDATE models SET {', '.join(k + '=?' for k in updates)} WHERE id=?", [*updates.values(), model_id])
        db.write_manifest(conn, settings.root)
        return back(f"/model/{model_id}")

    @app.post("/model/{model_id}/download")
    def download_latest(model_id: int, revision: str = Form("")):
        m = model_or_404(model_id)
        if m["status"] == "discovered":
            conn.execute("UPDATE models SET status='approved', track=1 WHERE id=?", (model_id,))
        queue("download", model_id, revision.strip())
        return back("/jobs")

    @app.post("/model/{model_id}/dismiss")
    def dismiss(model_id: int):
        m = model_or_404(model_id)
        if m["status"] != "discovered":
            raise HTTPException(400, "only discovered entries can be dismissed")
        db.kv_set(conn, f"dismissed:{m['key']}", db.now())
        conn.execute("DELETE FROM events WHERE model_id=?", (model_id,))
        conn.execute("DELETE FROM models WHERE id=?", (model_id,))
        return back("/discovered")

    @app.post("/revision/{rev_id}/verify")
    def verify(rev_id: int):
        rev = conn.execute("SELECT * FROM revisions WHERE id=?", (rev_id,)).fetchone()
        if rev is None:
            raise HTTPException(404)
        queue("verify", rev["model_id"], revision_id=rev_id)
        return back("/jobs")

    @app.post("/revision/{rev_id}/pin")
    def pin(rev_id: int):
        rev = conn.execute("SELECT * FROM revisions WHERE id=?", (rev_id,)).fetchone()
        if rev is None:
            raise HTTPException(404)
        conn.execute("UPDATE revisions SET pinned=1-pinned WHERE id=?", (rev_id,))
        db.write_manifest(conn, settings.root)
        return back(f"/model/{rev['model_id']}")

    @app.post("/alias")
    def set_alias(name: str = Form(...), profile: str = Form("default"), revision_id: int = Form(...)):
        rev = conn.execute("SELECT * FROM revisions WHERE id=? AND status='present'", (revision_id,)).fetchone()
        name, profile = name.strip().lower(), (profile.strip().lower() or "default")
        if rev is None or not name:
            raise HTTPException(400, "alias needs a name and a present revision")
        conn.execute("INSERT INTO aliases(name, profile, revision_id, updated_at) VALUES (?,?,?,?) "
                     "ON CONFLICT(name, profile) DO UPDATE SET revision_id=excluded.revision_id, updated_at=excluded.updated_at",
                     (name, profile, revision_id, db.now()))
        db.event(conn, "alias", f"{name} [{profile}] -> {rev['path']}", rev["model_id"])
        db.write_manifest(conn, settings.root)
        return back(f"/model/{rev['model_id']}")

    @app.post("/revision/{rev_id}/ollama")
    def push_to_ollama(request: Request, rev_id: int, target: str = Form(...), name: str = Form(...),
                       projector: str = Form("")):
        rev = conn.execute("SELECT r.*, m.category FROM revisions r JOIN models m ON m.id=r.model_id "
                           "WHERE r.id=? AND r.status='present'", (rev_id,)).fetchone()
        if rev is None:
            raise HTTPException(404)
        if target not in settings.ollama_targets:      # only configured servers: the form can't point us anywhere else
            raise HTTPException(400, "unknown Ollama target")
        name = name.strip().lower()
        if not ollamamod.valid_name(name):
            raise HTTPException(400, "not a valid Ollama model name")
        info = network_info(request, rev, rev["category"])
        if not info["ollama_ok"]:
            raise HTTPException(400, "Ollama needs a single-file GGUF (this revision has none, or it is split into shards)")
        files = [info["main"]] + ([info["projector"]] if projector and info["projector"] else [])
        queue("ollama-push", rev["model_id"], revision_id=rev_id,
              params={"target": target, "name": name, "files": files})
        return back("/jobs")

    @app.get("/dl/{alias}")
    def dl_alias(alias: str, profile: str = "default"):
        """Stable URL for an alias' main file: point llama.cpp, scripts or other tools here; retarget the alias to upgrade them."""
        rev = serve.resolve_alias(conn, alias, profile)
        if rev is None:
            raise HTTPException(404, "no such alias")
        main = serve.primary_file(rev["category"], serve.revision_files(conn, rev["id"]))
        if main is None:
            raise HTTPException(404, "alias revision has no weight file")
        return RedirectResponse(f"/files/{rev['id']}/{quote(main)}", status_code=307)

    @app.get("/dl/{alias}/{relpath:path}")
    def dl_alias_file(alias: str, relpath: str, profile: str = "default"):
        rev = serve.resolve_alias(conn, alias, profile)
        if rev is None:
            raise HTTPException(404, "no such alias")
        return RedirectResponse(f"/files/{rev['id']}/{quote(relpath)}", status_code=307)

    app.include_router(hfapi.router(conn, settings))
    app.include_router(registrymod.router(conn, settings))

    def use_info(base: str, model: str) -> dict:
        """How to load a model in each harness. `model` is an alias (best-coding, best-coding@laptop) or a repo id.
        Every command pulls from this archive, never from the internet. Raises LookupError."""
        profile = ""
        if "/" in model:
            repo, revision = model, "main"
            m = conn.execute("SELECT * FROM models WHERE lower(repo_id)=lower(?)", (repo,)).fetchone()
            rev = conn.execute("SELECT * FROM revisions WHERE model_id=? AND status='present' ORDER BY downloaded_at DESC, id DESC "
                               "LIMIT 1", (m["id"],)).fetchone() if m else None
            category = m["category"] if m else ""
            repo = m["repo_id"] if m else repo
        else:
            alias, _, profile = model.partition("@")
            rev = serve.resolve_alias(conn, alias, profile or "default")
            repo, revision = f"{hfapi.ALIAS_ORG}/{alias.lower()}", (profile or "main")
            m = conn.execute("SELECT * FROM models WHERE id=?", (rev["model_id"],)).fetchone() if rev else None
            category = rev["category"] if rev else ""
        if rev is None or m is None:
            raise LookupError(f"no model or alias {model!r} in the archive")
        files = serve.revision_files(conn, rev["id"])
        main = serve.primary_file(category, files)
        proj = serve.projector_file(files) if category.startswith("llm") else None
        gguf = bool(main and main.lower().endswith(".gguf"))
        rev_flag = "" if revision == "main" else f" --revision {revision}"
        hf = f"{base}/hf"
        quant = ""
        if gguf:
            q = re.search(r"(?i)(UD-)?(I?Q\d[\w]*?|BF16|F16|F32|MXFP4)(?=[-.])", PurePosixPath(main).name)
            quant = q.group(0) if q else ""
        furl = lambda rel: f"{base}/files/{rev['id']}/{quote(rel)}"  # noqa: E731
        url = furl(main) if main else ""
        use: dict[str, dict] = {
            "huggingface_hub": {"command": f"HF_ENDPOINT={hf} hf download {repo}{rev_flag}",
                                "notes": "Any tool built on huggingface_hub honours HF_ENDPOINT."},
            "curl": {"command": f"curl -LO {url}" if url else "", "notes": "Resumable (HTTP ranges)."},
        }
        if gguf:
            use["llama.cpp"] = {"command": f"MODEL_ENDPOINT={hf}/ llama-server -hf {repo}{':' + quant if quant else ''}",
                                "alt": f"llama-server -mu {url}" + (f" --mmproj-url {furl(proj)}" if proj else ""),
                                "notes": "-hf also fetches the vision projector. Split GGUFs: use -hf."}
            use["lm-studio"] = {"command": f"curl -L --create-dirs -o ~/.lmstudio/models/{repo}/{PurePosixPath(main).name} {url}",
                                "notes": "LM Studio picks up GGUFs under ~/.lmstudio/models/<publisher>/<repo>/."}
            if not serve.is_sharded(main):
                host = urlparse(base).netloc
                insecure = " --insecure" if base.startswith("http://") else ""
                ref = (f"{host}/library/{repo.split('/', 1)[1]}" + (f":{profile.lower()}" if profile else "")) \
                    if repo.startswith(hfapi.ALIAS_ORG + "/") else f"{host}/{repo}" + (f":{quant}" if quant else "")
                manifest, notes = registrymod.manifest_for(conn, settings.root, rev, main, proj)
                chat = (f"chat setup: {notes['recipe']} recipe for {notes['architecture']}" if notes["recipe"] else
                        f"no Ollama recipe for {notes['architecture'] or 'this architecture'} yet: it runs with Ollama's "
                        "default template. Push it to an Ollama once (push_to_ollama) and the archive learns one.")
                use["ollama"] = {"command": f"ollama pull{insecure} {ref}", "notes": chat,
                                 "push_targets": list(settings.ollama_targets)}
        elif main and main.endswith(".safetensors") and category.startswith("llm"):
            use["vllm"] = {"command": f"HF_ENDPOINT={hf} vllm serve {repo}{rev_flag}", "notes": ""}
            use["transformers"] = {"command": f"HF_ENDPOINT={hf} python -c \"from transformers import AutoModelForCausalLM; "
                                              f"AutoModelForCausalLM.from_pretrained('{repo}')\"", "notes": ""}
        return {"model": m["name"], "repo": repo, "revision": rev["revision"], "category": category, "main_file": main,
                "projector": proj, "url": url, "hf_endpoint": hf, "use": use}

    @app.get("/connect", response_class=HTMLResponse)
    def connect_page(request: Request, new_key: str = "", new_key_name: str = ""):
        base = base_url(request)
        keys = conn.execute("SELECT * FROM api_keys ORDER BY revoked_at IS NOT NULL, id DESC").fetchall()
        log = conn.execute("SELECT l.*, k.name AS key FROM api_log l LEFT JOIN api_keys k ON k.id=l.key_id "
                           "ORDER BY l.id DESC LIMIT 25").fetchall()
        learned = {r["architecture"]: dict(r) for r in conn.execute("SELECT * FROM ollama_recipes")}
        for arch, rec in registrymod.BUILTIN.items():
            learned.setdefault(arch, {"architecture": arch, "renderer": rec["renderer"], "parser": rec["parser"],
                                      "template": rec["template"], "params": json.dumps(rec["params"]), "source": "built in"})
        return render(request, "connect.html", base=base, host=urlparse(base).netloc,
                      insecure=" --insecure" if base.startswith("http://") else "", keys=keys, log=log,
                      recipes=sorted(learned.values(), key=lambda r: r["architecture"]), anon=settings.anon_scopes,
                      ollama_targets=list(settings.ollama_targets), new_key=new_key, new_key_name=new_key_name)

    @app.post("/connect/keys", response_class=HTMLResponse)
    async def connect_create_key(request: Request):
        form = await request.form()
        name = str(form.get("name") or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,40}", name):
            raise HTTPException(400, "key name: letters, digits, . _ - (max 40)")
        try:
            key = agentmod.create_key(conn, name, [str(s) for s in form.getlist("scopes")])
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return connect_page(request, new_key=key, new_key_name=name)   # shown once, never in a URL

    @app.post("/connect/keys/{key_id}/revoke")
    def connect_revoke_key(key_id: int):
        conn.execute("UPDATE api_keys SET revoked_at=? WHERE id=? AND revoked_at IS NULL", (db.now(), key_id))
        return back("/connect")

    @app.get("/api/use")
    def api_use(request: Request, model: str):
        try:
            return use_info(base_url(request), model)
        except LookupError as exc:
            raise HTTPException(404, str(exc)) from exc

    def agent_delete(rev_id: int, confirm: str) -> None:
        prune.delete_revision(settings, conn, rev_id, confirm.strip())
        db.write_manifest(conn, settings.root)

    app.include_router(agentmod.router(agentmod.Ctx(
        conn=conn, settings=settings, queue=queue, use_info=use_info, fit=model_fit,
        scores=lambda m, fit: model_bench(m, fit, benchmod.by_key(conn).get(m["key"])),
        delete_revision=agent_delete), base_url))

    @app.get("/api/aliases")
    def api_aliases(request: Request):
        out = []
        for a in conn.execute("SELECT a.name, a.profile, a.updated_at, r.id AS rev_id, r.revision, r.path, m.key, m.name AS model, "
                              "m.category FROM aliases a JOIN revisions r ON r.id=a.revision_id JOIN models m ON m.id=r.model_id "
                              "WHERE r.status='present' ORDER BY a.name, a.profile"):
            info = network_info(request, {"id": a["rev_id"]}, a["category"])
            q = "" if a["profile"] == "default" else f"?profile={quote(a['profile'])}"
            sha = conn.execute("SELECT sha256, size FROM files WHERE revision_id=? AND relpath=?",
                               (a["rev_id"], info["main"])).fetchone() if info["main"] else None
            out.append({"alias": a["name"], "profile": a["profile"], "model": a["model"], "key": a["key"],
                        "revision": a["revision"], "path": a["path"], "file": info["main"],
                        "sha256": sha["sha256"] if sha else None, "size": sha["size"] if sha else None,
                        "url": f"{base_url(request)}/dl/{quote(a['name'])}{q}", "file_url": info["url"],
                        "projector_url": info["projector_url"] or None, "updated_at": a["updated_at"]})
        return JSONResponse(out)

    @app.post("/alias/delete")
    def delete_alias(name: str = Form(...), profile: str = Form(...)):
        conn.execute("DELETE FROM aliases WHERE name=? AND profile=?", (name, profile))
        db.write_manifest(conn, settings.root)
        return back("/aliases")

    @app.get("/aliases", response_class=HTMLResponse)
    def aliases_page(request: Request):
        base = base_url(request)
        rows = conn.execute("SELECT a.*, r.path, r.revision, m.id AS model_id, m.name AS model_name FROM aliases a "
                            "JOIN revisions r ON r.id=a.revision_id JOIN models m ON m.id=r.model_id "
                            "ORDER BY a.name, a.profile").fetchall()
        return render(request, "aliases.html", rows=rows, base=base)

    @app.get("/discovered", response_class=HTMLResponse)
    def discovered_page(request: Request):
        rows = conn.execute("SELECT * FROM models WHERE status='discovered' ORDER BY created_at DESC").fetchall()
        return render(request, "discovered.html", rows=rows)

    @app.get("/jobs", response_class=HTMLResponse)
    def jobs_page(request: Request):
        rows = conn.execute("SELECT j.*, m.name AS model_name FROM jobs j LEFT JOIN models m ON m.id=j.model_id "
                            "ORDER BY j.id DESC LIMIT 100").fetchall()
        progress = {}
        for j in rows:
            if j["status"] == "running" and j["staging"] and Path(j["staging"]).exists():
                progress[j["id"]] = fetch.tree_size(Path(j["staging"]))
        active = any(j["status"] in ("queued", "running") for j in rows)
        return render(request, "jobs.html", rows=rows, progress=progress, active=active)

    @app.post("/jobs/{job_id}/retry")
    def retry(job_id: int):
        conn.execute("UPDATE jobs SET status='queued', message='', updated_at=? WHERE id=? AND status='failed'",
                     (db.now(), job_id))
        return back("/jobs")

    @app.get("/updates", response_class=HTMLResponse)
    def updates_page(request: Request):
        events = conn.execute("SELECT e.*, m.name AS model_name FROM events e LEFT JOIN models m ON m.id=e.model_id "
                              "ORDER BY e.id DESC LIMIT 300").fetchall()
        conn.execute("UPDATE events SET seen=1 WHERE seen=0")
        flagged = conn.execute("SELECT * FROM models WHERE upstream_state IN "
                               "('update-available','removed','gated','disabled','check-failed') ORDER BY name").fetchall()
        summary = json.loads(db.kv_get(conn, "last_watch_summary") or "{}")
        return render(request, "updates.html", events=events, flagged=flagged,
                      last=db.kv_get(conn, "last_watch"), summary=summary, authors=settings.watch_authors)

    @app.post("/updates/run")
    def run_watch():
        worker.watch_now.set()
        return back("/updates")

    @app.get("/storage", response_class=HTMLResponse)
    def storage_page(request: Request, error: str = ""):
        return render(request, "storage.html", usage=prune.usage(conn, settings),
                      cands=prune.candidates(conn, settings.keep_revisions), keep=settings.keep_revisions, error=error)

    @app.post("/storage/delete/{rev_id}")
    def storage_delete(rev_id: int, confirm: str = Form("")):
        try:
            prune.delete_revision(settings, conn, rev_id, confirm.strip())
        except fetch.FetchError as exc:
            return back(f"/storage?error={quote(str(exc))}")
        db.write_manifest(conn, settings.root)
        return back("/storage")

    @app.get("/files/{rev_id}/{relpath:path}")
    def get_file(rev_id: int, relpath: str):
        rev = conn.execute("SELECT * FROM revisions WHERE id=? AND status!='deleted'", (rev_id,)).fetchone()
        if rev is None:
            raise HTTPException(404)
        base = (settings.root / rev["path"]).resolve()
        target = (base / relpath).resolve()
        if base not in target.parents or not target.is_file():
            raise HTTPException(404)
        conn.execute("UPDATE models SET last_used=? WHERE id=?", (db.now(), rev["model_id"]))
        return FileResponse(target, filename=target.name)

    @app.get("/card/{rev_id}", response_class=HTMLResponse)
    def card(request: Request, rev_id: int, file: str = "README.md"):
        rev = conn.execute("SELECT r.*, m.name FROM revisions r JOIN models m ON m.id=r.model_id WHERE r.id=?",
                           (rev_id,)).fetchone()
        if rev is None:
            raise HTTPException(404)
        base = (settings.root / rev["path"]).resolve()
        target = (base / file).resolve()
        if base not in target.parents or not target.is_file():
            raise HTTPException(404)
        text = target.read_text(encoding="utf-8", errors="replace")[:200_000]
        return render(request, "card.html", rev=rev, file=file, text=text)  # shown escaped, never rendered as HTML

    @app.get("/api/export")
    def api_export():
        return JSONResponse(db.export(conn))

    return app
