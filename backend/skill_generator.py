"""Generate one editable skill per rubric dimension.

For every dimension we emit `skills/<CODE>/SKILL.md` containing the scoring
contract the agent feeds to the vision-LLM. For automatable dimensions
(G1/G2/G3/F4) we additionally emit `skills/<CODE>/check.py` -- an editable
Playwright script whose `run(observation)` returns a 0/1 score + rationale.

These files are the user-editable surface: edit the markdown to tune how a
dimension is judged, edit check.py to tune deterministic checks.
"""
from __future__ import annotations
from pathlib import Path
from config import SKILLS_DIR
from rubric_parser import parse_rubric, parse_anchor_levels
from models import SkillMeta

SKILL_TEMPLATE = """---
code: {code}
name: {name}
group: {group}
layer: {layer}
scale: {scale}
eval_kind: {eval_kind}
automatable: {automatable}
editable: true        # edit anything below freely; the agent reloads on each run
---

# {code} — {name}

## 评分量级 (anchors)
{anchors}

## 评分要点 (from rubric)
{points}

## 豁免规则 (exemptions)
{exemption}

## 判分指令 (sent to the model)
你是一名严格的 WebDev 评估员。仅针对维度 **{code} {name}** 打分，量级为 **{scale}**。
依据上面的「评分要点」与「豁免规则」，对照提供的{evidence}进行判断。
{layer_instruction}

输出严格 JSON：
{{"score": <数字>, "exempted": <true|false>, "rationale": "<一句中文理由>"}}
"""

GATEWAY_INSTRUCTION = "这是门槛项：通过=1，不通过=0。判定宏观即可，不纠结细节。"
SCORE_INSTRUCTION = (
    "0 = 存在明显问题，显著影响体验；1 = 基本达标，有可感知但不致命的问题；"
    "2 = 完成度高、表现突出。命中豁免规则时 exempted=true 且 score 置空。"
)

PLAYWRIGHT_TEMPLATE = '''"""Editable Playwright check for {code} ({name}).

`run(obs)` receives the browser observation collected by agent/browser.py:
  obs = {{
    "reachable": bool,            # G1: deployment produced a reachable URL
    "rendered": bool,             # G2: page rendered non-empty DOM / built ok
    "white_screen_after_idle": bool,  # G3: blanked after >=5s idle
    "console_errors": [str],      # F4: console error messages
    "console_warnings": [str],
    "screenshots": {{viewport: path}},
  }}
Return: {{"score": int, "rationale": str}}.
Edit the thresholds/logic below to match your harness.
"""


def run(obs: dict) -> dict:
    {body}
'''

CHECK_BODIES = {
    "G1": (
        'if not obs.get("reachable"):\n'
        '        return {"score": 0, "rationale": "无可访问 URL / 部署失败 / 推理未收敛"}\n'
        '    return {"score": 1, "rationale": "部署成功且产出可访问环境"}'
    ),
    "G2": (
        'if not obs.get("rendered"):\n'
        '        return {"score": 0, "rationale": "页面无法渲染 / 构建失败"}\n'
        '    return {"score": 1, "rationale": "页面正常渲染（不计内容质量）"}'
    ),
    "G3": (
        'if obs.get("white_screen_after_idle"):\n'
        '        return {"score": 0, "rationale": "静置>=5s 后整页白屏 / Error Boundary 兜底"}\n'
        '    return {"score": 1, "rationale": "空闲与操作后均未白屏，无需手动刷新"}'
    ),
    "F4": (
        'errs = obs.get("console_errors") or []\n'
        '    warns = obs.get("console_warnings") or []\n'
        '    if errs:\n'
        '        return {"score": 0, "rationale": f"控制台存在 {len(errs)} 个 Error"}\n'
        '    if warns:\n'
        '        return {"score": 1, "rationale": f"无 Error，{len(warns)} 个可豁免 Warning"}\n'
        '    return {"score": 2, "rationale": "控制台无 Error 无 Warning，运行干净"}'
    ),
}


def generate_skills(rubric_path: str | Path) -> list[SkillMeta]:
    dims = parse_rubric(rubric_path)
    anchors = parse_anchor_levels(rubric_path)
    metas: list[SkillMeta] = []

    for d in dims:
        sdir = SKILLS_DIR / d.code
        sdir.mkdir(parents=True, exist_ok=True)
        skill_path = sdir / "SKILL.md"
        # do NOT clobber a user-edited skill
        if not skill_path.exists():
            evidence = "截图（desktop/tablet/mobile）与页面观测" if not d.automatable else "浏览器观测数据"
            instr = GATEWAY_INSTRUCTION if d.layer == "gateway" else SCORE_INSTRUCTION
            skill_path.write_text(SKILL_TEMPLATE.format(
                code=d.code, name=d.name, group=d.group, layer=d.layer,
                scale=d.scale, eval_kind=d.eval_kind, automatable=d.automatable,
                anchors=anchors or "见 rubric 0-2 锚定表", points=d.points or "—",
                exemption=d.exemption or "暂无豁免。", evidence=evidence,
                layer_instruction=instr,
            ), encoding="utf-8")

        script_path = None
        if d.automatable:
            script_path = sdir / "check.py"
            if not script_path.exists():
                script_path.write_text(PLAYWRIGHT_TEMPLATE.format(
                    code=d.code, name=d.name, body=CHECK_BODIES[d.code]
                ), encoding="utf-8")

        metas.append(SkillMeta(
            code=d.code, name=d.name, layer=d.layer, automatable=d.automatable,
            skill_path=str(skill_path),
            script_path=str(script_path) if script_path else None,
        ))
    return metas


def read_skill(code: str) -> dict:
    sdir = SKILLS_DIR / code
    md = (sdir / "SKILL.md")
    script = (sdir / "check.py")
    return {
        "code": code,
        "skill_md": md.read_text(encoding="utf-8") if md.exists() else "",
        "check_py": script.read_text(encoding="utf-8") if script.exists() else None,
    }


def write_skill(code: str, skill_md: str | None = None, check_py: str | None = None):
    sdir = SKILLS_DIR / code
    sdir.mkdir(parents=True, exist_ok=True)
    if skill_md is not None:
        (sdir / "SKILL.md").write_text(skill_md, encoding="utf-8")
    if check_py is not None:
        (sdir / "check.py").write_text(check_py, encoding="utf-8")


if __name__ == "__main__":
    import sys
    for m in generate_skills(sys.argv[1]):
        print(f"{m.code:4s} skill={m.skill_path}" + (f"  script={m.script_path}" if m.script_path else ""))
