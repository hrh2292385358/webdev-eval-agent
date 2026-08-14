---
code: F3
category: Functionality
layer: scoring
scale: "0/1/2"
automatable: true
---

# F3：响应式适配

> 由 Rubrics v1.3 自动生成。可自由编辑——agent 在每次运行时重新读取本文件。

## 评估目标
判定本次 model 输出在「响应式适配」维度的表现，输出 **0 / 1 / 2 三档**。

## 可自动化
是 — 先跑 `check.py`，客观信号优先；不确定项再交给视觉模型

## 评分参考（锚定标准）
评分参考：0 分=任一主流尺寸下出现严重溢出、断层或信息混乱。1 分=主档（Desktop）正常，Tablet/Mobile 存在轻微布局问题但不影响阅读；2 分=Desktop / Tablet / Mobile 三档下布局自适应良好，无溢出/重叠；

## 豁免规则
豁免内容说明：暂无豁免。

## 给视觉模型的指令（prompt 模板）
你是 WebDev 评估专家。请仅针对「F3 响应式适配」这一个维度打分，不要评价其它维度。
依据上面的「评分参考」与「豁免规则」，结合提供的截图/录屏帧、query 与运行证据，输出严格 JSON：

```json
{"code": "F3", "score": <0 或 1 或 2>, "exempt": <true|false>, "reason": "<≤60字中文依据>"}
```

约束：
- 只能取 0/1/2 中的值；命中豁免时 `exempt=true` 且该项不计入分母。
- `reason` 必须引用截图中可见的具体证据，禁止泛泛而谈。
