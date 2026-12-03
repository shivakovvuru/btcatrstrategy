"""Dashboard + control API for the algo. Start with:  python run_app.py

Security: binds to 127.0.0.1 by default; password login (DASHBOARD_PASSWORD in .env) with an HttpOnly,
SameSite=Strict session cookie; every state-changing request must carry X-Requested-With: algo.
API keys are only read from .env and are never sent to the browser.
"""
import hmac
import secrets
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from algo import keycheck
from algo.delta_client import DeltaAPIError
from algo.engine import Engine
from algo.notify import Notifier
from algo.settings import (FIELDS, STRATEGY, Settings, api_keys, env, live_allowed, mask, remove_keys,
                           save_keys, set_live_allowed)
from algo.store import Store

STATIC = Path(__file__).parent / "static"
SESSION_HOURS = 12
settings, store, notifier = Settings(), Store(), Notifier()
engine = Engine(settings, store, notifier)
SESSIONS: dict[str, float] = {}
_fail_lock = threading.Lock()


@asynccontextmanager
async def lifespan(app):
    engine.start_thread()
    yield
    engine.stop_evt.set()


app = FastAPI(title="Delta BTC 4H Algo", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


# ------------------------------------------------------------------ auth
def is_authed(request: Request):
    tok = request.cookies.get("algo_session")
    return bool(tok and SESSIONS.get(tok, 0) > time.time())


def require(request: Request, write=False):
    if not is_authed(request):
        raise HTTPException(401, "login required")
    if write and request.headers.get("x-requested-with") != "algo":
        raise HTTPException(403, "missing X-Requested-With header")


@app.exception_handler(ValueError)
async def value_error(_, e):
    return JSONResponse({"error": str(e)}, status_code=400)


@app.exception_handler(DeltaAPIError)
async def delta_error(_, e):
    return JSONResponse({"error": f"Delta API: {e}"}, status_code=502)


@app.get("/")
def index(request: Request):
    if not is_authed(request):
        return RedirectResponse("/login", status_code=303)
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/login")
def login_page():
    return FileResponse(STATIC / "login.html")


@app.post("/api/login")
def login(body: dict = Body(...)):
    pw = env("DASHBOARD_PASSWORD")
    with _fail_lock:
        ok = bool(pw) and hmac.compare_digest(str(body.get("password", "")).encode(), pw.encode())
        if not ok:
            time.sleep(1.0)                      # slow down guessing
            raise HTTPException(401, "wrong password")
    tok = secrets.token_urlsafe(32)
    SESSIONS[tok] = time.time() + SESSION_HOURS * 3600
    r = JSONResponse({"ok": True})
    r.set_cookie("algo_session", tok, httponly=True, samesite="strict", max_age=SESSION_HOURS * 3600)
    return r


@app.post("/api/logout")
def logout(request: Request):
    SESSIONS.pop(request.cookies.get("algo_session", ""), None)
    r = JSONResponse({"ok": True})
    r.delete_cookie("algo_session")
    return r


# ------------------------------------------------------------------ read
@app.get("/api/status")
def status(request: Request):
    require(request)
    st = engine.status()
    lk, _ = api_keys("live")
    tk, _ = api_keys("testnet")
    st["env"] = dict(live_key=mask(lk), testnet_key=mask(tk), live_allowed=live_allowed(),
                     telegram=notifier.enabled)
    st["fields"] = {k: dict(default=v[0], min=v[1], max=v[2], help=v[3]) for k, v in FIELDS.items()}
    st["events"] = store.events(80)
    st["trades"] = store.trades(engine.mode, 200)
    return st


# ------------------------------------------------------------------ API keys
def _key_env(body):
    e = str(body.get("env", ""))
    if e not in ("live", "testnet"):
        raise ValueError("env must be 'testnet' or 'live'")
    return e


@app.get("/api/keys")
def keys_status(request: Request):
    require(request)
    out = {}
    for e in ("testnet", "live"):
        k, s = api_keys(e)
        out[e] = dict(saved=bool(k and s), key=mask(k))
    out["live_allowed"] = live_allowed()
    return out


@app.post("/api/keys/test")
def keys_test(request: Request, body: dict = Body(...)):
    """Read-only check. Uses the key/secret in the request if given, otherwise the saved ones."""
    require(request, write=True)
    e = _key_env(body)
    key, secret = str(body.get("key") or "").strip(), str(body.get("secret") or "").strip()
    if not key and not secret:
        key, secret = api_keys(e)
    if not (key and secret):
        raise ValueError(f"enter the {e} API key and secret (nothing is saved for {e} yet)")
    res = keycheck.validate(e, key, secret, settings.get("symbol"), settings.get("fx"))
    store.event("info" if res["ok"] else "warn", f"{e} API key check ({mask(key)}): {'PASSED' if res['ok'] else 'FAILED'}")
    return res


@app.post("/api/keys/save")
def keys_save(request: Request, body: dict = Body(...)):
    require(request, write=True)
    e = _key_env(body)
    if engine.mode == e and engine.enabled:
        raise ValueError(f"stop the bot before changing the {e} keys")
    save_keys(e, str(body.get("key", "")), str(body.get("secret", "")))
    store.event("info", f"{e} API key saved ({mask(api_keys(e)[0])})")
    if engine.mode == e:
        engine.try_setup()                    # use the new keys immediately
    return {"ok": True}


@app.post("/api/keys/delete")
def keys_delete(request: Request, body: dict = Body(...)):
    require(request, write=True)
    e = _key_env(body)
    if engine.mode == e:
        raise ValueError(f"switch away from {e.upper()} mode before removing its keys")
    remove_keys(e)
    store.event("info", f"{e} API key removed")
    return {"ok": True}


@app.post("/api/live-allowed")
def live_allowed_set(request: Request, body: dict = Body(...)):
    require(request, write=True)
    on = bool(body.get("allow"))
    if on and body.get("confirm") != "ALLOW LIVE":
        raise ValueError("type ALLOW LIVE to permit real-money trading")
    if not on and engine.mode == "live":
        raise ValueError("switch out of LIVE mode first")
    set_live_allowed(on)
    store.event("warn" if on else "info", f"live trading {'ALLOWED' if on else 'disabled'}")
    return {"ok": True, "live_allowed": live_allowed()}


# ------------------------------------------------------------------ write
@app.post("/api/settings")
def save_settings(request: Request, body: dict = Body(...)):
    require(request, write=True)
    changed = settings.update(body)
    if changed:
        store.event("info", "settings changed: " + ", ".join(f"{k}={v}" for k, v in changed.items()))
    return {"ok": True, "settings": settings.all()}


@app.post("/api/bot")
def bot(request: Request, body: dict = Body(...)):
    require(request, write=True)
    engine.set_enabled(bool(body.get("on")))
    return {"ok": True, "enabled": engine.enabled}


@app.post("/api/mode")
def mode(request: Request, body: dict = Body(...)):
    require(request, write=True)
    engine.set_mode(str(body.get("mode")), str(body.get("confirm", "")))
    return {"ok": True, "mode": engine.mode}


@app.post("/api/evaluate")
def evaluate(request: Request):
    require(request, write=True)
    if not engine.enabled:
        raise ValueError("start the bot first (evaluation can place an order)")
    return {"ok": True, "signal": engine.evaluate_now()}


@app.post("/api/kill")
def kill(request: Request, body: dict = Body(...)):
    require(request, write=True)
    if body.get("confirm") != "KILL":
        raise ValueError("type KILL to confirm")
    engine.kill()
    return {"ok": True}


@app.post("/api/test-bracket")
def test_bracket(request: Request, body: dict = Body(...)):
    require(request, write=True)
    return engine.test_bracket(str(body.get("confirm", "")))


@app.get("/api/strategy")
def strategy(request: Request):
    require(request)
    return STRATEGY
