"""Optional sign-in. Off unless MODELLOCKER_PASSWORD (or MODELLOCKER_PASSWORD_HASH) is set.

With a password set:
  * every page needs a signed session cookie (sign in at /login);
  * the JSON API (/api/...) takes the session or an API key (Authorization: Bearer ak_...);
  * downloads (/hf, /v2, /files, /dl) stay open by default so Ollama and llama.cpp keep working on the LAN;
    MODELLOCKER_DOWNLOADS=key makes them need an API key too (HF_TOKEN=ak_... for huggingface_hub and llama.cpp;
    Ollama can't send one, so it can only pull from an open archive);
  * MCP keeps its own rule: MODELLOCKER_ANON_SCOPES (default with a password: none).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

from . import db

COOKIE = "ail_session"
SESSION_DAYS = 30
OPEN_PATHS = ("/login", "/logout", "/static/", "/healthz", "/llms.txt", "/machines/report.sh", "/machines/report.ps1")
DOWNLOAD_PATHS = ("/hf/", "/hf", "/v2/", "/v2", "/files/", "/dl/", "/comfyui/")
ITERATIONS = 310_000


def hash_password(password: str, salt: str | None = None, iterations: int = ITERATIONS) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), iterations)
    return f"pbkdf2_sha256${iterations}${salt}${base64.b64encode(digest).decode()}"


def check_password(password: str, stored: str) -> bool:
    try:
        algo, iterations, salt, _ = stored.split("$", 3)
    except ValueError:
        return False
    if algo != "pbkdf2_sha256":
        return False
    return hmac.compare_digest(hash_password(password, salt, int(iterations)), stored)


def _secret(conn) -> bytes:
    s = db.kv_get(conn, "session_secret")
    if not s:
        s = secrets.token_hex(32)
        db.kv_set(conn, "session_secret", s)
    return s.encode()


def make_session(conn) -> str:
    exp = str(int(time.time()) + SESSION_DAYS * 86400)
    sig = hmac.new(_secret(conn), exp.encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def valid_session(conn, value: str | None) -> bool:
    if not value or "." not in value:
        return False
    exp, sig = value.split(".", 1)
    if not exp.isdigit() or int(exp) < time.time():
        return False
    good = hmac.new(_secret(conn), exp.encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(good, sig)


def sign_out_everywhere(conn) -> None:
    db.kv_set(conn, "session_secret", secrets.token_hex(32))


def safe_next(target: str) -> str:
    """Only a path on this site: browsers read /\\evil.com (and tabs or newlines inside) as another host."""
    ok = (target.startswith("/") and not target.startswith("//") and "\\" not in target
          and not any(c in target for c in "\t\r\n"))
    return target if ok else "/"


def _is(path: str, prefixes: tuple[str, ...]) -> bool:
    return any(path == p.rstrip("/") or path.startswith(p) for p in prefixes)


class Limiter:
    """Slows down password guessing: after 5 failures from one address, one try per 30 s."""

    def __init__(self):
        self.fails: dict[str, list[float]] = {}

    def blocked(self, ip: str) -> bool:
        recent = [t for t in self.fails.get(ip, []) if time.time() - t < 900]
        self.fails[ip] = recent
        return len(recent) >= 5 and time.time() - recent[-1] < 30

    def fail(self, ip: str) -> None:
        self.fails.setdefault(ip, []).append(time.time())

    def ok(self, ip: str) -> None:
        self.fails.pop(ip, None)


def install(app: FastAPI, conn, settings, render) -> None:
    from .agent import authenticate

    stored = settings.password_hash
    limiter = Limiter()

    def has_key(request: Request) -> bool:
        header = request.headers.get("authorization")
        if not header or not header.lower().startswith("bearer "):
            return False
        got = authenticate(conn, header, [])
        return bool(got and got[0] is not None and "read" in got[1])

    @app.middleware("http")
    async def require_login(request: Request, call_next):
        if not stored:
            return await call_next(request)
        path = request.url.path
        if _is(path, OPEN_PATHS) or path == "/mcp":
            return await call_next(request)
        if _is(path, DOWNLOAD_PATHS):
            if settings.downloads == "open" or has_key(request) or valid_session(conn, request.cookies.get(COOKIE)):
                return await call_next(request)
            return JSONResponse({"error": "this archive needs an API key: set HF_TOKEN=ak_... or send "
                                          "Authorization: Bearer ak_..."}, status_code=401,
                                headers={"WWW-Authenticate": 'Bearer realm="modellocker"'})
        if valid_session(conn, request.cookies.get(COOKIE)):
            return await call_next(request)
        if path.startswith(("/api/", "/v1/")):
            if has_key(request):
                return await call_next(request)
            return JSONResponse({"error": "sign in or send an API key"}, status_code=401)
        if request.method != "GET":
            return PlainTextResponse("sign in first", status_code=401)
        nxt = path + (f"?{request.url.query}" if request.url.query else "")
        return RedirectResponse(f"/login?next={quote(nxt)}", status_code=303)

    @app.get("/login", response_class=HTMLResponse)
    def login_page(request: Request, next: str = "/", error: str = ""):
        return render(request, "login.html", next=safe_next(next),
                      error=error, auth_on=bool(stored))

    @app.post("/login")
    def login(request: Request, password: str = Form(...), next: str = Form("/")):
        ip = request.client.host if request.client else "?"
        target = safe_next(next)
        if not stored:
            return RedirectResponse("/", status_code=303)
        if limiter.blocked(ip):
            return RedirectResponse(f"/login?error={quote('Too many attempts. Wait 30 seconds.')}&next={quote(target)}",
                                    status_code=303)
        if not check_password(password, stored):
            limiter.fail(ip)
            time.sleep(0.5)
            return RedirectResponse(f"/login?error={quote('Wrong password.')}&next={quote(target)}", status_code=303)
        limiter.ok(ip)
        resp = RedirectResponse(target, status_code=303)
        secure = request.url.scheme == "https" or (settings.public_url or "").startswith("https://")
        resp.set_cookie(COOKIE, make_session(conn), max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
                        secure=secure)
        return resp

    @app.post("/logout")
    def logout(request: Request, everywhere: str = Form("")):
        # Signing everyone out rotates the session secret: only someone signed in may do that.
        if everywhere and valid_session(conn, request.cookies.get(COOKIE)):
            sign_out_everywhere(conn)
        resp = RedirectResponse("/login", status_code=303)
        resp.delete_cookie(COOKIE)
        return resp
