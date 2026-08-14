"""C2 音视频效果 — detect presence of <audio>/<video>; absence may be exempt."""
async def check(page, ctx):
    await page.goto(ctx["url"], wait_until="networkidle", timeout=ctx.get("timeout_ms", 15000))
    n_media = await page.eval_on_selector_all("audio, video", "els => els.length")
    if n_media == 0:
        return {"score": None, "evidence": "页面无音视频元素", "exempt": True}
    return {"score": None, "evidence": f"检测到 {n_media} 个音视频元素", "exempt": False}
