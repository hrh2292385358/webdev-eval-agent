"""Job library: stores every uploaded (unfilled) and produced (filled) table so
users can review history. SQLite metadata + files on disk.
"""
from __future__ import annotations
import sqlite3, json, time, uuid
from pathlib import Path
import config

DB = str(config.DB_PATH)


def _conn():
    c = sqlite3.connect(DB)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, filename TEXT, status TEXT, created_at TEXT,
            rows_total INT, rows_done INT, input_path TEXT, output_path TEXT,
            error TEXT, results_json TEXT)""")


def create_job(filename, input_path) -> str:
    jid = uuid.uuid4().hex[:12]
    with _conn() as c:
        c.execute("INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?,?,?)",
                  (jid, filename, "uploaded",
                   time.strftime("%Y-%m-%d %H:%M:%S"), 0, 0,
                   str(input_path), "", "", "[]"))
    return jid


def update_job(jid, **kw):
    if not kw:
        return
    sets = ", ".join(f"{k}=?" for k in kw)
    with _conn() as c:
        c.execute(f"UPDATE jobs SET {sets} WHERE id=?", (*kw.values(), jid))


def set_results(jid, results: list):
    with _conn() as c:
        c.execute("UPDATE jobs SET results_json=?, rows_done=? WHERE id=?",
                  (json.dumps(results, ensure_ascii=False), len(results), jid))


def get_job(jid) -> dict | None:
    with _conn() as c:
        r = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
    return dict(r) if r else None


def list_jobs() -> list[dict]:
    with _conn() as c:
        rows = c.execute("SELECT id,filename,status,created_at,rows_total,rows_done,"
                         "input_path,output_path FROM jobs ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


init()
