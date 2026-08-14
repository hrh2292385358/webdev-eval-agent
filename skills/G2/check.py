"""G2 代码正常渲染 — non-empty DOM / build success heuristic."""
async def check(page, ctx):
    await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
    text = (await page.inner_text("body")).strip()
    n_nodes = await page.eval_on_selector_all("body *", "els => els.length")
    if n_nodes < 3 and len(text) < 5:
        return {"score": 0, "evidence": f"渲染后内容近乎为空 (nodes={n_nodes})", "exempt": False}
    return {"score": 1, "evidence": f"正常渲染 (nodes={n_nodes}, text_len={len(text)})", "exempt": False}
