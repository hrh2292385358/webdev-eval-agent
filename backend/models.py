"""Shared data models."""
from __future__ import annotations
from typing import Optional, Literal
from pydantic import BaseModel


class Dimension(BaseModel):
    code: str                      # e.g. "G1", "F1", "A3"
    group: str                     # 基础门槛 / 功能性 / 交互性 / 美观性 / 内容质量 / 数据与持久化
    name: str                      # 推理与部署完整性
    layer: Literal["gateway", "score"]
    eval_kind: str                 # 自动化评估 / 客观评估(人工) / 主观评估(人工) ...
    automatable: bool              # can a Playwright script decide this?
    scale: str                     # "0/1" for gateway, "0/1/2" for score
    points: str                    # raw 评分要点 / anchor descriptions
    exemption: str                 # 豁免说明


class SkillMeta(BaseModel):
    code: str
    name: str
    layer: str
    automatable: bool
    skill_path: str                # path to editable SKILL.md
    script_path: Optional[str]     # path to editable playwright script (if automatable)


class DimensionScore(BaseModel):
    code: str
    score: Optional[float]
    exempted: bool = False
    rationale: str = ""
    source: str = ""               # "playwright" | "vision-llm" | "mock"


class RowResult(BaseModel):
    row_index: int                 # 1-based excel row
    data_id: str
    model_id: str
    gateway_pass: bool
    dimension_scores: list[DimensionScore]
    final_score: Optional[float]
    usable_pct: Optional[float]
    notes: str = ""


class Job(BaseModel):
    id: str
    filename: str
    status: str                    # uploaded | running | done | error
    created_at: str
    rows_total: int = 0
    rows_done: int = 0
    input_path: str = ""
    output_path: str = ""
    error: str = ""
