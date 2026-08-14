"""Parse the WebDev Rubrics .docx into a structured list of evaluation dimensions.

The rubric uses a two-layer structure:
  - Gateway layer (G1-G4): pass/fail (0/1). Any fail -> total score = 0.
  - Scoring layer (F/DP/I/A/C): 0/1/2 per dimension, category-weighted to a 0-100 score.

This module is deliberately tolerant: if the .docx layout shifts, it falls back to
the bundled DEFAULT_DIMENSIONS so the rest of the pipeline keeps working.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Optional

try:
    import docx  # python-docx
except Exception:  # pragma: no cover
    docx = None


@dataclass
class Dimension:
    code: str                 # e.g. "F1"
    category: str             # Gateway | Functionality | DataPersistence | Interactivity | Aesthetics | Content
    name: str                 # short Chinese name, e.g. "功能逻辑正确"
    layer: str                # "gateway" | "scoring"
    scale: str                # "0/1" | "0/1/2"
    automatable: bool         # whether a Playwright/objective check can (partly) decide it
    rubric_points: str        # the 评分参考 text
    exemption: str            # 豁免说明
    eval_type: str            # 主观评估 / 客观评估 / 自动化评估

    def to_dict(self):
        return asdict(self)


# Category metadata: code-prefix -> (category, layer, scale, default-automatable)
_CATEGORY_MAP = {
    "G": ("Gateway", "gateway", "0/1"),
    "F": ("Functionality", "scoring", "0/1/2"),
    "DP": ("DataPersistence", "scoring", "0/1/2"),
    "I": ("Interactivity", "scoring", "0/1/2"),
    "A": ("Aesthetics", "scoring", "0/1/2"),
    "C": ("Content", "scoring", "0/1/2"),
}

# Dimensions where an objective/Playwright signal exists (deploy, render, console, lang...).
_AUTOMATABLE = {"G1", "G2", "G3", "F2", "F3", "F4", "DP1", "DP2", "DP3", "DP4", "C1", "C2"}


def _code_category(code: str) -> str:
    prefix = "DP" if code.startswith("DP") else code[0]
    return _CATEGORY_MAP.get(prefix, ("Unknown", "scoring", "0/1/2"))[0]


def _split_code_name(subdim_cell: str) -> tuple[str, str]:
    """'F1：功能逻辑正确' -> ('F1', '功能逻辑正确')."""
    txt = subdim_cell.strip()
    m = re.match(r"\s*([A-Z]{1,2}\d)\s*[:：]?\s*(.*)", txt)
    if m:
        name = m.group(2).strip()
        name = re.split(r"[（(]", name)[0].strip()  # drop parenthetical
        return m.group(1), name
    return "", txt


def parse_rubric_docx(path: str | Path) -> list[Dimension]:
    if docx is None:
        return default_dimensions()
    path = Path(path)
    if not path.exists():
        return default_dimensions()

    document = docx.Document(str(path))
    dims: list[Dimension] = []

    for table in document.tables:
        header = [c.text.strip() for c in table.rows[0].cells]
        joined = " ".join(header)
        if "评估子维度" not in joined or "评估要点" not in joined:
            continue  # not the main scoring table
        # locate columns by header text
        def col(*keys):
            for i, h in enumerate(header):
                if any(k in h for k in keys):
                    return i
            return None
        ci_sub = col("评估子维度")
        ci_type = col("评估类型")
        ci_points = col("评估要点", "评分参考")
        ci_exempt = col("豁免")
        for row in table.rows[1:]:
            cells = [c.text.strip() for c in row.cells]
            if ci_sub is None or ci_sub >= len(cells):
                continue
            code, name = _split_code_name(cells[ci_sub])
            if not code:
                continue
            prefix = "DP" if code.startswith("DP") else code[0]
            cat, layer, scale = _CATEGORY_MAP.get(prefix, ("Unknown", "scoring", "0/1/2"))
            dims.append(Dimension(
                code=code,
                category=cat,
                name=name,
                layer=layer,
                scale=scale,
                automatable=code in _AUTOMATABLE,
                rubric_points=_clean(cells[ci_points]) if ci_points is not None and ci_points < len(cells) else "",
                exemption=_clean(cells[ci_exempt]) if ci_exempt is not None and ci_exempt < len(cells) else "",
                eval_type=_clean(cells[ci_type]) if ci_type is not None and ci_type < len(cells) else "",
            ))
        break

    return dims or default_dimensions()


def _clean(s: str) -> str:
    return re.sub(r"\n{2,}", "\n", s.replace("\r", "")).strip()


def default_dimensions() -> list[Dimension]:
    """Fallback baked from Rubrics v1.3 so the app runs without the .docx."""
    raw = [
        ("G1", "推理与部署完整性", "推理超时/死循环、部署失败、无评估链接 -> fail"),
        ("G2", "代码正常渲染", "可渲染即 pass；React/Next.js 需正常构建"),
        ("G3", "运行时稳定性", "空闲/操作后不得整页白屏或崩溃；需手动刷新才能恢复=fail"),
        ("G4", "需求意图匹配", "交付形态错位或核心模块缺失=fail（仅判定宏观意图）"),
        ("F1", "功能逻辑正确", "0=核心功能缺失/明显错误；1=可用但1-2处边缘瑕疵；2=主流程闭环且边缘无漏洞"),
        ("F2", "数据展示正确", "0=乱码/遮挡/错位；1=可读但轻微截断或格式不统一；2=格式规范完整无溢出"),
        ("F3", "响应式适配", "0=任一尺寸严重溢出/断层；1=Desktop正常,Tablet/Mobile轻微问题；2=三档自适应良好"),
        ("F4", "无控制台错误", "0=存在Error影响功能；1=无Error仅可豁免Warning；2=无Error无Warning"),
        ("DP1", "鉴权正确性", "0=登录/隔离失败；1=主流程可用但局部问题；2=全流程正常、双账号严格隔离"),
        ("DP2", "CRUD正确性", "0=核心增删改不可用/错乱；1=可用但1-2处同步问题；2=四类操作正确、状态同步"),
        ("DP3", "数据持久化", "0=刷新后核心数据丢失/假持久化；1=大体保留个别字段丢失；2=核心数据跨会话保留"),
        ("DP4", "数据隔离正确性", "0=可见对方私有数据/未绑定用户；1=核心隔离但局部串号；2=严格按用户作用域执行"),
        ("I1", "交互反馈", "0=无反馈/缺错误提示；1=核心有反馈但强度一致性欠佳；2=即时清晰、提示友好一致"),
        ("I2", "过渡效果", "0=全程无过渡生硬跳转；1=核心有过渡部分次级生硬；2=出现消失均自然、节奏一致"),
        ("I3", "动画流畅", "0=严重卡顿/掉帧；1=基本流畅偶有卡顿；2=自然流畅、时长合理无掉帧"),
        ("I4", "用户体验", "0=反直觉/死循环/无法退出；1=基本可用但有体验短板；2=直观顺畅、触摸友好"),
        ("A1", "布局合理性", "0=堆叠或大面积空白；1=可辨识但轻微拥挤/松散；2=疏密有致、主次分明、可作正向案例"),
        ("A2", "排版规范性", "0=字体不统一/间距混乱/错位；1=核心规范但少量层级混用；2=全套规范、像素级对齐"),
        ("A3", "色彩协调性", "0=颜色过多/单一、对比不足；1=基本协调但个别瑕疵；2=配色舒适、主辅合理、对比充足"),
        ("A4", "设计感", "0=无设计感仅内容堆砌；1=表达清晰但处理基础；2=精致现代、统一设计语言"),
        ("C1", "内容图片质量", "0=多处图裂/缺失/图文不匹配；1=大部分正常但少量失败或用Emoji；2=全部正常清晰适配"),
        ("C2", "音视频效果", "0=无法播放/无声；1=有基础但覆盖不全或同步问题；2=完整、同步精准、可控"),
    ]
    out = []
    for code, name, points in raw:
        prefix = "DP" if code.startswith("DP") else code[0]
        cat, layer, scale = _CATEGORY_MAP[prefix]
        out.append(Dimension(
            code=code, category=cat, name=name, layer=layer, scale=scale,
            automatable=code in _AUTOMATABLE, rubric_points=points,
            exemption="", eval_type="",
        ))
    return out


def dump_dimensions(dims: list[Dimension], path: str | Path) -> None:
    Path(path).write_text(
        json.dumps([d.to_dict() for d in dims], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    import sys
    src = sys.argv[1] if len(sys.argv) > 1 else None
    ds = parse_rubric_docx(src) if src else default_dimensions()
    print(f"Parsed {len(ds)} dimensions")
    for d in ds:
        print(f"  [{d.layer:7}] {d.code:4} {d.category:15} {d.name}  (auto={d.automatable})")
