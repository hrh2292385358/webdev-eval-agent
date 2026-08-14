"""G3 运行时稳定性 — idle white-screen + post-interaction crash probe."""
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
