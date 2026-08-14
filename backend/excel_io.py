"""Read the evaluation .xlsx, locate the columns each dimension writes to, and
write results back while preserving every other cell, style and column.

Column mapping is by header text (row 1), not hardcoded letters, so a reordered
template still works.
"""
from __future__ import annotations
import re
from pathlib import Path
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter

# auxiliary (non-dimension) columns the agent also fills, matched by header substring
AUX_HEADERS = {
    "lang_consistency": "语种是否一致",
    "margin_padding": "margin",
    "func_correct_flag": "功能统计正确",
    "btn_total": "功能按钮总数",
    "btn_correct": "功能正确按钮数量",
    "rank": "主观感受排名",
    "rank_reason": "主观感受排名原因",
    "final_score": "综合得分",
    "usable_pct": "可用功能百分比",
    "remark": "原因备注",
}

# given (input) columns the agent reads
INPUT_HEADERS = {
    "model_id": "model_id",
    "data_id": "data_id",
    "query": "query-turn-1",
    "translation": "natural_translation",
    "lang": "query 语种",
    "tag": "query 标签",
    "response_url": "response",
    "bridge_url": "bridge_URL",
}


def _norm(s) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def build_column_map(ws, dimension_codes: list[str]) -> dict:
    """Return {key -> column index (1-based)} for dims + aux + inputs."""
    headers = {c: _norm(ws.cell(1, c).value) for c in range(1, ws.max_column + 1)}
    colmap: dict[str, int] = {}

    # dimensions: header starts with the code (e.g. "G1：...")
    for code in dimension_codes:
        for c, h in headers.items():
            if re.match(rf"^{re.escape(code)}[:：]", h) or h.startswith(code + "："):
                colmap[code] = c
                break

    def find(substr):
        sub = _norm(substr)
        for c, h in headers.items():
            if sub in h:
                return c
        return None

    for key, sub in {**AUX_HEADERS, **INPUT_HEADERS}.items():
        c = find(sub)
        if c:
            colmap[key] = c
    # bridge_url and response_url both contain "response"; disambiguate
    for c, h in headers.items():
        if h.startswith("bridge_URL".lower()) or "bridge" in h.lower():
            colmap["bridge_url"] = c
    return colmap


def read_rows(path: str | Path, colmap: dict) -> list[dict]:
    wb = load_workbook(path, data_only=True)
    ws = wb.active
    rows = []
    for r in range(2, ws.max_row + 1):
        if ws.cell(r, colmap.get("model_id", 1)).value in (None, ""):
            continue
        rec = {"row_index": r}
        for key in INPUT_HEADERS:
            c = colmap.get(key)
            rec[key] = ws.cell(r, c).value if c else None
        rows.append(rec)
    return rows


def write_results(in_path, out_path, colmap, results: dict):
    """results: {row_index: {col_key: value}}  -- writes in place, preserves template."""
    wb = load_workbook(in_path)            # keep formulas + styles
    ws = wb.active
    for r, fields in results.items():
        for key, val in fields.items():
            c = colmap.get(key)
            if c and val is not None:
                ws.cell(r, c).value = val
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    wb.save(out_path)
    return out_path


if __name__ == "__main__":
    import sys
    from rubric_parser import parse_rubric
    codes = [d.code for d in parse_rubric(sys.argv[2])]
    wb = load_workbook(sys.argv[1], data_only=True)
    cm = build_column_map(wb.active, codes)
    for k, v in sorted(cm.items(), key=lambda x: x[1]):
        print(f"{get_column_letter(v):3s} ({v:2d}) <- {k}")
