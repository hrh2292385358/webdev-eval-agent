# WebDev Eval Agent

一个 **website-based agent**：上传待评估的 Excel 表格 → agent 按 Rubrics v1.3 逐行自动打分 → 回写并下载，全程保留原模板格式。每个评估维度对应一个**可编辑的 skill**（自动化维度还附带 Playwright 脚本），打分逻辑、权重、技能都能在网页里改，改完即时生效。

```
┌── 前端 (frontend/index.html, 单文件 SPA) ──────────────────────────┐
│  运行 · 技能编辑 · 回顾 · 权重                                       │
└───────────────┬───────────────────────────────────────────────────┘
                │ REST
┌───────────────▼─── 后端 (FastAPI, backend/main.py) ────────────────┐
│  rubric/      Rubrics.docx → 22 个结构化维度 → 生成 skills          │
│  excel/       表头自动识别维度列/输入列/汇总列，回写保留格式        │
│  agent/       providers(可插拔LLM) + browser(Playwright) + scorer  │
│               + weights(门槛层 + 分类加权 → 百分制)                 │
│  storage/     jobs + 回顾库(已填/未填)                              │
└────────────────────────────────────────────────────────────────────┘
```

## 快速开始

```bash
./run.sh                 # 建 venv、装依赖、生成技能、起服务
# 打开 http://127.0.0.1:8000
```

默认 `PROVIDER=mock`（离线、无需任何 key），整条链路即可跑通做演示。接真实模型：复制 `.env.example` 为 `.env` 填 key，运行时在前端选 provider，或 `export PROVIDER=anthropic`。

启用真实浏览器采集（截图 + console + check.py）：

```bash
pip install playwright && python -m playwright install chromium
```

> 评估目标是内网 URL（`10.x / 172.x`），所以本服务需部署在能访问这些地址的环境里。

## 评分逻辑（可在网页「权重」里改）

- **门槛层** G1–G4：pass/fail，任一 fail → 综合得分直接 0。
- **评分层** 18 维度（F/I/A/C，全栈场景加 DP）0/1/2，按**分类加权**汇总成百分制：
  每分类得分 = 未豁免维度分之和 / (2 × 未豁免维度数)，乘以分类权重。豁免维度自动从分母剔除。
- 默认分类权重 `F31 / I28 / A31 / C12` 由 200 行人工标注样本反推（mean abs err ≈ 1.76 分）。有官方 canonical 权重表直接替换 `config/weights.yaml`。

## Skills

`skills/<CODE>/` 下每个维度一份：
- `SKILL.md` — 评分锚点 + 豁免规则 + 给视觉模型的 prompt 模板（agent 运行时读取）
- `check.py` — 自动化维度的 Playwright 客观探针，返回 `{score, evidence, exempt}`；`score=None` 表示信号不足、交给视觉模型
- `meta.json` — 维度元数据

改 `SKILL.md` 或 `check.py` 后**下次运行即生效**，无需改引擎。Rubric 更新后点「从 rubric 重新生成」即可重建。

## 接入新 provider

在 `backend/agent/providers.py` 仿照 `MockProvider` 实现 `score_dimension(skill_md, context, images) -> {score, exempt, reason}`，注册进 `_REGISTRY`。ERNIE 已留好网关骨架，填 `ERNIE_ENDPOINT/ERNIE_TOKEN` 并对齐响应字段即可。

## 已知可调项

- 反推权重对极少数行误差较大（个别豁免/特殊行），有官方权重表请替换。
- `lang_consistency / margin_padding` 等附加质检项目前给的是占位逻辑，可各自加一个专门 skill 细化。
- 当前 jobs/库用本地 JSON 存储，多人协作可换成 SQLite/Postgres。
