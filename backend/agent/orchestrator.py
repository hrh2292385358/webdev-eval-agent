"""Per-row evaluation orchestrator.

For each spreadsheet row:
  1. observe the bridge URL (screenshots + console + render/idle checks)
  2. automatable dims (G1/G2/G3/F4) -> their editable check.py
  3. remaining dims -> vision-LLM with the dim's editable SKILL.md + screenshots
  4. assemble -> gateway pass/fail, weighted final score, usable %
  5. emit the cell write-back dict (only for columns present in the sheet)
"""
from __future__ import annotations
import importlib.util
from pathlib import Path

import config
from rubric_parser import parse_rubric
from skill_generator import read_skill
from scoring import compute_final, usable_pct, load_weights
from agent.browser import observe
from agent.llm_providers import get_provider

GATEWAY = {"G1", "G2", "G3", "G4"}


def _load_check(code: str):
    p = Path(config.SKILLS_DIR) / code / "check.py"
    if not p.exists():
        return None
    spec = importlib.util.spec_from_file_location(f"check_{code}", p)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "run", None)


def _evidence_prompt(row, obs) -> str:
    q = (row.get("translation") or row.get("query") or "")[:1200]
    return (f"用户需求（语义翻译）：\n{q}\n\n"
            f"页面 URL：{obs.get('url')}\n"
            f"控制台 Error 数：{len(obs.get('console_errors') or [])}；"
            f"Warning 数：{len(obs.get('console_warnings') or [])}\n"
            "请基于上述需求与所附截图打分。")


def evaluate_row(row: dict, dim_codes: list[str], provider=None) -> dict:
    provider = provider or get_provider()
    data_id = str(row.get("data_id") or row.get("row_index"))
    obs = observe(row.get("bridge_url") or row.get("response_url") or "", data_id)
    shots = list((obs.get("screenshots") or {}).values())

    scores: list[dict] = []
    gateway_failed = False

    # gateway + automatable first (cheap, deterministic)
    for code in dim_codes:
        if code not in GATEWAY and not (Path(config.SKILLS_DIR) / code / "check.py").exists():
            continue
        run = _load_check(code)
        if run:
            try:
                r = run(obs)
                scores.append({"code": code, "score": r.get("score"),
                               "exempted": False, "rationale": r.get("rationale", ""),
                               "source": "playwright"})
                if code in GATEWAY and (r.get("score") or 0) < 1:
                    gateway_failed = True
            except Exception as e:  # noqa
                scores.append({"code": code, "score": None, "exempted": False,
                               "rationale": f"check error: {e}", "source": "playwright"})

    done = {s["code"] for s in scores}

    # subjective / objective-human dims -> vision-LLM (skip if gateway already failed)
    if not gateway_failed:
        prompt = _evidence_prompt(row, obs)
        for code in dim_codes:
            if code in done or code in GATEWAY:
                continue
            sk = read_skill(code)
            if not sk["skill_md"]:
                continue
            try:
                r = provider.score(sk["skill_md"], prompt, shots, code=code, data_id=data_id)
            except Exception as e:  # noqa
                r = {"score": None, "exempted": False, "rationale": f"llm error: {e}",
                     "source": provider.name}
            scores.append({"code": code, "score": r.get("score"),
                           "exempted": bool(r.get("exempted")),
                           "rationale": r.get("rationale", ""),
                           "source": r.get("source", provider.name)})
    else:
        # gateway fail: remaining score dims left blank, final forced to 0
        pass

    gateway_pass, final = compute_final(scores, load_weights())

    # write-back fields, only those that exist in the sheet handled by excel_io
    writeback = {s["code"]: s["score"] for s in scores if s["score"] is not None}
    if final is not None:
        writeback["final_score"] = final
    # button counting from the live page (功能数量统计)
    if obs.get("button_total") is not None:
        writeback["btn_total"] = obs["button_total"]
    up = usable_pct(row.get("btn_total") or obs.get("button_total"), row.get("btn_correct"))
    if up is not None:
        writeback["usable_pct"] = up
    # remark = concatenated rationales for the score dims
    remark = "；".join(f"{s['code']}:{s['rationale']}" for s in scores
                       if s["code"] not in GATEWAY and s["rationale"])[:900]
    if remark:
        writeback["remark"] = remark

    return {
        "row_index": row["row_index"], "data_id": data_id,
        "model_id": row.get("model_id"), "gateway_pass": gateway_pass,
        "final_score": final, "usable_pct": up,
        "scores": scores, "writeback": writeback,
    }
