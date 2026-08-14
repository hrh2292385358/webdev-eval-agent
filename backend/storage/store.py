"""Storage for jobs, the table library, and xlsx blobs.

Two backends, chosen at runtime:

  * LOCAL  (default)  -> JSON files + xlsx on the local filesystem (data/ or /tmp).
  * SUPABASE          -> Postgres (via PostgREST) for job/library state and a
                         Storage bucket for the .xlsx blobs. Enabled automatically
                         when SUPABASE_URL and a service key are present in the env.

The public API is identical for both backends, plus a few blob helpers
(save_upload / get_upload / save_output / get_output) that main.py calls so the
xlsx files survive across stateless serverless invocations.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Optional

# --------------------------------------------------------------------------- #
# Local scratch dir. On a read-only serverless FS (e.g. Vercel) only /tmp is
# writable; we still use it as a scratch area to hand local Paths to openpyxl.
# --------------------------------------------------------------------------- #
_default_data = "/tmp/data" if os.getenv("VERCEL") else str(Path(__file__).resolve().parents[2] / "data")
DATA = Path(os.getenv("DATA_DIR", _default_data))
for sub in ("uploads", "outputs", "screenshots", "jobs", "library"):
    (DATA / sub).mkdir(parents=True, exist_ok=True)

# --------------------------------------------------------------------------- #
# Supabase config
# --------------------------------------------------------------------------- #
SUPABASE_URL = os.getenv("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_KEY", "")
SUPABASE_BUCKET = os.getenv("SUPABASE_BUCKET", "eval-files")
USE_SUPABASE = bool(SUPABASE_URL and SUPABASE_KEY)


def backend() -> str:
    return "supabase" if USE_SUPABASE else "local"


# --------------------------------------------------------------------------- #
# Thin Supabase REST helpers (stdlib only, no extra deps)
# --------------------------------------------------------------------------- #
def _rest(method: str, table: str, params: dict | None = None,
          body: object | None = None, prefer: str | None = None) -> list:
    url = f"{SUPABASE_URL}/rest/v1/{table}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }
    if prefer:
        headers["Prefer"] = prefer
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
    return json.loads(raw) if raw else []


def _storage_put(object_path: str, data: bytes) -> None:
    url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{object_path}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/octet-stream",
        "x-upsert": "true",
    }
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    urllib.request.urlopen(req, timeout=30).read()


def _storage_get(object_path: str) -> Optional[bytes]:
    url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{object_path}"
    headers = {"apikey": SUPABASE_KEY, "Authorization": f"Bearer {SUPABASE_KEY}"}
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


# --------------------------------------------------------------------------- #
# IDs
# --------------------------------------------------------------------------- #
def new_job_id() -> str:
    return time.strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]


# --------------------------------------------------------------------------- #
# Job state
# --------------------------------------------------------------------------- #
_JOB_SUMMARY = ("id", "name", "status", "created", "n_rows", "done_rows", "provider", "offline")


def job_path(job_id: str) -> Path:
    return DATA / "jobs" / f"{job_id}.json"


def save_job(job: dict) -> None:
    if USE_SUPABASE:
        _rest("POST", "eval_jobs",
              body={"id": job["id"], "created": job.get("created", job["id"]), "job": job},
              prefer="resolution=merge-duplicates,return=minimal")
        return
    job_path(job["id"]).write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")


def load_job(job_id: str) -> Optional[dict]:
    if USE_SUPABASE:
        rows = _rest("GET", "eval_jobs", params={"id": f"eq.{job_id}", "select": "job"})
        return rows[0]["job"] if rows else None
    p = job_path(job_id)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def list_jobs() -> list[dict]:
    if USE_SUPABASE:
        rows = _rest("GET", "eval_jobs", params={"select": "job", "order": "created.desc"})
        return [{k: r["job"].get(k) for k in _JOB_SUMMARY} for r in rows]
    out = []
    for p in sorted((DATA / "jobs").glob("*.json"), reverse=True):
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
            out.append({k: j.get(k) for k in _JOB_SUMMARY})
        except Exception:
            continue
    return out


# --------------------------------------------------------------------------- #
# Library (review of saved tables)
# --------------------------------------------------------------------------- #
def _lib_index_path() -> Path:
    return DATA / "library" / "index.json"


def library() -> list[dict]:
    # Fail-soft: a misconfigured/unreachable Supabase must never 500 the UI.
    if USE_SUPABASE:
        try:
            rows = _rest("GET", "eval_library", params={"select": "entry", "order": "created.desc"})
            return [r["entry"] for r in rows]
        except Exception:
            return []
    p = _lib_index_path()
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def add_to_library(entry: dict) -> None:
    if USE_SUPABASE:
        _rest("POST", "eval_library",
              body={"id": entry["id"], "created": entry.get("created", entry["id"]), "entry": entry},
              prefer="resolution=merge-duplicates,return=minimal")
        return
    lib = library()
    lib = [e for e in lib if e.get("id") != entry.get("id")]
    lib.insert(0, entry)
    _lib_index_path().write_text(json.dumps(lib, ensure_ascii=False, indent=2), encoding="utf-8")


# --------------------------------------------------------------------------- #
# Library with attached xlsx file (used by the stateless chat flow). Best-effort:
# if Supabase isn't configured/reachable, the eval still works — only the
# review library is unavailable.
# --------------------------------------------------------------------------- #
def save_library(entry: dict, data: Optional[bytes] = None) -> bool:
    """Save a library record (+ optional xlsx bytes). Returns True on success."""
    lib_id = entry["id"]
    if data is not None:
        entry = {**entry, "file": f"library/{lib_id}.xlsx"}
    try:
        if USE_SUPABASE:
            if data is not None:
                _storage_put(f"library/{lib_id}.xlsx", data)
            _rest("POST", "eval_library",
                  body={"id": lib_id, "created": entry.get("created", lib_id), "entry": entry},
                  prefer="resolution=merge-duplicates,return=minimal")
        else:
            if data is not None:
                (DATA / "library" / f"{lib_id}.xlsx").write_bytes(data)
            lib = library()
            lib = [e for e in lib if e.get("id") != lib_id]
            lib.insert(0, entry)
            _lib_index_path().write_text(json.dumps(lib, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False


def get_library_file(lib_id: str) -> Optional[bytes]:
    try:
        if USE_SUPABASE:
            return _storage_get(f"library/{lib_id}.xlsx")
        p = DATA / "library" / f"{lib_id}.xlsx"
        return p.read_bytes() if p.exists() else None
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# xlsx blobs  (always handed to openpyxl as a local Path; mirrored to Storage)
# --------------------------------------------------------------------------- #
def upload_path(job_id: str) -> Path:
    return DATA / "uploads" / f"{job_id}.xlsx"


def output_path(job_id: str) -> Path:
    return DATA / "outputs" / f"{job_id}_filled.xlsx"


def save_upload(job_id: str, data: bytes) -> Path:
    """Persist an uploaded template; returns a local Path for openpyxl."""
    p = upload_path(job_id)
    p.write_bytes(data)
    if USE_SUPABASE:
        _storage_put(f"uploads/{job_id}.xlsx", data)
    return p


def get_upload(job_id: str) -> Path:
    """Return a local Path to the uploaded template, fetching from Storage if needed."""
    p = upload_path(job_id)
    if not p.exists() and USE_SUPABASE:
        blob = _storage_get(f"uploads/{job_id}.xlsx")
        if blob is not None:
            p.write_bytes(blob)
    return p


def save_output(job_id: str, local: Path) -> None:
    """Mirror a freshly-saved filled output to Storage."""
    if USE_SUPABASE and local.exists():
        _storage_put(f"outputs/{job_id}_filled.xlsx", local.read_bytes())


def get_output(job_id: str) -> Optional[Path]:
    """Return a local Path to the filled output, or None if it doesn't exist."""
    p = output_path(job_id)
    if p.exists():
        return p
    if USE_SUPABASE:
        blob = _storage_get(f"outputs/{job_id}_filled.xlsx")
        if blob is not None:
            p.write_bytes(blob)
            return p
    return None


def screenshot_dir(job_id: str, row: int) -> Path:
    d = DATA / "screenshots" / job_id / str(row)
    d.mkdir(parents=True, exist_ok=True)
    return d
