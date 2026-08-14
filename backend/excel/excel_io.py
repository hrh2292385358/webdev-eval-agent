"""Read the evaluation template, map columns to rubric dimensions, write results back.

Write path uses openpyxl on the *original* uploaded workbook so all formatting,
column widths, merged cells, and untouched columns are preserved byte-for-byte
except the cells the agent fills.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Optional

import openpyxl
import yaml
from openpyxl.utils import get_column_letter

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"

DIM_CODE_RE = re.compile(r"\b(G[1-4]|F[1-4]|DP[1-4]|I[1-4]|A[1-4]|C[1-2])\b")


def _load_columns_cfg() -> dict:
    p = CONFIG_DIR / "columns.yaml"
    return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {"inputs": {}, "derived": {}}


def _norm(s) -> str:
    return re.sub(r"\s+", "", str(s or "")).replace("（", "(").replace("）", ")")


class EvalSheet:
    """Wraps one uploaded workbook + its detected column layout."""

    def __init__(self, path: str | Path, header_row: int = 1):
        self.path = Path(path)
        self.header_row = header_row
        self.wb = openpyxl.load_workbook(self.path)  # keep formulas/formatting
        self.ws = self.wb[self.wb.sheetnames[0]]
        self.cfg = _load_columns_cfg()
        self.dim_cols: dict[str, int] = {}     # code -> col index (1-based)
        self.input_cols: dict[str, int] = {}   # logical name -> col index
        self.derived_cols: dict[str, int] = {} # logical name -> col index
        self._detect_columns()

    # ---- detection -------------------------------------------------------
    def _header_text(self, col: int) -> str:
        return str(self.ws.cell(self.header_row, col).value or "")

    def _detect_columns(self):
        max_col = self.ws.max_column
        headers = {c: self._header_text(c) for c in range(1, max_col + 1)}

        # dimension columns: first header containing the code token wins
        for c, h in headers.items():
            m = DIM_CODE_RE.search(h.replace("：", ":"))
            if m and m.group(1) not in self.dim_cols:
                self.dim_cols[m.group(1)] = c

        # input + derived columns: keyword match (normalised)
        def match(keys: list[str]) -> Optional[int]:
            for c, h in headers.items():
                hn = _norm(h)
                if any(_norm(k) in hn for k in keys):
                    return c
            return None

        for name, keys in (self.cfg.get("inputs") or {}).items():
            col = match(keys)
            if col:
                self.input_cols[name] = col
        for name, keys in (self.cfg.get("derived") or {}).items():
            col = match(keys)
            if col:
                self.derived_cols[name] = col

    # ---- reading ---------------------------------------------------------
    @property
    def n_rows(self) -> int:
        return max(0, self.ws.max_row - self.header_row)

    def iter_rows(self):
        """Yield (excel_row, context_dict) for each data row."""
        for r in range(self.header_row + 1, self.ws.max_row + 1):
            ctx = {name: self.ws.cell(r, c).value for name, c in self.input_cols.items()}
            # skip fully empty rows
            if all(v in (None, "") for v in ctx.values()):
                continue
            ctx["_row"] = r
            yield r, ctx

    def existing_scores(self, row: int) -> dict[str, Optional[float]]:
        """Read whatever dimension scores already exist (for review/ground-truth)."""
        return {code: self.ws.cell(row, c).value for code, c in self.dim_cols.items()}

    # ---- grouping (A/B/C/D per data_id) ----------------------------------
    @staticmethod
    def _jsonable(v):
        return v if isinstance(v, (str, int, float, bool)) or v is None else str(v)

    def groups(self) -> list[dict]:
        """Group data rows by data_id; each group holds its A/B/C/D model rows.

        Returns a JSON-serializable structure the frontend drives the chat
        loop with (one group = one query evaluated across its models).
        """
        out: list[dict] = []
        index: dict = {}
        for r, ctx in self.iter_rows():
            did = ctx.get("data_id") or f"row{r}"
            g = index.get(did)
            if g is None:
                g = {"data_id": did,
                     "query": self._jsonable(ctx.get("query")),
                     "query_lang": self._jsonable(ctx.get("query_lang")),
                     "models": []}
                index[did] = g
                out.append(g)
            clean_ctx = {k: self._jsonable(v) for k, v in ctx.items()}
            g["models"].append({
                "model_id": self._jsonable(ctx.get("model_id")),
                "row": r,
                "eval_url": self._jsonable(ctx.get("eval_url")),
                "ctx": clean_ctx,
            })
        return out

    def _find_col(self, *keys) -> Optional[int]:
        for c in range(1, self.ws.max_column + 1):
            h = _norm(self._header_text(c))
            if any(_norm(k) in h for k in keys):
                return c
        return None

    def write_ranking(self, row: int, ranking: str):
        """Write the comparative ranking (e.g. B>A=C=D) into 主观感受排名."""
        if not hasattr(self, "_rank_col"):
            self._rank_col = self._find_col("主观感受排名")
        if self._rank_col:
            self.ws.cell(row, self._rank_col).value = ranking

    # ---- writing ---------------------------------------------------------
    def write_result(self, row: int, result: dict):
        """result = {'scores': {code: int}, 'derived': {name: val}, ...}"""
        for code, score in (result.get("scores") or {}).items():
            c = self.dim_cols.get(code)
            if c and score is not None:
                self.ws.cell(row, c).value = score
        for name, val in (result.get("derived") or {}).items():
            c = self.derived_cols.get(name)
            if c and val is not None:
                self.ws.cell(row, c).value = val

    def save(self, out_path: str | Path):
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        self.wb.save(out_path)
        return out_path

    # ---- introspection ---------------------------------------------------
    def layout_summary(self) -> dict:
        return {
            "sheet": self.ws.title,
            "n_rows": self.n_rows,
            "dimensions": {k: get_column_letter(v) for k, v in sorted(self.dim_cols.items())},
            "inputs": {k: get_column_letter(v) for k, v in self.input_cols.items()},
            "derived": {k: get_column_letter(v) for k, v in self.derived_cols.items()},
        }


if __name__ == "__main__":
    import json
    import sys
    es = EvalSheet(sys.argv[1])
    print(json.dumps(es.layout_summary(), ensure_ascii=False, indent=2))
    print("--- first 2 rows context ---")
    for i, (r, ctx) in enumerate(es.iter_rows()):
        print(r, {k: (str(v)[:40] if v else v) for k, v in ctx.items() if k != "_row"})
        if i >= 1:
            break
