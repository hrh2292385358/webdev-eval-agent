"""Parse the WebDev Rubrics .docx into structured Dimension objects.

The rubric is the single source of truth for what gets scored and how. We read
it directly so that when the rubric is updated (v1.3 -> v1.4 ...) the system
picks up new dimensions / anchor descriptions without code changes.
"""
from __future__ import annotations
import re
from pathlib import Path
import docx

from models import Dimension

# Codes that a deterministic Playwright check can decide on its own.
# Everything else is sent to the vision-LLM with its skill.
AUTOMATABLE = {"G1", "G2", "G3", "F4"}

GROUP_NORMALISE = {
    "基础门槛": "基础门槛 Gateway",
    "功能性": "功能性 Functionality",
    "数据与持久化": "数据与持久化 Data&Persistence",
    "交互性": "交互性 Interactivity",
    "美观性": "美观性 Aesthetics",
    "内容质量": "内容质量 Content Quality",
}


def _clean(s: str) -> str:
    return re.sub(r"[ \t]+", " ", (s or "").replace("\xa0", " ")).strip()


def _dedupe_cells(row) -> list[str]:
    out = []
    for c in row.cells:
        t = _clean(c.text)
        if not out or out[-1] != t:
            out.append(t)
    return out


def parse_rubric(docx_path: str | Path) -> list[Dimension]:
    d = docx.Document(str(docx_path))
    dims: list[Dimension] = []

    for table in d.tables:
        header = _dedupe_cells(table.rows[0])
        if "评估子维度" not in header:
            continue
        # locate columns by header label
        def col(label, default=None):
            for i, h in enumerate(header):
                if label in h:
                    return i
            return default

        c_group = col("评估维度", 1)
        c_sub = col("评估子维度", 2)
        c_kind = col("评估类型", 3)
        c_scale = col("评分", 4)
        c_points = col("评估要点", 5) or col("各场景评估标准", 4)
        c_exempt = col("豁免", 6)

        for row in table.rows[1:]:
            cells = _dedupe_cells(row)
            def get(i):
                return cells[i] if i is not None and i < len(cells) else ""

            sub = get(c_sub)
            m = re.match(r"^([A-Za-z]{1,3}\d|ex\d)\s*[:：.]", sub) or re.match(r"^([A-Za-z]{1,3}\d)", sub)
            if not m:
                continue
            code = m.group(1).upper().replace("EX", "ex")
            name = re.sub(r"^[A-Za-z]{1,3}\d\s*[:：.]?\s*", "", sub).strip()
            group_raw = _clean(re.sub(r"[A-Za-z].*$", "", get(c_group)))
            group = next((v for k, v in GROUP_NORMALISE.items() if group_raw.startswith(k)), group_raw or "附加质检")
            scale_raw = get(c_scale)
            layer = "gateway" if code.startswith("G") else "score"
            scale = "0/1" if layer == "gateway" else ("0/1/2" if "excellent" in scale_raw or "2" in scale_raw else "0/1")

            dims.append(Dimension(
                code=code,
                group=group,
                name=name,
                layer=layer,
                eval_kind=_clean(get(c_kind)),
                automatable=code in AUTOMATABLE,
                scale=scale,
                points=get(c_points),
                exemption=get(c_exempt),
            ))
    # de-duplicate by code, keep first
    seen, uniq = set(), []
    for dim in dims:
        if dim.code in seen:
            continue
        seen.add(dim.code)
        uniq.append(dim)
    return uniq


def parse_anchor_levels(docx_path: str | Path) -> str:
    """The 0-2 anchoring table (excellent/pass/fail) shared by all score dims."""
    d = docx.Document(str(docx_path))
    for table in d.tables:
        header = _dedupe_cells(table.rows[0])
        if "锚定描述" in header:
            lines = []
            for row in table.rows[1:]:
                cells = _dedupe_cells(row)
                lines.append(" | ".join(c for c in cells if c and c != "-"))
            return "\n".join(lines)
    return ""


if __name__ == "__main__":
    import sys, json
    path = sys.argv[1]
    for dim in parse_rubric(path):
        print(f"{dim.code:4s} [{dim.layer:7s}] auto={dim.automatable!s:5s} {dim.group} :: {dim.name}")
