"""Minimal Delta Exchange India REST client (v2).

Auth (docs.delta.exchange): signature = HMAC_SHA256(secret, method + timestamp + path + query + body),
hex digest; headers api-key, timestamp, signature, User-Agent. Signatures expire after 5 seconds, so the
client keeps an offset to the server clock (taken from the HTTP Date header).

Safety: GET requests are retried on network errors / 429 / 5xx. Order-placing requests are NOT
retried blindly; the broker re-checks by client_order_id instead, so an order is never sent twice.
"""
import hashlib
import hmac
import json
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode

import requests

from algo.settings import BASE_URLS

USER_AGENT = "delta-algo-btc4h/1.0 (python-requests)"


class DeltaAPIError(Exception):
    def __init__(self, message, status=None, code=None, payload=None):
        super().__init__(message)
        self.status, self.code, self.payload = status, code, payload


class DeltaNetworkError(DeltaAPIError):
    """The request may or may not have reached the exchange."""


def sign(secret, message):
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


class DeltaClient:
    def __init__(self, env="live", api_key="", api_secret="", timeout=(5, 20), session=None):
        if env not in BASE_URLS:
            raise ValueError(f"env must be one of {list(BASE_URLS)}")
        self.env = env
        self.base = BASE_URLS[env]
        self.key, self.secret = api_key, api_secret
        self.timeout = timeout
        self.s = session or requests.Session()
        self.clock_offset = 0.0
        self._synced = False

    @property
    def has_keys(self):
        return bool(self.key and self.secret)

    # ------------------------------------------------------------------ core
    def sync_clock(self):
        r = self.s.get(self.base + "/v2/products/BTCUSD", headers={"User-Agent": USER_AGENT}, timeout=self.timeout)
        if "Date" in r.headers:
            server = parsedate_to_datetime(r.headers["Date"]).timestamp()
            off = server - time.time()
            self.clock_offset = off if abs(off) > 1.5 else 0.0
        self._synced = True
        return self.clock_offset

    def prehash(self, method, ts, path, query, body):
        return method + ts + path + (("?" + query) if query else "") + body

    def request(self, method, path, params=None, body=None, auth=False, retries=None):
        method = method.upper()
        params = {k: v for k, v in (params or {}).items() if v is not None}
        query = urlencode(params)
        payload = json.dumps(body, separators=(",", ":")) if body is not None else ""
        url = self.base + path + (("?" + query) if query else "")
        if retries is None:
            retries = 3 if method == "GET" else 0
        if auth and not self.has_keys:
            raise DeltaAPIError(f"API key/secret for {self.env} are not set in .env", code="no_keys")
        if auth and not self._synced:
            try:
                self.sync_clock()
            except requests.RequestException:
                pass
        attempt, resynced = 0, False
        while True:
            headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
            if payload:
                headers["Content-Type"] = "application/json"
            if auth:
                ts = str(int(time.time() + self.clock_offset))
                headers.update({"api-key": self.key, "timestamp": ts,
                                "signature": sign(self.secret, self.prehash(method, ts, path, query, payload))})
            try:
                r = self.s.request(method, url, data=payload or None, headers=headers, timeout=self.timeout)
            except requests.RequestException as e:
                if attempt < retries:
                    attempt += 1
                    time.sleep(min(8, 2 ** attempt))
                    continue
                raise DeltaNetworkError(f"{method} {path}: network error {e.__class__.__name__}") from e

            if r.status_code == 429 or r.status_code >= 500:
                if attempt < retries:
                    attempt += 1
                    wait = int(r.headers.get("X-RATE-LIMIT-RESET", "0") or 0) / 1000 or min(8, 2 ** attempt)
                    time.sleep(min(wait, 30))
                    continue
            try:
                data = r.json()
            except ValueError:
                data = {"success": False, "error": {"code": f"http_{r.status_code}", "text": r.text[:300]}}

            err = data.get("error") if isinstance(data, dict) else None
            code = (err.get("code") if isinstance(err, dict) else err) if err else None
            if auth and not resynced and (code == "SignatureExpired" or data.get("error") == "SignatureExpired"):
                resynced = True
                self.sync_clock()
                continue
            if r.status_code >= 400 or (isinstance(data, dict) and data.get("success") is False):
                msg = data.get("message") or (err.get("message") if isinstance(err, dict) else None) or code or r.text[:200]
                raise DeltaAPIError(f"{method} {path} -> HTTP {r.status_code}: {msg} {json.dumps(err) if err else ''}".strip(),
                                    status=r.status_code, code=code, payload=data)
            return data

    # --------------------------------------------------------------- public
    def get_product(self, symbol):
        return self.request("GET", f"/v2/products/{symbol}")["result"]

    def get_ticker(self, symbol):
        return self.request("GET", f"/v2/tickers/{symbol}")["result"]

    def get_candles(self, symbol, resolution, start, end):
        return self.request("GET", "/v2/history/candles",
                            params=dict(resolution=resolution, symbol=symbol, start=int(start), end=int(end)))["result"]

    # -------------------------------------------------------------- private
    def get_wallet(self):
        return self.request("GET", "/v2/wallet/balances", auth=True)

    def get_position(self, product_id):
        return self.request("GET", "/v2/positions", params=dict(product_id=product_id), auth=True)["result"]

    def get_open_orders(self, product_id):
        return self.request("GET", "/v2/orders", params=dict(product_ids=product_id, states="open,pending"), auth=True)["result"]

    def get_order(self, order_id):
        return self.request("GET", f"/v2/orders/{order_id}", auth=True)["result"]

    def get_order_by_client_id(self, client_oid):
        return self.request("GET", f"/v2/orders/client_order_id/{client_oid}", auth=True)["result"]

    def get_fills(self, product_id, start_us=None):
        return self.request("GET", "/v2/fills", params=dict(product_ids=product_id, start_time=start_us, page_size=50), auth=True)["result"]

    def set_leverage(self, product_id, leverage):
        return self.request("POST", f"/v2/products/{product_id}/orders/leverage", body={"leverage": str(leverage)}, auth=True)["result"]

    def place_order(self, body):
        return self.request("POST", "/v2/orders", body=body, auth=True)["result"]

    def edit_order(self, body):
        return self.request("PUT", "/v2/orders", body=body, auth=True)["result"]

    def place_position_bracket(self, body):
        return self.request("POST", "/v2/orders/bracket", body=body, auth=True)

    def cancel_all(self, product_id):
        return self.request("DELETE", "/v2/orders/all", body={"product_id": product_id}, auth=True, retries=2)
