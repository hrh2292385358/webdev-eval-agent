"""G1 推理与部署完整性 — deploy/reachability check."""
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
