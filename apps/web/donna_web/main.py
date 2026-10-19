"""Production web process: dark legal shell talking only to the API."""

from __future__ import annotations

import html
import os
from typing import Any

import httpx
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from donna_shared.version import __version__
from donna_shared.config import ConfigError, load_config

APP_NAME = "donna-web"
BEARER_COOKIE = "donna_web_bearer"

CSS = """
:root {
  --bg: #0c0e10; --surface: #14171c; --elevated: #1b1f26; --fg: #ecece8;
  --muted: #8b8d92; --faint: #6a6d73; --primary: #c5c9d0; --border: #2a2e35;
  --paper: #e8e4d9; --ink: #1a1916; --ok: #7d9a7e; --danger: #c45c4a;
  --sans: "Segoe UI", "Helvetica Neue", ui-sans-serif, system-ui, sans-serif;
  --display: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, serif;
}
* { box-sizing: border-box; }
html, body { margin: 0; min-height: 100%; background: var(--bg); color: var(--fg); font-family: var(--sans); }
a { color: inherit; text-decoration: none; }
header.top { border-bottom: 1px solid var(--border); background: rgba(12,14,16,0.95); }
.inner { max-width: 72rem; margin: 0 auto; padding: 0.9rem 1.5rem; display: flex; align-items: center; gap: 1rem; }
.wordmark { font-family: var(--display); font-size: 1.25rem; display: flex; align-items: center; gap: 0.5rem; }
.mark { width: 2rem; height: 2rem; display: grid; place-items: center; border: 1px solid var(--border); border-radius: 6px; background: var(--elevated); }
nav a { height: 2.5rem; display: inline-flex; align-items: center; padding: 0 0.75rem; border-radius: 10px; color: var(--muted); font-size: 0.9rem; }
nav a:hover, nav a.on { background: var(--elevated); color: var(--fg); }
.badge { border: 1px solid var(--border); color: var(--ok); font-size: 0.7rem; letter-spacing: 0.14em; text-transform: uppercase; padding: 0.25rem 0.55rem; border-radius: 999px; margin-left: auto; }
main { max-width: 72rem; margin: 0 auto; padding: 1.5rem 1.5rem 4rem; }
.kicker { color: var(--faint); font-size: 0.72rem; letter-spacing: 0.2em; text-transform: uppercase; }
h1 { font-family: var(--display); font-weight: 400; letter-spacing: -0.02em; margin: 0.4rem 0 1rem; }
.lede, .muted { color: var(--muted); max-width: 40rem; line-height: 1.55; }
.grid { display: grid; gap: 1rem; margin-top: 1.5rem; }
@media (min-width: 48rem) { .grid-3 { grid-template-columns: repeat(3, 1fr); } }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: 16px; padding: 1.25rem; }
.card h2 { font-size: 1rem; margin: 0 0 0.4rem; }
.btn { height: 2.75rem; padding: 0 1rem; border-radius: 10px; border: 1px solid var(--border); background: var(--elevated); color: var(--fg); font: inherit; }
.btn.primary { background: var(--primary); color: var(--bg); border-color: transparent; }
.field { display: flex; flex-direction: column; gap: 0.35rem; color: var(--muted); font-size: 0.9rem; margin-bottom: 0.85rem; }
.field input, .field textarea { height: 2.75rem; border-radius: 10px; border: 1px solid var(--border); background: var(--elevated); padding: 0 0.75rem; color: var(--fg); font: inherit; }
.field textarea { height: 6rem; padding: 0.6rem 0.75rem; }
.tabs { display: flex; flex-wrap: wrap; gap: 0.5rem; margin: 1rem 0; }
.tab { height: 2.5rem; padding: 0 1rem; border-radius: 10px; border: 1px solid var(--border); color: var(--muted); display: inline-flex; align-items: center; }
.tab.on { background: var(--primary); color: var(--bg); border-color: transparent; }
.paper { background: var(--paper); color: var(--ink); border-radius: 16px; padding: 1.25rem; min-height: 10rem; }
.danger { color: var(--danger); }
.faint { color: var(--faint); font-size: 0.8rem; }
.row { display: flex; gap: 0.75rem; flex-wrap: wrap; align-items: center; }
a.pin { display: inline-block; margin: 0.25rem 0.25rem 0 0; padding: 0.2rem 0.55rem; border: 1px solid var(--border); border-radius: 999px; font-size: 0.8rem; color: var(--fg); background: var(--elevated); }
a.pin:hover, a.pin.on { background: var(--primary); color: var(--bg); border-color: transparent; }
mark.hl { background: #f3e0a3; color: var(--ink); padding: 0 0.1em; }
.chunk { margin-top: 0.85rem; }
footer { max-width: 72rem; margin: 0 auto; padding: 1rem 1.5rem 2rem; color: var(--faint); font-size: 0.8rem; }
"""


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def _api_internal_url(cfg: dict) -> str:
    explicit = os.environ.get("APP__API_INTERNAL_URL", "").strip()
    if explicit:
        return explicit.rstrip("/")
    app = cfg.get("app") or {}
    host = str(app.get("api_host") or "").strip()
    port = app.get("api_port") or 8080
    if not host:
        raise ConfigError("app.api_host is required for the health proxy")
    return f"http://{host}:{port}"


def _layout(title: str, body: str, path: str = "/", user: dict | None = None, model: str = "") -> str:
    nav = [
        ("/", "Home"),
        ("/matters", "Matters"),
        ("/agents", "Agents"),
        ("/skills", "Skills"),
        ("/workflows", "Workflows"),
        ("/connectors", "Connectors"),
        ("/history", "History"),
        ("/admin", "Admin"),
    ]
    links = "".join(
        f'<a href="{href}" class="{"on" if path == href or (href != "/" and path.startswith(href)) else ""}">{label}</a>'
        for href, label in nav
    )
    who = _esc(user.get("display_name") or user.get("email")) if user else '<a href="/login">Sign in</a>'
    model_line = f'<p class="faint">Thread model: {_esc(model or "unconfigured")}</p>' if model or path.startswith("/matters/") else ""
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>{_esc(title)} · Donna</title>
  <style>{CSS}</style>
</head>
<body>
  <header class="top"><div class="inner">
    <a class="wordmark" href="/"><span class="mark">§</span>Donna</a>
    <nav>{links}</nav>
    <span class="badge">Private</span>
    <span class="faint">{who}</span>
  </div></header>
  <main>{body}{model_line}</main>
  <footer>Control plane is the API. The browser never talks to models or S3. Apache-2.0. No telemetry.</footer>
</body>
</html>"""


def create_app() -> FastAPI:
    app = FastAPI(title="Donna Web", version=__version__, docs_url=None, redoc_url=None)

    def api_url() -> str:
        return _api_internal_url(load_config())

    def token_of(request: Request) -> str:
        return request.cookies.get(BEARER_COOKIE) or ""

    def api_get(request: Request, path: str) -> httpx.Response:
        headers = {}
        tok = token_of(request)
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        with httpx.Client(timeout=8.0) as client:
            return client.get(api_url() + path, headers=headers)

    def api_bytes(request: Request, path: str, timeout: float = 30.0) -> httpx.Response:
        headers = {}
        tok = token_of(request)
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        with httpx.Client(timeout=timeout) as client:
            return client.get(api_url() + path, headers=headers)

    def api_post(request: Request, path: str, json: dict | None = None) -> httpx.Response:
        headers = {"Content-Type": "application/json"}
        tok = token_of(request)
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        with httpx.Client(timeout=20.0) as client:
            return client.post(api_url() + path, headers=headers, json=json or {})

    def api_put(request: Request, path: str, json: dict | None = None) -> httpx.Response:
        headers = {"Content-Type": "application/json"}
        tok = token_of(request)
        if tok:
            headers["Authorization"] = f"Bearer {tok}"
        with httpx.Client(timeout=20.0) as client:
            return client.put(api_url() + path, headers=headers, json=json or {})

    def me(request: Request) -> dict | None:
        tok = token_of(request)
        if not tok:
            return None
        try:
            r = api_get(request, "/v1/auth/me")
            if r.status_code == 200:
                return r.json().get("user")
        except Exception:
            return None
        return None

    @app.get("/health")
    def health() -> JSONResponse:
        try:
            cfg = load_config()
        except ConfigError:
            return JSONResponse({"status": "unhealthy", "service": APP_NAME, "error": "config"}, status_code=503)
        url = _api_internal_url(cfg)
        try:
            from donna_shared.egress import assert_allowed

            assert_allowed(url, cfg)
        except Exception:
            return JSONResponse({"status": "unhealthy", "service": APP_NAME, "error": "egress"}, status_code=503)
        try:
            with httpx.Client(timeout=3.0) as client:
                upstream = client.get(f"{url}/health")
            body = upstream.json()
            return JSONResponse(body, status_code=upstream.status_code)
        except Exception:
            return JSONResponse({"status": "ok", "service": APP_NAME, "api": "unreachable"}, status_code=200)

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> str:
        user = me(request)
        if not user:
            body = """
            <p class="kicker">Local-first legal work</p>
            <h1>Your vault, your models, your network.</h1>
            <p class="lede">Donna is a matter-centric workspace for cited legal work. Public endpoints stay off until an administrator allowlists them.</p>
            <p><a class="btn primary" href="/login">Sign in</a></p>
            <div class="grid grid-3">
              <article class="card"><h2>Vault</h2><p class="muted">Files live in your object store. Metadata in Postgres.</p></article>
              <article class="card"><h2>Chief of Staff</h2><p class="muted">Chat with a coordinator. Workers may be idle.</p></article>
              <article class="card"><h2>Fail-closed egress</h2><p class="muted">If a destination is not on the allowlist, the call is denied.</p></article>
            </div>"""
            return _layout("Donna", body, "/", None)
        body = f"""
        <p class="kicker">Workspace</p>
        <h1>Home</h1>
        <p class="muted">Signed in as {_esc(user.get("email"))}. Open a matter for Files and Assistant.</p>
        <div class="grid grid-3">
          <a class="card" href="/matters"><h2>Matters</h2><p class="muted">Vault, assistant, members</p></a>
          <a class="card" href="/agents"><h2>Agents</h2><p class="muted">Chief of Staff and idle workers</p></a>
          <a class="card" href="/admin"><h2>Admin</h2><p class="muted">Users, groups, providers</p></a>
        </div>"""
        return _layout("Home", body, "/", user)

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request, error: str = "") -> str:
        err = f'<p class="danger">{_esc(error)}</p>' if error else ""
        body = f"""
        <p class="kicker">Private</p>
        <h1>Sign in</h1>
        {err}
        <form method="post" action="/login" class="card" style="max-width:24rem">
          <label class="field">Email<input name="email" type="email" required /></label>
          <label class="field">Password<input name="password" type="password" required minlength="8" /></label>
          <button class="btn primary" type="submit">Sign in</button>
        </form>
        <h2 class="kicker" style="margin-top:2rem">Register</h2>
        <form method="post" action="/register" class="card" style="max-width:24rem">
          <label class="field">Email<input name="email" type="email" required /></label>
          <label class="field">Password<input name="password" type="password" required minlength="8" /></label>
          <label class="field">Display name<input name="display_name" /></label>
          <button class="btn" type="submit">Create account</button>
        </form>"""
        return _layout("Sign in", body, "/login", None)

    def _set_bearer(response: RedirectResponse, token: str, cfg: dict) -> RedirectResponse:
        auth = cfg.get("auth") or {}
        hours = int(auth.get("session_hours") or 12)
        response.set_cookie(
            BEARER_COOKIE,
            token,
            httponly=True,
            samesite=str(auth.get("cookie_samesite") or "lax"),
            secure=bool(auth.get("cookie_secure")),
            max_age=hours * 3600,
            path="/",
        )
        return response

    @app.post("/login")
    def login(email: str = Form(...), password: str = Form(...)) -> RedirectResponse:
        cfg = load_config()
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.post(api_url() + "/v1/auth/token", json={"email": email, "password": password})
        except Exception:
            return RedirectResponse("/login?error=api_unreachable", status_code=303)
        if r.status_code != 200:
            return RedirectResponse("/login?error=invalid_credentials", status_code=303)
        token = r.json()["token"]
        return _set_bearer(RedirectResponse("/matters", status_code=303), token, cfg)

    @app.post("/register")
    def register(
        email: str = Form(...),
        password: str = Form(...),
        display_name: str = Form(""),
    ) -> RedirectResponse:
        cfg = load_config()
        try:
            with httpx.Client(timeout=10.0) as client:
                r = client.post(
                    api_url() + "/v1/auth/register",
                    json={"email": email, "password": password, "display_name": display_name},
                )
                if r.status_code not in {200, 409}:
                    return RedirectResponse("/login?error=register_failed", status_code=303)
                t = client.post(api_url() + "/v1/auth/token", json={"email": email, "password": password})
        except Exception:
            return RedirectResponse("/login?error=api_unreachable", status_code=303)
        if t.status_code != 200:
            return RedirectResponse("/login?error=register_failed", status_code=303)
        return _set_bearer(RedirectResponse("/matters", status_code=303), t.json()["token"], cfg)

    @app.post("/logout")
    def logout(request: Request) -> RedirectResponse:
        try:
            api_post(request, "/v1/auth/logout")
        except Exception:
            pass
        resp = RedirectResponse("/", status_code=303)
        resp.delete_cookie(BEARER_COOKIE, path="/")
        return resp

    @app.get("/matters", response_class=HTMLResponse)
    def matters(request: Request) -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        r = api_get(request, "/v1/matters")
        items = r.json().get("matters", []) if r.status_code == 200 else []
        cards = "".join(
            f'<a class="card" href="/matters/{_esc(m["id"])}"><h2>{_esc(m["title"])}</h2><p class="muted">{_esc(m.get("client_name") or m.get("status"))}</p></a>'
            for m in items
        ) or '<p class="muted">No matters yet.</p>'
        body = f"""
        <p class="kicker">Workspace</p>
        <h1>Matters</h1>
        <form method="post" action="/matters" class="row">
          <label class="field" style="margin:0"><span class="faint">Title</span><input name="title" required /></label>
          <button class="btn primary" type="submit">Create</button>
        </form>
        <div class="grid grid-3">{cards}</div>"""
        return HTMLResponse(_layout("Matters", body, "/matters", user))

    @app.post("/matters")
    def create_matter(request: Request, title: str = Form(...)) -> RedirectResponse:
        if not me(request):
            return RedirectResponse("/login", status_code=303)
        api_post(request, "/v1/matters", {"title": title})
        return RedirectResponse("/matters", status_code=303)

    @app.get("/matters/{matter_id}", response_class=HTMLResponse)
    def matter_page(
        request: Request,
        matter_id: str,
        tab: str = "files",
        file: str = "",
        chunk: str = "",
        ordinal: int | None = None,
        locator: str = "",
        start: int | None = None,
        end: int | None = None,
    ) -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        r = api_get(request, f"/v1/matters/{matter_id}")
        if r.status_code != 200:
            return HTMLResponse(_layout("Matter", '<p class="danger">Matter not found.</p>', "/matters", user), status_code=404)
        data = r.json()
        m = data["matter"]
        tabs = ["files", "assistant", "review", "outputs", "runs", "members"]
        tab_html = "".join(
            f'<a class="tab {"on" if tab == t else ""}" href="/matters/{_esc(matter_id)}?tab={t}">{t.title()}</a>'
            for t in tabs
        )
        convos = data.get("conversations") or []
        model_name = convos[0]["model_name"] if convos else "unconfigured"
        panel = ""
        def _pin_href(pin: dict) -> str:
            fid = pin.get("file_id") or file
            href = f"/matters/{_esc(matter_id)}?tab=files&file={_esc(fid)}"
            if pin.get("chunk_id"):
                href += f"&chunk={_esc(pin.get('chunk_id'))}"
            href += f"&ordinal={int(pin.get('ordinal') or 0)}"
            if pin.get("locator"):
                href += f"&locator={_esc(pin.get('locator'))}"
            if pin.get("start") is not None:
                href += f"&start={_esc(pin.get('start'))}"
            if pin.get("end") is not None:
                href += f"&end={_esc(pin.get('end'))}"
            return href

        def _pin_label(pin: dict) -> str:
            label = f"{pin.get('filename') or 'vault'} {pin.get('locator') or ''}".strip()
            if pin.get("start") is not None and pin.get("end") is not None:
                label += f" [{pin.get('start')}:{pin.get('end')}]"
            elif pin.get("ordinal") is not None:
                label += f" chunk {pin.get('ordinal')}"
            return label.strip()

        if tab == "files":
            files = data.get("files") or []
            rows = "".join(
                f'<li><a class="pin {"on" if file and file == f.get("id") else ""}" href="/matters/{_esc(matter_id)}?tab=files&file={_esc(f["id"])}">{_esc(f["filename"])}</a> <span class="faint">{f.get("byte_size")} bytes</span></li>'
                for f in files
            ) or "<li class='muted'>No files. Uploads go to MinIO via the API.</li>"
            preview = ""
            if file:
                qs = [f"chunk_id={chunk}"] if chunk else []
                if ordinal is not None:
                    qs.append(f"ordinal={ordinal}")
                if locator:
                    qs.append(f"locator={locator}")
                if start is not None:
                    qs.append(f"start={start}")
                if end is not None:
                    qs.append(f"end={end}")
                path = f"/v1/files/{file}/span"
                if qs:
                    path += "?" + "&".join(qs)
                span_r = api_get(request, path)
                if span_r.status_code == 200:
                    body = span_r.json()
                    raw = body.get("text") or body.get("span") or ""
                    s = body.get("start")
                    e = body.get("end")
                    if isinstance(s, int) and isinstance(e, int) and 0 <= s <= e <= len(raw):
                        shown = _esc(raw[:s]) + "<mark class='hl'>" + _esc(raw[s:e]) + "</mark>" + _esc(raw[e:])
                    else:
                        shown = _esc(raw)
                    loc = body.get("locator") or locator or ""
                    preview = (
                        f"<article class='paper chunk'><p class='faint'>{_esc(body.get('filename'))} ? "
                        f"{_esc(loc)} ? chunk { _esc(body.get('ordinal')) }</p>"
                        f"<div style='white-space:pre-wrap'>{shown or '<span class=muted>No chunk text in Postgres for this pin.</span>'}</div></article>"
                    )
                else:
                    preview = "<p class='danger'>Could not load vault span from the API (Postgres chunks only; no extra object-store call).</p>"
            panel = f"<ul>{rows}</ul>{preview}<p class='faint'>The browser does not talk to S3. Citation pins jump to vault text already in Postgres.</p>"
        elif tab == "assistant":
            thread = ""
            if convos:
                cid = convos[0].get("id")
                mr = api_get(request, f"/v1/conversations/{cid}/messages")
                if mr.status_code == 200:
                    for msg in mr.json().get("messages") or []:
                        pins = ""
                        for c in msg.get("citations") or []:
                            if not c.get("file_id"):
                                continue
                            pins += f'<a class="pin" href="{_pin_href(c)}">{_esc(_pin_label(c))}</a>'
                        thread += (
                            f'<article class="card" style="margin-top:0.75rem"><p class="kicker">{_esc(msg.get("role"))}</p>'
                            f'<div class="paper" style="white-space:pre-wrap">{_esc(msg.get("content"))}</div>{pins}</article>'
                        )
            panel = f"""
            <p class="muted">You always chat with Chief of Staff. Model on this thread: {_esc(model_name)}.</p>
            <form method="post" action="/matters/{_esc(matter_id)}/chat">
              <label class="field">Message<textarea name="text" required></textarea></label>
              <button class="btn primary" type="submit">Send to CoS</button>
            </form>
            {thread or '<p class="faint">No turns yet. Cited answers pin into the Files tab.</p>'}
            <p class="faint">If inference.base_url is empty the API returns 503 and does not call a public host.</p>"""
        elif tab == "review":
            tables = api_get(request, f"/v1/matters/{matter_id}/review-tables")
            items = tables.json().get("tables", []) if tables.status_code == 200 else []
            cards = []
            for tbl in items:
                pins = ""
                detail = api_get(request, f"/v1/review-tables/{tbl.get('id')}")
                rows_data = ((detail.json().get("table") or {}).get("rows") if detail.status_code == 200 else None) or []
                for rw in rows_data:
                    pin = rw.get("pin") or {"file_id": rw.get("file_id"), "locator": rw.get("locator") or ""}
                    if pin.get("file_id"):
                        pins += f'<a class="pin" href="{_pin_href(pin)}">{_esc(pin.get("locator") or rw.get("field_key") or "file")}</a>'
                tid = tbl.get("id") or ""
                cards.append(
                    f'<article class="card"><h2>{_esc(tbl.get("name"))}</h2>'
                    f'<p class="faint">columns: {_esc(", ".join(c.get("key","") for c in tbl.get("schema") or []))}</p>'
                    f'{pins}'
                    f'<p><a class="btn" href="/matters/{_esc(matter_id)}/review-tables/{_esc(tid)}/export">Export CSV</a></p></article>'
                )
            cards = "".join(cards) or '<p class="muted">No review tables yet.</p>'
            panel = f"""
            <p class="muted">Review tables. Column schema is stored with the table. Run is a stub that does not call a public model host.</p>
            <form method="post" action="/matters/{_esc(matter_id)}/review-tables">
              <label class="field">Name<input name="name" value="Playbook" required /></label>
              <label class="field">Schema JSON<textarea name="schema">[{{"key":"party","label":"Party","type":"text"}},{{"key":"date","label":"Date","type":"text"}}]</textarea></label>
              <button class="btn primary" type="submit">Create table</button>
            </form>
            <div class="grid">{cards}</div>"""
        elif tab == "outputs":
            outs = data.get("outputs") or []
            rows = "".join(
                f'<li>{_esc(o["filename"])} <a class="btn" href="/matters/{_esc(matter_id)}/outputs/{_esc(o["id"])}/docx">Download Word</a></li>'
                for o in outs
            ) or "<li class='muted'>No outputs.</li>"
            panel = (
                f"<p class='muted'>Finished Word files download through Donna /v1 (object-store bytes, not a public bucket).</p>"
                f"<p><a class='btn' href='/matters/{_esc(matter_id)}/exports/docx?mode=answer'>Download latest answer as Word</a></p>"
                f"<ul>{rows}</ul>"
            )
        elif tab == "runs":
            runs = data.get("runs") or []
            rows = "".join(f'<li>{_esc(r0.get("summary"))} · {_esc(r0.get("status"))}</li>' for r0 in runs) or "<li class='muted'>No runs.</li>"
            panel = f"<ul>{rows}</ul>"
        else:
            members = data.get("members") or {}
            panel = f"<p class='muted'>Owner {_esc(members.get('owner_id'))}</p><pre class='faint'>{_esc(members)}</pre>"
        body = f"""
        <p class="kicker">Matter</p>
        <h1>{_esc(m["title"])}</h1>
        <p class="muted">{_esc(m.get("client_name") or "")} · {_esc(m.get("status"))}</p>
        <div class="tabs">{tab_html}</div>
        <div class="card">{panel}</div>"""
        return HTMLResponse(_layout(m["title"], body, f"/matters/{matter_id}", user, model_name))

    def _proxy_download(request: Request, path: str) -> Response:
        r = api_bytes(request, path)
        media = r.headers.get("content-type") or "application/octet-stream"
        disp = r.headers.get("content-disposition") or "attachment"
        if r.status_code >= 400:
            return HTMLResponse(
                _layout("Download", f'<p class="danger">{_esc(r.text[:800])}</p>', "/matters", me(request)),
                status_code=r.status_code,
            )
        return Response(content=r.content, media_type=media, headers={"Content-Disposition": disp})

    @app.get("/matters/{matter_id}/outputs/{output_id}/docx")
    def matter_output_docx(request: Request, matter_id: str, output_id: str) -> Response:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        return _proxy_download(request, f"/v1/outputs/{output_id}/docx")

    @app.get("/matters/{matter_id}/review-tables/{table_id}/export")
    def matter_review_export(request: Request, matter_id: str, table_id: str) -> Response:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        return _proxy_download(request, f"/v1/review-tables/{table_id}/export")

    @app.get("/matters/{matter_id}/exports/docx")
    def matter_export_docx(request: Request, matter_id: str, mode: str = "output") -> Response:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        return _proxy_download(request, f"/v1/matters/{matter_id}/exports/docx?mode={mode}")

    @app.post("/matters/{matter_id}/chat")
    def matter_chat(request: Request, matter_id: str, text: str = Form(...)) -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        r = api_post(request, f"/v1/matters/{matter_id}/chat", {"text": text})
        if r.status_code == 503:
            msg = r.json().get("detail") if r.headers.get("content-type", "").startswith("application/json") else r.text
            body = f'<p class="danger">{_esc(msg)}</p><p><a href="/matters/{_esc(matter_id)}?tab=assistant">Back</a></p>'
            return HTMLResponse(_layout("Assistant", body, f"/matters/{matter_id}", user), status_code=503)
        body = f'<p class="muted">Turn submitted ({r.status_code}).</p><p><a href="/matters/{_esc(matter_id)}?tab=assistant">Back to Assistant</a></p>'
        return HTMLResponse(_layout("Assistant", body, f"/matters/{matter_id}", user))

    @app.get("/agents", response_class=HTMLResponse)
    def agents(request: Request) -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        r = api_get(request, "/v1/agents")
        rows = r.json().get("agents", []) if r.status_code == 200 else []
        cards = "".join(
            f'<article class="card"><h2>{_esc(a["name"])}</h2><p class="muted">{_esc(a["kind"])} · idle={a.get("idle")} · model={_esc(a.get("model_name") or "unconfigured")}</p></article>'
            for a in rows
        )
        body = f'<p class="kicker">Runtime</p><h1>Agents</h1><p class="muted">Chief of Staff is required. Workers may stay idle.</p><div class="grid grid-3">{cards}</div>'
        return HTMLResponse(_layout("Agents", body, "/agents", user))

    @app.get("/skills", response_class=HTMLResponse)
    def skills(request: Request) -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        r = api_get(request, "/v1/skills")
        rows = r.json().get("skills", []) if r.status_code == 200 else []
        items = "".join(
            f'<article class="card"><h2>{_esc(s["name"])}</h2><p class="muted">enabled={s.get("enabled")} closed={s.get("closed")}</p><p class="faint">{_esc(s.get("description"))}</p></article>'
            for s in rows
        )
        body = f"""
        <p class="kicker">Catalog</p>
        <h1>Skills</h1>
        <p class="muted">CRUD plus SKILL.md import/export. Web search stays disabled and cannot run without admin+egress.</p>
        <form method="post" action="/skills" class="card" style="max-width:28rem">
          <label class="field">Slug<input name="slug" required /></label>
          <label class="field">Name<input name="name" required /></label>
          <label class="field">Body<textarea name="body"></textarea></label>
          <button class="btn primary" type="submit">Create skill</button>
        </form>
        <div class="grid grid-3">{items}</div>"""
        return HTMLResponse(_layout("Skills", body, "/skills", user))

    @app.post("/skills")
    def create_skill_web(request: Request, slug: str = Form(...), name: str = Form(...), body: str = Form("")) -> RedirectResponse:
        if not me(request):
            return RedirectResponse("/login", status_code=303)
        api_post(request, "/v1/skills", {"slug": slug, "name": name, "body": body, "enabled": True, "closed": True})
        return RedirectResponse("/skills", status_code=303)

    @app.get("/admin", response_class=HTMLResponse)
    def admin(request: Request) -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        providers = api_get(request, "/v1/admin/providers")
        settings = api_get(request, "/v1/admin/settings")
        egress = api_get(request, "/v1/admin/egress")
        users = api_get(request, "/v1/admin/users")
        s3 = api_get(request, "/v1/admin/s3")
        vector = api_get(request, "/v1/admin/vector")
        audit = api_get(request, "/v1/admin/audit")
        connectors = api_get(request, "/v1/admin/connectors")
        plist = providers.json().get("providers", []) if providers.status_code == 200 else []
        elist = egress.json() if egress.status_code == 200 else {}
        ulist = users.json().get("users", []) if users.status_code == 200 else []
        s3b = s3.json().get("s3") if s3.status_code == 200 else None
        vec = vector.json().get("vector") if vector.status_code == 200 else None
        evs = audit.json().get("events", []) if audit.status_code == 200 else []
        clist = connectors.json().get("connectors", []) if connectors.status_code == 200 else []
        srows = settings.json() if settings.status_code == 200 else {}
        pcards = "".join(
            f'<article class="card"><h2>{_esc(p.get("name"))}</h2><p class="faint">{_esc(p.get("base_url") or "no base_url")}</p></article>'
            for p in plist
        ) or '<p class="muted">No providers. Empty inference.base_url by default. Discover is private-allowlist only.</p>'
        ucards = "".join(
            f'<li>{_esc(u.get("email"))} · {_esc(", ".join(u.get("roles") or []))}</li>' for u in ulist
        ) or "<li class='muted'>No users listed (need app_admin).</li>"
        acards = "".join(
            f'<li>{_esc(e.get("action"))} · {_esc(e.get("entity"))}</li>' for e in evs[:8]
        ) or "<li class='muted'>No audit events.</li>"
        body = f"""
        <p class="kicker">Control plane</p>
        <h1>Admin</h1>
        <p class="muted">UI talks only to the API. Discover refuses public OpenAI. S3 PUT/GET test must pass egress.</p>
        <div class="grid grid-3">
          <article class="card"><h2>Providers</h2>{pcards}</article>
          <article class="card"><h2>Egress</h2><p class="muted">allow_public={_esc(elist.get("allow_public_endpoints"))}</p><p class="faint">allowlist={_esc(elist.get("allowlist"))}</p></article>
          <article class="card"><h2>Object store</h2><p class="muted">{_esc((s3b or {}).get("endpoint") or "unconfigured")}</p></article>
          <article class="card"><h2>Vector</h2><p class="muted">{_esc((vec or {}).get("driver") or "unconfigured")} · {_esc((vec or {}).get("url") or "")}</p></article>
          <article class="card"><h2>Users / RBAC</h2><ul>{ucards}</ul></article>
          <article class="card"><h2>System</h2><p class="muted">inference_configured={_esc(srows.get("inference_configured"))}</p></article>
          <article class="card"><h2>Connectors</h2><p class="muted">All off. Enable refused.</p><p class="faint">{_esc(", ".join(c.get("kind","") for c in clist) or "graph, mcp, http, web_search, fetch_url")}</p></article>
        </div>
        <h2>Audit</h2>
        <ul>{acards}</ul>"""
        return HTMLResponse(_layout("Admin", body, "/admin", user))

    @app.get("/workflows", response_class=HTMLResponse)
    def workflows_page(request: Request) -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        r = api_get(request, "/v1/workflows")
        rows = r.json().get("workflows", []) if r.status_code == 200 else []
        cards = "".join(
            f'<article class="card"><h2>{_esc(w.get("name"))}</h2><p class="faint">steps={len(w.get("steps") or [])}</p></article>'
            for w in rows
        ) or '<p class="muted">No workflows. Ordered skill procedures.</p>'
        body = f"""
        <p class="kicker">Procedures</p>
        <h1>Workflows</h1>
        <form method="post" action="/workflows" class="card" style="max-width:28rem">
          <label class="field">Name<input name="name" required /></label>
          <button class="btn primary" type="submit">Create</button>
        </form>
        <div class="grid grid-3">{cards}</div>"""
        return HTMLResponse(_layout("Workflows", body, "/workflows", user))

    @app.post("/workflows")
    def create_workflow_web(request: Request, name: str = Form(...)) -> RedirectResponse:
        if not me(request):
            return RedirectResponse("/login", status_code=303)
        api_post(
            request,
            "/v1/workflows",
            {
                "name": name,
                "enabled": True,
                "steps": [
                    {"order": 1, "skill": "search_vault"},
                    {"order": 2, "kind": "tabular_review", "schema": [{"key": "finding", "label": "Finding", "type": "text"}]},
                    {"order": 3, "skill": "write_deliverable"},
                ],
            },
        )
        return RedirectResponse("/workflows", status_code=303)


    @app.get("/connectors", response_class=HTMLResponse)
    def connectors_page(request: Request) -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        r = api_get(request, "/v1/admin/connectors")
        rows = r.json().get("connectors", []) if r.status_code == 200 else []
        items = "".join(
            f'<article class="card"><h2>{_esc(c.get("name"))}</h2>'
            f'<p class="muted">kind={_esc(c.get("kind"))} · enabled={_esc(c.get("enabled"))} · enable_allowed={_esc(c.get("enable_allowed"))}</p>'
            f'<p class="faint">{_esc(c.get("reason"))}</p></article>'
            for c in rows
        ) or '<p class="muted">Connectors stay off. Graph, MCP, generic HTTP, web_search, and fetch_url cannot be enabled.</p>'
        body = f"""
        <p class="kicker">Off</p>
        <h1>Connectors</h1>
        <p class="muted">Admin lists every connector as off. Enable is refused. There is no silent online fallback.</p>
        <div class="grid grid-3">{items}</div>"""
        return HTMLResponse(_layout("Connectors", body, "/connectors", user))

    @app.get("/history", response_class=HTMLResponse)
    def history_page(request: Request, q: str = "") -> HTMLResponse:
        user = me(request)
        if not user:
            return RedirectResponse("/login", status_code=303)
        path = "/v1/conversations"
        if q:
            path += f"?q={q}"
        r = api_get(request, path)
        rows = r.json().get("conversations", []) if r.status_code == 200 else []
        cards = "".join(
            f'<article class="card"><h2>{_esc(c.get("title"))}</h2><p class="faint">model={_esc(c.get("model_name") or "unconfigured")}</p></article>'
            for c in rows
        ) or '<p class="muted">No saved threads yet.</p>'
        body = f"""
        <p class="kicker">Persisted</p>
        <h1>Chat history</h1>
        <form method="get" action="/history" class="row">
          <label class="field" style="margin:0"><span class="faint">Search</span><input name="q" value="{_esc(q)}" /></label>
          <button class="btn" type="submit">Search</button>
        </form>
        <div class="grid grid-3">{cards}</div>"""
        return HTMLResponse(_layout("History", body, "/history", user))

    @app.post("/matters/{matter_id}/review-tables")
    def create_review_web(request: Request, matter_id: str, name: str = Form(...), schema: str = Form("[]")) -> RedirectResponse:
        if not me(request):
            return RedirectResponse("/login", status_code=303)
        import json as _json
        try:
            cols = _json.loads(schema or "[]")
        except Exception:
            cols = [{"key": "finding", "label": "Finding", "type": "text"}]
        api_post(request, f"/v1/matters/{matter_id}/review-tables", {"name": name, "schema": cols})
        return RedirectResponse(f"/matters/{matter_id}?tab=review", status_code=303)

    return app


app = create_app()
