"""Scoring engine.

Rule (Rubrics v1.3):
  1. Gateway layer G1-G4 are pass/fail. If ANY gateway dimension fails -> final = 0.
  2. Score layer dimensions are 0/1/2. Final = weighted average mapped to 0-100,
     computed only over dimensions that are PRESENT in the sheet and NOT exempted,
     renormalising the weights over that surviving set.

`usable_pct` (可用功能百分比) = btn_correct / btn_total * 100, independent of the score.

DEFAULT_WEIGHTS are seeded from least-squares over the 200-row sample and are
meant to be overridden by the canonical weight table via data/weights.json.
"""
from __future__ import annotations
import json
from pathlib import Path
from config import DATA_DIR

WEIGHTS_PATH = DATA_DIR / "weights.json"

# per-dimension relative weights (any positive scale; renormalised at runtime)
DEFAULT_WEIGHTS = {
    # 功能性
    "F1": 7.0, "F2": 7.8, "F3": 8.6, "F4": 7.8,
    # 数据与持久化 (only when present)
    "DP1": 8.0, "DP2": 8.0, "DP3": 6.0, "DP4": 6.0,
    # 交互性
    "I1": 7.9, "I2": 7.5, "I3": 9.0, "I4": 3.5,
    # 美观性
    "A1": 10.4, "A2": 6.8, "A3": 7.9, "A4": 4.1,
    # 内容质量
    "C1": 6.7, "C2": 6.1,
}
GATEWAY = {"G1", "G2", "G3", "G4"}


def load_weights() -> dict:
    if WEIGHTS_PATH.exists():
        return json.loads(WEIGHTS_PATH.read_text())
    return dict(DEFAULT_WEIGHTS)


def save_weights(w: dict):
    WEIGHTS_PATH.write_text(json.dumps(w, ensure_ascii=False, indent=2))


def compute_final(dimension_scores: list, weights: dict | None = None) -> tuple[bool, float | None]:
    """dimension_scores: list of DimensionScore-like objects/dicts with
    .code/.score/.exempted. Returns (gateway_pass, final_0_100_or_None)."""
    w = weights or load_weights()
    by_code = {}
    for ds in dimension_scores:
        code = ds["code"] if isinstance(ds, dict) else ds.code
        score = ds["score"] if isinstance(ds, dict) else ds.score
        exempted = (ds.get("exempted") if isinstance(ds, dict) else ds.exempted) or False
        by_code[code] = (score, exempted)

    # gateway
    for g in GATEWAY:
        if g in by_code:
            s, _ = by_code[g]
            if s is not None and s < 1:
                return False, 0.0

    num = den = 0.0
    for code, wt in w.items():
        if code not in by_code:
            continue
        s, exempted = by_code[code]
        if exempted or s is None:
            continue
        num += (s / 2.0) * wt
        den += wt
    if den == 0:
        return True, None
    return True, round(num / den * 100, 3)


def usable_pct(btn_total, btn_correct) -> float | None:
    try:
        t, c = float(btn_total), float(btn_correct)
        return round(c / t * 100, 6) if t > 0 else None
    except (TypeError, ValueError):
        return None
