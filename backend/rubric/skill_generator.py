"""Generate one editable skill per rubric dimension.

For each dimension we emit:
  skills/<CODE>/SKILL.md      -> instructions the agent feeds to the vision-LLM
  skills/<CODE>/check.py      -> Playwright objective check (only for automatable dims)
  skills/<CODE>/meta.json     -> machine-readable metadata (category, scale, weights...)

Users edit SKILL.md or check.py freely; the agent re-reads them at run time, so an
edit changes scoring behaviour without touching the engine.
"""
from __future__ import annotations

import json
from pathlib import Path

from .rubric_parser import Dimension


# Playwright templates per automatable dimension. They return a dict:
#   {"score": int|None, "evidence": str, "exempt": bool}
# score=None means "objective signal inconclusive -> defer to vision-LLM".
_PLAYWRIGHT_TEMPLATES: dict[str, str] = {
    "G1": '''"""G1 推理与部署完整性 — deploy/reachability check."""
async def check(page, ctx):
    url = ctx["url"]
    try:
        resp = await page.goto(url, wait_until="domcontentloaded", timeout=ctx.get("timeout_ms", 15000))
    except Exception as e:
        return {"score": 0, "evidence": f"无法访问评估URL: {e}", "exempt": False}
    if resp is None:
        return {"score": 0, "evidence": "page.goto 未返回响应", "exempt": False}
    if resp.status >= 400:
        return {"score": 0, "evidence": f"HTTP {resp.status}", "exempt": False}
    return {"score": 1, "evidence": f"部署可达 HTTP {resp.status}", "exempt": False}
''',
    "G2": '''"""G2 代码正常渲染 — non-empty DOM / build success heuristic."""
async def check(page, ctx):
    await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
    text = (await page.inner_text("body")).strip()
    n_nodes = await page.eval_on_selector_all("body *", "els => els.length")
    if n_nodes < 3 and len(text) < 5:
        return {"score": 0, "evidence": f"渲染后内容近乎为空 (nodes={n_nodes})", "exempt": False}
    return {"score": 1, "evidence": f"正常渲染 (nodes={n_nodes}, text_len={len(text)})", "exempt": False}
''',
    "G3": '''"""G3 运行时稳定性 — idle white-screen + post-interaction crash probe."""
async def check(page, ctx):
    await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
    await page.wait_for_timeout(5000)  # idle >=5s per rubric
    vis = await page.evaluate("() => document.body && document.body.innerText.trim().length")
    if not vis:
        return {"score": 0, "evidence": "静置5s后整页白屏", "exempt": False}
    # probe first few buttons for post-click white screen
    buttons = await page.query_selector_all("button, a")
    for b in buttons[:5]:
        try:
            await b.click(timeout=1500)
            await page.wait_for_timeout(300)
            after = await page.evaluate("() => document.body.innerText.trim().length")
            if not after:
                return {"score": 0, "evidence": "操作后整页白屏", "exempt": False}
        except Exception:
            continue
    return {"score": 1, "evidence": "空闲与交互后均无白屏", "exempt": False}
''',
    "F4": '''"""F4 无控制台错误 — capture console errors/warnings during load + interaction."""
async def check(page, ctx):
    errors, warnings = [], []
    page.on("console", lambda m: (errors if m.type == "error" else warnings if m.type == "warning" else []).append(m.text))
    page.on("pageerror", lambda e: errors.append(str(e)))
    await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
    await page.wait_for_timeout(2000)
    if errors:
        return {"score": 0, "evidence": f"{len(errors)} console error(s): {errors[:3]}", "exempt": False}
    if warnings:
        return {"score": 1, "evidence": f"无Error, {len(warnings)} warning(s)", "exempt": False}
    return {"score": 2, "evidence": "控制台干净 (无Error/Warning)", "exempt": False}
''',
    "F3": '''"""F3 响应式适配 — overflow probe at Desktop/Tablet/Mobile. Inconclusive -> defer."""
async def check(page, ctx):
    sizes = {"Desktop": (1440, 900), "Tablet": (768, 1024), "Mobile": (375, 812)}
    overflow = {}
    for label, (w, h) in sizes.items():
        await page.set_viewport_size({"width": w, "height": h})
        await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
        sw = await page.evaluate("() => document.documentElement.scrollWidth")
        overflow[label] = sw > w + 4
    bad = [k for k, v in overflow.items() if v]
    # Objective signal only flags horizontal overflow; leave the 0/1/2 nuance to vision-LLM.
    return {"score": None, "evidence": f"横向溢出: {bad or '无'}", "exempt": False}
''',
    "C2": '''"""C2 音视频效果 — detect presence of <audio>/<video>; absence may be exempt."""
async def check(page, ctx):
    await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
    n_media = await page.eval_on_selector_all("audio, video", "els => els.length")
    if n_media == 0:
        return {"score": None, "evidence": "页面无音视频元素", "exempt": True}
    return {"score": None, "evidence": f"检测到 {n_media} 个音视频元素", "exempt": False}
''',
}

# Generic deferring stub for automatable dims without a bespoke template.
_GENERIC_CHECK = '''"""{code} {name} — objective probe stub. Edit to add a concrete check.
Return score=None to let the vision-LLM decide."""
async def check(page, ctx):
    await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
    return {{"score": None, "evidence": "无自动判定信号，交由 vision-LLM", "exempt": False}}
'''


def _skill_md(d: Dimension) -> str:
    scale_line = "pass/fail → 0 或 1" if d.scale == "0/1" else "0 / 1 / 2 三档"
    auto = "是 — 先跑 `check.py`，客观信号优先；不确定项再交给视觉模型" if d.automatable \
        else "否 — 纯视觉/主观判断，由 vision-LLM 看截图打分"
    exemption = d.exemption.strip() or "（无显式豁免；若该维度在本场景不适用，置空并从分母剔除）"
    return f"""---
code: {d.code}
category: {d.category}
layer: {d.layer}
scale: "{d.scale}"
automatable: {str(d.automatable).lower()}
---

# {d.code}：{d.name}

> 由 Rubrics v1.3 自动生成。可自由编辑——agent 在每次运行时重新读取本文件。

## 评估目标
判定本次 model 输出在「{d.name}」维度的表现，输出 **{scale_line}**。

## 可自动化
{auto}

## 评分参考（锚定标准）
{d.rubric_points or "（见 rubric 原文）"}

## 豁免规则
{exemption}

## 给视觉模型的指令（prompt 模板）
你是 WebDev 评估专家。请仅针对「{d.code} {d.name}」这一个维度打分，不要评价其它维度。
依据上面的「评分参考」与「豁免规则」，结合提供的截图/录屏帧、query 与运行证据，输出严格 JSON：

```json
{{"code": "{d.code}", "score": <{d.scale.replace('/', ' 或 ')}>, "exempt": <true|false>, "reason": "<≤60字中文依据>"}}
```

约束：
- 只能取 {d.scale} 中的值；命中豁免时 `exempt=true` 且该项不计入分母。
- `reason` 必须引用截图中可见的具体证据，禁止泛泛而谈。
"""


def generate_skills(dims: list[Dimension], skills_dir: str | Path) -> list[str]:
    skills_dir = Path(skills_dir)
    written = []
    for d in dims:
        ddir = skills_dir / d.code
        ddir.mkdir(parents=True, exist_ok=True)
        (ddir / "SKILL.md").write_text(_skill_md(d), encoding="utf-8")
        (ddir / "meta.json").write_text(
            json.dumps(d.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        if d.automatable:
            tmpl = _PLAYWRIGHT_TEMPLATES.get(d.code) or _GENERIC_CHECK.format(code=d.code, name=d.name)
            (ddir / "check.py").write_text(tmpl, encoding="utf-8")
        written.append(d.code)
    # index for the frontend
    (skills_dir / "index.json").write_text(
        json.dumps([d.to_dict() for d in dims], ensure_ascii=False, indent=2), encoding="utf-8")
    return written


if __name__ == "__main__":
    import sys
    from rubric_parser import parse_rubric_docx, default_dimensions
    src = sys.argv[1] if len(sys.argv) > 1 else None
    dims = parse_rubric_docx(src) if src else default_dimensions()
    out = sys.argv[2] if len(sys.argv) > 2 else "skills"
    codes = generate_skills(dims, out)
    print(f"Generated {len(codes)} skills -> {out}/  : {', '.join(codes)}")
