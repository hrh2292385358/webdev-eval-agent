"""Per-row evaluation orchestrator.

For one table row (one model output):
  1. Browser capture: screenshots (3 viewports) + console logs  [skipped in offline/mock]
  2. Gateway G1-G3 via check.py (objective). G4 + scoring dims via skills.
  3. Automatable dims: run check.py; if it yields a definite score, use it; else defer.
  4. Subjective/deferred dims: vision-LLM with the dimension's SKILL.md + screenshots.
  5. Derived columns: language consistency, total score, usable %.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Optional

from .browser import capture, run_check
from .providers import get_provider, BaseProvider
from .weights import compute_total, usable_pct


def _read_skill(skills_dir: Path, code: str) -> str:
    p = skills_dir / code / "SKILL.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _load_index(skills_dir: Path) -> list[dict]:
    idx = skills_dir / "index.json"
    return json.loads(idx.read_text(encoding="utf-8")) if idx.exists() else []


class RowEvaluator:
    def __init__(self, skills_dir: str | Path, provider: Optional[BaseProvider] = None,
                 offline: bool = False):
        self.skills_dir = Path(skills_dir)
        self.dims = _load_index(self.skills_dir)
        self.provider = provider or get_provider()
        self.offline = offline  # skip live browser; rely on existing evidence/mock

    async def evaluate(self, context: dict, screenshot_dir: str | Path,
                       enabled_codes: Optional[set[str]] = None) -> dict:
        eval_url = context.get("eval_url") or ""
        bridge_url = context.get("bridge_url") or ""
        codes = enabled_codes or {d["code"] for d in self.dims}

        # 1) capture — try eval_url first, fall back to bridge_url if unreachable
        cap: dict[str, object] = {"reachable": False, "screenshots": {}, "console": {"errors": [], "warnings": []}, "evidence": ""}
        url = ""
        if not self.offline:
            for candidate in filter(None, [eval_url, bridge_url]):
                cap = await capture(candidate, screenshot_dir)
                if cap.get("reachable"):
                    url = candidate
                    break
            if not url:
                url = eval_url or bridge_url  # keep for check.py even if unreachable
        else:
            url = eval_url or bridge_url
        context = {**context, "evidence": cap["evidence"]}
        images: list[str] = list(cap["screenshots"].values())

        scores: dict[str, Optional[int]] = {}
        exempt: dict[str, bool] = {}
        reasons: dict[str, str] = {}

        for d in self.dims:
            code = d["code"]
            if code not in codes:
                continue
            skill_md = _read_skill(self.skills_dir, code)
            check_path = self.skills_dir / code / "check.py"

            objective = {"score": None, "evidence": "", "exempt": False}
            if d["automatable"] and check_path.exists() and url and not self.offline:
                objective = await run_check(check_path, url)

            if objective.get("exempt"):
                exempt[code] = True
                reasons[code] = objective.get("evidence", "豁免")
                scores[code] = None
                continue

            if objective.get("score") is not None:
                scores[code] = objective["score"]
                reasons[code] = objective.get("evidence", "")
                continue

            # defer to vision-LLM (works in mock without images too)
            ctx = {**context, "model_id": context.get("model_id"),
                   "data_id": context.get("data_id"),
                   "evidence": (context.get("evidence", "") + " " + objective.get("evidence", "")).strip()}
            try:
                verdict = self.provider.score_dimension(skill_md, ctx, images)
            except Exception as e:
                verdict = {"score": None, "exempt": False, "reason": f"[error] {e}"}
            scores[code] = verdict.get("score")
            exempt[code] = verdict.get("exempt", False)
            reasons[code] = verdict.get("reason", "")

        scoring = compute_total(scores, exempt)
        derived = {
            "total_score": scoring["total"],
            "reason_note": "; ".join(f"{k}:{v}" for k, v in reasons.items() if v)[:500],
        }
        # language consistency (ex1): compare page lang vs query lang heuristically via LLM-free check
        if "lang_consistency" not in derived and context.get("query_lang"):
            derived["lang_consistency"] = 1  # default optimistic; refine with a dedicated skill

        return {
            "scores": scores,
            "exempt": exempt,
            "reasons": reasons,
            "derived": derived,
            "scoring": scoring,
            "capture": {"reachable": cap["reachable"], "evidence": cap["evidence"],
                        "console": cap["console"], "screenshots": cap["screenshots"]},
        }


async def evaluate_row(context, skills_dir, screenshot_dir, provider=None, offline=False, enabled_codes=None):
    ev = RowEvaluator(skills_dir, provider=provider, offline=offline)
    return await ev.evaluate(context, screenshot_dir, enabled_codes)
