import json
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS items(
  id INTEGER PRIMARY KEY, data TEXT NOT NULL, fingerprint TEXT UNIQUE NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft', slot TEXT, message_id INTEGER,
  poll_id TEXT, votes INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS members(day TEXT PRIMARY KEY, total INTEGER);
CREATE TABLE IF NOT EXISTS events(day TEXT, kind TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
"""


class DB:
    def __init__(self, path="agent.db"):
        self.c = sqlite3.connect(path, isolation_level=None)
        self.c.row_factory = sqlite3.Row
        self.c.executescript(SCHEMA)

    def q(self, sql, *args):
        return self.c.execute(sql, args)

    def add(self, item):
        """Returns the new id, or None for a duplicate."""
        key = item.get("key") or " ".join((item.get("question") or item["text"]).lower().split())
        cur = self.q("INSERT OR IGNORE INTO items(data, fingerprint) VALUES(?,?)",
                     json.dumps(item, ensure_ascii=False), key)
        return cur.lastrowid if cur.rowcount else None

    def set_status(self, item_id, new, old):
        """Atomic transition, so a double tap cannot act twice."""
        return self.q("UPDATE items SET status=? WHERE id=? AND status=?",
                      new, item_id, old).rowcount == 1

    def next_approved(self):
        return self.q("SELECT * FROM items WHERE status='approved' ORDER BY id LIMIT 1").fetchone()

    def paused(self):
        row = self.q("SELECT value FROM settings WHERE key='paused'").fetchone()
        return bool(row and row[0] == "1")

    def set_paused(self, value):
        self.q("INSERT OR REPLACE INTO settings VALUES('paused',?)", "1" if value else "0")
