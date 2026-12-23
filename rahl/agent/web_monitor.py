"""Persistent, manually-triggered website change monitoring."""
import sqlite3, json, hashlib
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone

class RAHLWebMonitor:
    @contextmanager
    def _connection(self):
        """Open a SQLite connection and always close it."""
        con = sqlite3.connect(self.db)
        try:
            with con:
                yield con
        finally:
            con.close()

    def __init__(self, data_directory, web_tools):
        self.web = web_tools
        self.db = Path(data_directory) / "rahl_web_monitor.sqlite3"
        self.db.parent.mkdir(parents=True, exist_ok=True)
        with self._connection() as con:
            con.execute("""CREATE TABLE IF NOT EXISTS monitors(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                url TEXT NOT NULL, label TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                last_hash TEXT, last_checked TEXT, last_change TEXT)""")
            con.execute("""CREATE TABLE IF NOT EXISTS monitor_history(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                monitor_id INTEGER, checked_at TEXT,
                content_hash TEXT, changed INTEGER, title TEXT)""")

    def add(self, url, label="Website"):
        url = self.web.validate_url(url)
        with self._connection() as con:
            cur = con.execute(
                "INSERT INTO monitors(url,label) VALUES(?,?)",
                (url, str(label)[:160]))
            return {"status":"created","monitor_id":cur.lastrowid,"url":url}

    def list(self):
        with self._connection() as con:
            con.row_factory = sqlite3.Row
            return [dict(x) for x in con.execute(
                "SELECT * FROM monitors ORDER BY id DESC")]

    def remove(self, monitor_id):
        with self._connection() as con:
            con.execute("DELETE FROM monitors WHERE id=?", (int(monitor_id),))
            con.execute("DELETE FROM monitor_history WHERE monitor_id=?",
                        (int(monitor_id),))
        return {"status":"removed","monitor_id":int(monitor_id)}

    def check(self, monitor_id):
        with self._connection() as con:
            con.row_factory = sqlite3.Row
            item = con.execute(
                "SELECT * FROM monitors WHERE id=? AND enabled=1",
                (int(monitor_id),)).fetchone()
        if not item:
            raise ValueError("Enabled monitor not found.")
        page = self.web.open_web_page(item["url"], max_chars=30000)
        digest = hashlib.sha256(
            (page.get("title","") + "\n" + page.get("content","")).encode()
        ).hexdigest()
        now = datetime.now(timezone.utc).isoformat()
        changed = bool(item["last_hash"] and item["last_hash"] != digest)
        with self._connection() as con:
            con.execute("""UPDATE monitors SET last_hash=?,last_checked=?,
                last_change=CASE WHEN ? THEN ? ELSE last_change END WHERE id=?""",
                (digest,now,int(changed),now,int(monitor_id)))
            con.execute("""INSERT INTO monitor_history
                (monitor_id,checked_at,content_hash,changed,title)
                VALUES(?,?,?,?,?)""",
                (int(monitor_id),now,digest,int(changed),page.get("title","")))
        return {"status":"changed" if changed else "unchanged",
                "monitor_id":int(monitor_id),"url":page["url"],
                "title":page.get("title",""),"checked_at":now}

    def history(self, monitor_id, limit=50):
        with self._connection() as con:
            con.row_factory = sqlite3.Row
            return [dict(x) for x in con.execute(
                "SELECT * FROM monitor_history WHERE monitor_id=? "
                "ORDER BY id DESC LIMIT ?",(int(monitor_id),max(1,min(int(limit),200))))]
