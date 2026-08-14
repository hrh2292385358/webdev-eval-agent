"""Offline end-to-end demo: generate skills, run the agent (mock provider) over a
sample sheet, write a filled xlsx, and print a summary. Proves the full loop
without network or a browser.

Usage:
  python scripts/demo.py <sample.xlsx> <rubric.docx>
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from openpyxl import load_workbook
from rubric_parser import parse_rubric
from excel_io import build_column_map, read_rows, write_results
from skill_generator import generate_skills
from agent.orchestrator import evaluate_row
from agent.llm_providers import MockProvider
import config


def main(xlsx, docx):
    print("1) generating skills from rubric ...")
    metas = generate_skills(docx)
    print(f"   -> {len(metas)} skills "
          f"({sum(m.automatable for m in metas)} with playwright check.py)")

    codes = [d.code for d in parse_rubric(docx)]
    wb = load_workbook(xlsx, data_only=True)
    cm = build_column_map(wb.active, codes)
    rows = read_rows(xlsx, cm)
    present = [c for c in codes if c in cm]
    print(f"2) sheet: {len(rows)} rows, dims present in sheet: {present}")

    provider = MockProvider()
    writeback, n_pass = {}, 0
    print("3) running agent (mock provider, offline) ...")
    for row in rows[:6]:
        res = evaluate_row(row, present, provider)
        writeback[row["row_index"]] = res["writeback"]
        n_pass += res["gateway_pass"]
        print(f"   row {res['row_index']:>3} {res['model_id']}/{res['data_id']:<6} "
              f"gateway={'PASS' if res['gateway_pass'] else 'FAIL'} "
              f"final={res['final_score']} usable%={res['usable_pct']}")

    out = config.OUTPUTS_DIR / (Path(xlsx).stem + "__demo_filled.xlsx")
    # fill all rows for the saved file
    for row in rows:
        if row["row_index"] not in writeback:
            writeback[row["row_index"]] = evaluate_row(row, present, provider)["writeback"]
    write_results(xlsx, out, cm, writeback)
    print(f"4) wrote filled file -> {out}")
    return out


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
