"""WebDev Eval Agent — FastAPI backend.

Routes
  GET  /                         -> serve frontend
  GET  /api/skills               -> list dimensions + skill content
  GET  /api/skills/{code}        -> one skill (SKILL.md + check.py)
  PUT  /api/skills/{code}        -> save edited SKILL.md / check.py
  POST /api/skills/regenerate    -> regenerate all skills from the rubric
  GET  /api/weights / PUT        -> read/save weights.yaml
  POST /api/upload               -> upload an .xlsx template -> {job_id, layout}
  POST /api/run/{job_id}         -> start evaluation (background)
  GET  /api/jobs /{job_id}       -> job status + results
  GET  /api/download/{job_id}    -> filled .xlsx
  GET  /api/library              -> saved tables
"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path as _Path
from dotenv import load_dotenv as _load_dotenv
_load_dotenv(_Path(__file__).resolve().parents[1] / ".env")
import tempfile
from pathlib import Path

from fastapi import FastAPI, UploadFile, File, HTTPException, Body, Form
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .rubric.rubric_parser import parse_rubric_docx, default_dimensions
from .rubric.skill_generator import generate_skills
from .excel.excel_io import EvalSheet
from .agent.scorer import RowEvaluator
from .agent.providers import get_provider
from .agent.weights import load_weights, usable_pct
from .storage import store

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
CONFIG = ROOT / "config"
FRONTEND = ROOT / "frontend"
RUBRIC_DOCX = ROOT / "config" / "rubric.docx"  # optional cached copy

app = FastAPI(title="WebDev Eval Agent")


# ---- skills --------------------------------------------------------------
@app.get("/api/skills")
def api_skills():
    idx = SKILLS / "index.json"
    dims = json.loads(idx.read_text(encoding="utf-8")) if idx.exists() else []
    for d in dims:
        sk = SKILLS / d["code"] / "SKILL.md"
        d["has_check"] = (SKILLS / d["code"] / "check.py").exists()
        d["skill_preview"] = (sk.read_text(encoding="utf-8")[:240] if sk.exists() else "")
    return dims


@app.get("/api/skills/{code}")
def api_skill(code: str):
    base = SKILLS / code
    if not base.exists():
        raise HTTPException(404, "skill not found")
    return {
        "code": code,
        "skill_md": (base / "SKILL.md").read_text(encoding="utf-8") if (base / "SKILL.md").exists() else "",
        "check_py": (base / "check.py").read_text(encoding="utf-8") if (base / "check.py").exists() else None,
        "meta": json.loads((base / "meta.json").read_text(encoding="utf-8")) if (base / "meta.json").exists() else {},
    }


@app.put("/api/skills/{code}")
def api_save_skill(code: str, payload: dict = Body(...)):
    base = SKILLS / code
    base.mkdir(parents=True, exist_ok=True)
    if "skill_md" in payload:
        (base / "SKILL.md").write_text(payload["skill_md"], encoding="utf-8")
    if payload.get("check_py") is not None:
        (base / "check.py").write_text(payload["check_py"], encoding="utf-8")
    return {"ok": True, "code": code}


@app.post("/api/skills/regenerate")
def api_regenerate():
    dims = parse_rubric_docx(RUBRIC_DOCX) if RUBRIC_DOCX.exists() else default_dimensions()
    codes = generate_skills(dims, SKILLS)
    return {"ok": True, "generated": codes}


# ---- weights -------------------------------------------------------------
@app.get("/api/weights")
def api_weights():
    return load_weights()


@app.put("/api/weights")
def api_save_weights(payload: dict = Body(...)):
    import yaml
    (CONFIG / "weights.yaml").write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return {"ok": True}


# ---- stateless chat flow: parse -> score (per group) -> fill -------------
# State lives in the browser session (the chat). Each request is independent,
# which is exactly what a serverless host (Vercel) wants and removes any
# dependency on cross-request storage for the core evaluation.

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _sheet_from_bytes(data: bytes) -> tuple[EvalSheet, str]:
    fd, p = tempfile.mkstemp(suffix=".xlsx")
    os.close(fd)
    Path(p).write_bytes(data)
    return EvalSheet(p), p


def _rank(models: list[dict]) -> str:
    """Comparative ranking string like 'B>A=C=D' from each model's total."""
    items = [(m.get("model_id") or "?", m.get("total") if m.get("total") is not None else -1.0)
             for m in models]
    items.sort(key=lambda x: (-x[1], str(x[0])))
    out = ""
    for i, (mid, tot) in enumerate(items):
        out += mid if i == 0 else (("=" if tot == items[i - 1][1] else ">") + mid)
    return out


@app.post("/api/parse")
async def api_parse(file: UploadFile = File(...)):
    """Parse an uploaded sheet into A/B/C/D groups the frontend can stream."""
    data = await file.read()
    es, p = _sheet_from_bytes(data)
    try:
        layout = es.layout_summary()
        groups = es.groups()
    finally:
        try:
            os.remove(p)
        except OSError:
            pass
    # best-effort: keep an "unfilled" copy in the review library
    store.save_library({"id": store.new_job_id(), "name": file.filename, "status": "unfilled",
                        "created": store.new_job_id(), "n_rows": layout["n_rows"],
                        "n_groups": len(groups)}, data)
    return {"name": file.filename, "layout": layout,
            "n_rows": layout["n_rows"], "n_groups": len(groups), "groups": groups}


@app.post("/api/score")
async def api_score(payload: dict = Body(...)):
    """Evaluate ONE query group (its A/B/C/D model rows) and rank them."""
    group = payload.get("group") or {}
    provider_name = payload.get("provider", "mock")
    offline = bool(payload.get("offline", provider_name == "mock"))
    evaluator = RowEvaluator(SKILLS, provider=get_provider(provider_name), offline=offline)

    out_models = []
    for m in group.get("models", []):
        ctx = m.get("ctx") or {}
        try:
            shot_dir = f"/tmp/_shots/{group.get('data_id','g')}_{m.get('model_id','m')}"
            res = await evaluator.evaluate(ctx, shot_dir)
            out_models.append({
                "model_id": m.get("model_id"), "row": m.get("row"),
                "eval_url": m.get("eval_url"),
                "scores": res.get("scores", {}),
                "exempt": res.get("exempt", {}),
                "reasons": res.get("reasons", {}),
                "total": (res.get("scoring") or {}).get("total"),
                "derived": res.get("derived", {}),
                "error": None,
            })
        except Exception as e:  # one bad row must not break the group
            import traceback; traceback.print_exc()
            out_models.append({"model_id": m.get("model_id"), "row": m.get("row"),
                               "eval_url": m.get("eval_url"), "scores": {}, "reasons": {},
                               "total": None, "derived": {}, "error": str(e)})
    return {"data_id": group.get("data_id"), "query": group.get("query"),
            "models": out_models, "ranking": _rank(out_models),
            "errors": [m.get("error") for m in out_models if m.get("error")]}


@app.post("/api/fill")
async def api_fill(file: UploadFile = File(...), results: str = Form(...)):
    """Write all group results back into the original workbook and return it."""
    data = await file.read()
    payload = json.loads(results)
    es, p = _sheet_from_bytes(data)
    try:
        for g in payload.get("groups", []):
            for m in g.get("models", []):
                if m.get("row"):
                    es.write_result(m["row"], {"scores": m.get("scores"), "derived": m.get("derived")})
            if g.get("ranking") and g.get("models"):
                es.write_ranking(g["models"][0]["row"], g["ranking"])
        stem = Path(payload.get("name", "filled")).stem
        out = Path(tempfile.gettempdir()) / f"{stem}_filled.xlsx"
        es.save(out)
    finally:
        try:
            os.remove(p)
        except OSError:
            pass
    # best-effort: store the filled copy in the review library
    store.save_library({"id": store.new_job_id(), "name": payload.get("name"), "status": "filled",
                        "created": store.new_job_id(),
                        "n_groups": len(payload.get("groups", []))}, out.read_bytes())
    return FileResponse(out, filename=f"{Path(payload.get('name','filled')).stem}_filled.xlsx",
                        media_type=XLSX_MIME)


# ---- review library ------------------------------------------------------
@app.get("/api/library")
def api_library():
    return store.library()


@app.get("/api/library/{lib_id}/download")
def api_library_download(lib_id: str):
    blob = store.get_library_file(lib_id)
    if blob is None:
        raise HTTPException(404, "file not found")
    tmp = Path(tempfile.gettempdir()) / f"lib_{lib_id}.xlsx"
    tmp.write_bytes(blob)
    return FileResponse(tmp, filename=f"{lib_id}.xlsx", media_type=XLSX_MIME)


# ---- frontend ------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
def index():
    idx = FRONTEND / "index.html"
    return idx.read_text(encoding="utf-8") if idx.exists() else "<h1>frontend missing</h1>"


if FRONTEND.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND)), name="static")
