"""F4 无控制台错误 — capture console errors/warnings during load + interaction."""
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
