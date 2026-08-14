"""Compute the 0-100 综合得分 from dimension scores using the editable weights config.

Model (see config/weights.yaml):
  - Gateway G1-G4: any 0 -> total 0.
  - Each category fraction = sum(non-exempt 0/1/2) / (2 * count(non-exempt)).
  - total = Σ category_fraction * category_weight   (weights normalised to 100).
"""
from __future__ import annotations

from pathlib import Path

import yaml

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"


def load_weights() -> dict:
    return yaml.safe_load((CONFIG_DIR / "weights.yaml").read_text(encoding="utf-8"))


def compute_total(scores: dict[str, float | None], exempt: dict[str, bool] | None = None,
                  cfg: dict | None = None) -> dict:
    """scores: code -> 0/1/2 (or None). Returns {total, gateway_pass, breakdown}."""
    cfg = cfg or load_weights()
    exempt = exempt or {}
    gateway = cfg.get("gateway", [])
    cat_members = cfg.get("categories", {})
    cat_weights = {k: v for k, v in cfg.get("category_weights", {}).items()}

    # gateway: missing gateway scores are treated as not-failing (unknown), only explicit 0 fails
    for g in gateway:
        v = scores.get(g)
        if v is not None and float(v) == 0:
            return {"total": 0.0, "gateway_pass": False, "failed_gateway": g, "breakdown": {}}

    # normalise category weights to 100 over categories that actually have scored members
    active_cats = []
    for cat, members in cat_members.items():
        if cat not in cat_weights:
            continue
        vals = [scores.get(m) for m in members]
        if any(isinstance(v, (int, float)) for v in vals):
            active_cats.append(cat)
    wsum = sum(cat_weights[c] for c in active_cats) or 1.0
    norm_w = {c: cat_weights[c] / wsum * 100.0 for c in active_cats}

    total = 0.0
    breakdown = {}
    for cat in active_cats:
        members = cat_members[cat]
        scored = [(m, float(scores[m])) for m in members
                  if isinstance(scores.get(m), (int, float)) and not exempt.get(m)]
        if not scored:
            breakdown[cat] = {"fraction": None, "weight": norm_w[cat], "contribution": 0.0}
            continue
        frac = sum(v for _, v in scored) / (2.0 * len(scored))
        contrib = frac * norm_w[cat]
        total += contrib
        breakdown[cat] = {
            "fraction": round(frac, 4),
            "weight": round(norm_w[cat], 2),
            "contribution": round(contrib, 3),
            "dims": {m: v for m, v in scored},
        }
    return {"total": round(total, 3), "gateway_pass": True, "breakdown": breakdown}


def usable_pct(func_correct, func_total) -> float | None:
    try:
        ft = float(func_total)
        return round(float(func_correct) / ft * 100.0, 6) if ft else 0.0
    except (TypeError, ValueError):
        return None


if __name__ == "__main__":
    # self-check against a sample row: A1=2,A2=2,A3=2,A4=2,F1=1,F2=2,F3=2,F4=1,I1=2,I2=2,I3=2,I4=2,C1=1,C2=0
    s = {"G1":1,"G2":1,"G3":1,"G4":1,"F1":1,"F2":2,"F3":2,"F4":1,
         "I1":2,"I2":2,"I3":2,"I4":2,"A1":2,"A2":2,"A3":2,"A4":2,"C1":1,"C2":0}
    import json
    print(json.dumps(compute_total(s), ensure_ascii=False, indent=2))
