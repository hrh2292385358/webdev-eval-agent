---
code: G3
category: Gateway
layer: gateway
scale: "0/1"
automatable: true
---

# G3：运行时稳定性

> 由 Rubrics v1.3 自动生成。可自由编辑——agent 在每次运行时重新读取本文件。

## 评估目标
判定本次 model 输出在「运行时稳定性」维度的表现，输出 **pass/fail → 0 或 1**。

## 可自动化
是 — 先跑 `check.py`，客观信号优先；不确定项再交给视觉模型

## 评分参考（锚定标准）
评估说明：空闲白屏：页面渲染后静置 ≥5s，不得因 hydration error、未捕获 Promise、循环 setState、async effect 异常等导致整页白屏或 Error Boundary 兜底崩溃；操作后白屏：所有可见可交互元素（按钮、链接、Tab、表单提交、CRUD 触发、路由跳转、Modal/Drawer 开关、菜单/下拉等）触发后，不得出现整页白屏、不可恢复崩溃或路由后无内容；可恢复性：不刷新页面应可继续使用，需手动刷新才能恢复判定为 fail。

## 豁免规则
（无显式豁免；若该维度在本场景不适用，置空并从分母剔除）

## 给视觉模型的指令（prompt 模板）
你是 WebDev 评估专家。请仅针对「G3 运行时稳定性」这一个维度打分，不要评价其它维度。
依据上面的「评分参考」与「豁免规则」，结合提供的截图/录屏帧、query 与运行证据，输出严格 JSON：

```json
{"code": "G3", "score": <0 或 1>, "exempt": <true|false>, "reason": "<≤60字中文依据>"}
```

约束：
- 只能取 0/1 中的值；命中豁免时 `exempt=true` 且该项不计入分母。
- `reason` 必须引用截图中可见的具体证据，禁止泛泛而谈。
