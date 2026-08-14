"""Playwright browser layer: capture screenshots across viewports, console logs,
and execute per-dimension check.py probes. Degrades gracefully if Playwright or
the target URL is unavailable (returns reachable=False) so the agent can still
score from skills/evidence or run in mock mode.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Optional

VIEWPORTS = {"desktop": (1440, 900), "tablet": (768, 1024), "mobile": (375, 812)}


async def capture(url: str, out_dir: str | Path, timeout_ms: int = 15000) -> dict:
    """Visit url, return {reachable, screenshots:{viewport:path}, console:{errors,warnings}, evidence}."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    result = {"reachable": False, "screenshots": {}, "console": {"errors": [], "warnings": []}, "evidence": ""}
    try:
        from playwright.async_api import async_playwright
    except Exception:
        result["evidence"] = "playwright 未安装；跳过浏览器采集"
        return result

    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            context = await browser.new_context()
            page = await context.new_page()
            page.on("console", lambda m: result["console"][
                "errors" if m.type == "error" else "warnings"].append(m.text)
                if m.type in ("error", "warning") else None)
            page.on("pageerror", lambda e: result["console"]["errors"].append(str(e)))
            try:
                resp = await page.goto(url, wait_until="networkidle", timeout=timeout_ms)
                result["reachable"] = bool(resp and resp.status < 400)
            except Exception as e:
                result["evidence"] = f"无法访问 {url}: {e}"
                await browser.close()
                return result
            for vp, (w, h) in VIEWPORTS.items():
                await page.set_viewport_size({"width": w, "height": h})
                await page.wait_for_timeout(400)
                shot = out_dir / f"{vp}.png"
                await page.screenshot(path=str(shot), full_page=(vp == "desktop"))
                result["screenshots"][vp] = str(shot)
            n_err = len(result["console"]["errors"])
            n_warn = len(result["console"]["warnings"])
            result["evidence"] = f"可达; console errors={n_err}, warnings={n_warn}"
            await browser.close()
    except Exception as e:
        result["evidence"] = f"浏览器采集异常: {e}"
    return result


async def run_check(check_path: str | Path, url: str, timeout_ms: int = 15000) -> dict:
    """Execute a dimension's check.py `check(page, ctx)` and return its dict."""
    check_path = Path(check_path)
    if not check_path.exists():
        return {"score": None, "evidence": "无 check.py", "exempt": False}
    try:
        from playwright.async_api import async_playwright
    except Exception:
        return {"score": None, "evidence": "playwright 未安装", "exempt": False}

    spec = importlib.util.spec_from_file_location(f"check_{check_path.parent.name}", check_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    if not hasattr(mod, "check"):
        return {"score": None, "evidence": "check.py 缺少 check()", "exempt": False}
    try:
        async with async_playwright() as p:
            browser = await p.chromium.launch(headless=True)
            page = await (await browser.new_context()).new_page()
            try:
                res = await mod.check(page, {"url": url, "timeout_ms": timeout_ms})
            finally:
                await browser.close()
            return res
    except Exception as e:
        return {"score": None, "evidence": f"check 执行异常: {e}", "exempt": False}
