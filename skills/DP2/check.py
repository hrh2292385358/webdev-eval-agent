"""DP2 CRUD 正确性 — objective probe stub. Edit to add a concrete check.
Return score=None to let the vision-LLM decide."""
async def check(page, ctx):
    await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
    return {"score": None, "evidence": "无自动判定信号，交由 vision-LLM", "exempt": False}
