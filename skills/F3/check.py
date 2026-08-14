"""F3 响应式适配 — overflow probe at Desktop/Tablet/Mobile. Inconclusive -> defer."""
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
