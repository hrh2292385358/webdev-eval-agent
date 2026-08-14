#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"
python3 -m venv .venv 2>/dev/null || true
source .venv/bin/activate
pip install -q -r requirements.txt
# 首次生成技能（若已存在则跳过）
[ -f skills/index.json ] || python3 -c "from backend.rubric.rubric_parser import default_dimensions; from backend.rubric.skill_generator import generate_skills; generate_skills(default_dimensions(),'skills')"
echo "→ http://127.0.0.1:8000"
uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
