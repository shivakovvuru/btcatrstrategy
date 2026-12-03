"""Read-only API key validation. Never places, edits or cancels orders.

Checks, in order: public API reachable -> clock offset -> authenticated wallet read (proves key, secret,
IP whitelist and Trading permission, since Delta requires Trading permission for wallet/positions/orders)
-> position read -> open-orders read -> leverage read. Each Delta error code is translated into a fix.
"""
import requests

from algo.delta_client import DeltaAPIError, DeltaClient

HINTS = {
    "invalid_api_key": "Key not found. Check for typos, or you are using a {other} key on {env}: "
                       "keys from the Delta India demo account only work on TESTNET, real-account keys only on LIVE.",
    "ip_not_whitelisted_for_api_key": "This PC's IP {ip} is not whitelisted. Add it on delta.exchange → Account → "
                                      "API Management → edit key → Whitelisted IPs (Indian IPs only).",
    "UnauthorizedApiAccess": "The key has no Trading permission. Create a key with 'Trading' enabled.",
    "Signature Mismatch": "Wrong API secret (the key exists but the secret does not match).",
    "SignatureExpired": "Your PC clock is wrong by more than 5 seconds. Turn on 'Set time automatically' in Windows.",
    "no_keys": "Enter the API key and secret.",
}


def public_ip():
    try:
        return requests.get("https://api.ipify.org?format=json", timeout=5).json().get("ip")
    except (requests.RequestException, ValueError):
        return None


def _explain(e, env, ip):
    payload = e.payload if isinstance(e.payload, dict) else {}
    err = payload.get("error") if isinstance(payload.get("error"), dict) else {}
    ctx = err.get("context") or {}
    ip = ctx.get("client_ip") or ip or "?"
    code = e.code or ""
    tmpl = HINTS.get(code) or next((v for k, v in HINTS.items() if k.lower() in str(e).lower()), None)
    other = "live" if env == "testnet" else "testnet (demo)"
    return (tmpl or "Delta rejected the request: {msg}").format(ip=ip, env=env.upper(), other=other, msg=str(e))


def validate(env, key, secret, symbol="BTCUSD", fx=85.0):
    checks = []
    ip = public_ip()
    add = lambda ok, item, detail: checks.append(dict(ok=ok, item=item, detail=detail))
    pub = DeltaClient(env)
    try:
        p = pub.get_product(symbol)
        add(True, "Delta API reachable", f"{env.upper()} {p['symbol']} (product id {p['id']}), 1 lot = {p['contract_value']} BTC")
        off = pub.sync_clock()
        add(abs(off) < 3, "PC clock", f"{off:+.1f}s vs Delta (must be within ±5s)")
    except (DeltaAPIError, requests.RequestException) as e:
        status = getattr(e, "status", None)
        if status and status >= 500:
            msg = (f"Delta {env.upper()} is temporarily unavailable (HTTP {status}). This is on Delta's side "
                   f"(maintenance/outage); your keys were not checked. Try again in a few minutes.")
        else:
            msg = f"cannot reach Delta {env.upper()}: {e}"
        add(False, "Delta API reachable", msg)
        return dict(ok=False, checks=checks, ip=ip, unavailable=bool(status and status >= 500))

    c = DeltaClient(env, (key or "").strip(), (secret or "").strip())
    try:
        w = c.get_wallet()
        rows = w.get("result") or []
        bal = next((r for r in rows if r.get("asset_symbol") in ("USD", "INR")), None)
        if bal:
            b = float(bal.get("balance") or 0)
            a = float(bal.get("available_balance") or 0)
            k = 1.0 if bal["asset_symbol"] == "INR" else fx
            add(True, "Key, secret, IP & Trading permission",
                f"authenticated · wallet {bal['asset_symbol']} {b:,.2f} (≈ ₹{b * k:,.0f}), available {a:,.2f}")
        else:
            add(True, "Key, secret, IP & Trading permission", "authenticated (no USD/INR balance row – deposit funds before trading)")
    except DeltaAPIError as e:
        add(False, "Key, secret, IP & Trading permission", _explain(e, env, ip))
        return dict(ok=False, checks=checks, ip=ip)

    pid = p["id"]
    for item, fn in (("Read position", lambda: c.get_position(pid)),
                     ("Read open orders", lambda: c.get_open_orders(pid)),
                     ("Read leverage", lambda: c.request("GET", f"/v2/products/{pid}/orders/leverage", auth=True)["result"])):
        try:
            r = fn()
            if item == "Read position":
                sz = int(float((r or {}).get("size") or 0))
                add(True, item, f"{symbol} position: {sz} lots" + (" – close it before starting the bot" if sz else ""))
            elif item == "Read open orders":
                add(True, item, f"{len(r or [])} open {symbol} order(s)")
            else:
                add(True, item, f"current {symbol} order leverage {r.get('leverage')}x")
        except DeltaAPIError as e:
            add(False, item, _explain(e, env, ip))
    return dict(ok=all(x["ok"] for x in checks), checks=checks, ip=ip)
