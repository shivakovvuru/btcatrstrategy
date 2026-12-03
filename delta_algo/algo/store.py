"""SQLite persistence: trades, events and key/value state. Survives restarts."""
import json
import sqlite3
import threading
import time
from algo.settings import DATA

SCHEMA = """
CREATE TABLE IF NOT EXISTS trades (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  mode TEXT NOT NULL, symbol TEXT, side INTEGER NOT NULL, signal_time INTEGER NOT NULL,
  entry_time INTEGER, entry_price REAL, stop_dist REAL, sl REAL, tp REAL, lots INTEGER,
  risk_inr REAL, equity_before REAL, client_oid TEXT, entry_order_id TEXT,
  status TEXT NOT NULL,              -- open | closed | error
  exit_time INTEGER, exit_price REAL, exit_reason TEXT, pnl_inr REAL, r_mult REAL, note TEXT,
  UNIQUE(mode, signal_time)
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL NOT NULL, level TEXT NOT NULL, msg TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS state (k TEXT PRIMARY KEY, v TEXT);
"""


class Store:
    def __init__(self, path=DATA / "bot.db"):
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        with self.lock:
            self.db.executescript(SCHEMA)
            self.db.commit()

    # ---------------------------------------------------------------- state
    def get(self, k, default=None):
        with self.lock:
            row = self.db.execute("SELECT v FROM state WHERE k=?", (k,)).fetchone()
        return json.loads(row["v"]) if row else default

    def set(self, k, v):
        with self.lock:
            self.db.execute("INSERT INTO state(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, json.dumps(v)))
            self.db.commit()

    # --------------------------------------------------------------- events
    def event(self, level, msg):
        with self.lock:
            self.db.execute("INSERT INTO events(ts,level,msg) VALUES(?,?,?)", (time.time(), level, msg))
            self.db.commit()

    def events(self, limit=100):
        with self.lock:
            rows = self.db.execute("SELECT ts,level,msg FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]

    # --------------------------------------------------------------- trades
    def insert_trade(self, **t):
        cols = ",".join(t)
        with self.lock:
            cur = self.db.execute(f"INSERT INTO trades({cols}) VALUES({','.join('?' * len(t))})", tuple(t.values()))
            self.db.commit()
            return cur.lastrowid

    def update_trade(self, tid, **t):
        sets = ",".join(f"{k}=?" for k in t)
        with self.lock:
            self.db.execute(f"UPDATE trades SET {sets} WHERE id=?", (*t.values(), tid))
            self.db.commit()

    def trade(self, tid):
        with self.lock:
            r = self.db.execute("SELECT * FROM trades WHERE id=?", (tid,)).fetchone()
        return dict(r) if r else None

    def open_trade(self, mode):
        with self.lock:
            r = self.db.execute("SELECT * FROM trades WHERE mode=? AND status='open' ORDER BY id DESC LIMIT 1", (mode,)).fetchone()
        return dict(r) if r else None

    def has_signal(self, mode, signal_time):
        with self.lock:
            return self.db.execute("SELECT 1 FROM trades WHERE mode=? AND signal_time=?", (mode, signal_time)).fetchone() is not None

    def trades(self, mode, limit=500):
        with self.lock:
            rows = self.db.execute("SELECT * FROM trades WHERE mode=? ORDER BY id DESC LIMIT ?", (mode, limit)).fetchall()
        return [dict(r) for r in rows]

    def closed_trades(self, mode):
        with self.lock:
            rows = self.db.execute("SELECT * FROM trades WHERE mode=? AND status='closed' ORDER BY id", (mode,)).fetchall()
        return [dict(r) for r in rows]

    def realised_pnl(self, mode):
        with self.lock:
            r = self.db.execute("SELECT COALESCE(SUM(pnl_inr),0) s FROM trades WHERE mode=? AND status='closed'", (mode,)).fetchone()
        return float(r["s"])
