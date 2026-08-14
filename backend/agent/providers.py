"""Pluggable vision-LLM providers for subjective dimension scoring.

Selected via env PROVIDER = anthropic | ernie | openai | mock  (default: anthropic).
Each provider implements `score_dimension(skill_md, context, images) -> {score, exempt, reason}`.
The `mock` provider needs no network/keys and is used for offline demos & CI.
"""
from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Optional


def _extract_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if not m:
        return {}
    try:
        return json.loads(m.group(0))
    except Exception:
        return {}


def _b64(image_path: str | Path) -> tuple[str, str]:
    p = Path(image_path)
    data = base64.b64encode(p.read_bytes()).decode()
    media = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
    return media, data


class BaseProvider:
    name = "base"

    def score_dimension(self, skill_md: str, context: dict, images: list[str]) -> dict:
        raise NotImplementedError


class AnthropicProvider(BaseProvider):
    name = "anthropic"

    def __init__(self, model: str = "claude-opus-4-8"):
        from anthropic import Anthropic  # lazy import
        self.client = Anthropic(api_key=os.environ.get("ANTHROPIC_API_KEY"))
        self.model = os.environ.get("ANTHROPIC_MODEL", model)

    def score_dimension(self, skill_md: str, context: dict, images: list[str]) -> dict:
        content = []
        for img in images[:4]:
            media, data = _b64(img)
            content.append({"type": "image", "source": {
                "type": "base64", "media_type": media, "data": data}})
        ctx_txt = (f"query: {context.get('query','')}\n"
                   f"语义翻译: {context.get('translation','')}\n"
                   f"标签: {context.get('tags','')}  query语种: {context.get('query_lang','')}\n"
                   f"运行证据: {context.get('evidence','')}")
        content.append({"type": "text", "text": skill_md + "\n\n## 本次评估上下文\n" + ctx_txt})
        msg = self.client.messages.create(
            model=self.model, max_tokens=400,
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        return _normalise(_extract_json(text))


class OpenAIProvider(BaseProvider):
    name = "openai"

    def __init__(self, model: str = "gpt-4o"):
        from openai import OpenAI
        self.client = OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
        self.model = os.environ.get("OPENAI_MODEL", model)

    def score_dimension(self, skill_md: str, context: dict, images: list[str]) -> dict:
        content = [{"type": "text", "text": skill_md + f"\n\n上下文: {json.dumps(context, ensure_ascii=False)[:800]}"}]
        for img in images[:4]:
            media, data = _b64(img)
            content.append({"type": "image_url", "image_url": {"url": f"data:{media};base64,{data}"}})
        r = self.client.chat.completions.create(
            model=self.model, max_tokens=400,
            messages=[{"role": "user", "content": content}],
        )
        return _normalise(_extract_json(r.choices[0].message.content or ""))


class ErnieProvider(BaseProvider):
    """文心一言多模态。占位实现：按内部网关填好 ENDPOINT/鉴权即可启用。"""
    name = "ernie"

    def __init__(self, model: str = "ernie-4.5-vl"):
        import requests  # noqa
        self.endpoint = os.environ.get("ERNIE_ENDPOINT", "")
        self.token = os.environ.get("ERNIE_TOKEN", "")
        self.model = os.environ.get("ERNIE_MODEL", model)

    def score_dimension(self, skill_md: str, context: dict, images: list[str]) -> dict:
        import requests
        if not self.endpoint:
            raise RuntimeError("ERNIE_ENDPOINT 未配置。请在 .env 填写内部多模态网关地址。")
        ctx_txt = (f"query: {context.get('query','')}\n"
                   f"语义翻译: {context.get('translation','')}\n"
                   f"标签: {context.get('tags','')}  query语种: {context.get('query_lang','')}\n"
                   f"运行证据: {context.get('evidence','')}")
        content = []
        for img in images[:4]:
            media, data = _b64(img)
            content.append({"type": "image_url", "image_url": {"url": f"data:{media};base64,{data}"}})
        content.append({"type": "text", "text": skill_md + "\n\n## 本次评估上下文\n" + ctx_txt})
        payload = {
            "model": self.model,
            "messages": [{"role": "user", "content": content}],
            "max_tokens": 400,
        }
        base = self.endpoint.rstrip("/")
        url = base + "/chat/completions"
        resp = requests.post(url, json=payload,
                             headers={"Authorization": f"Bearer {self.token}"}, timeout=60)
        resp.raise_for_status()
        data = resp.json()
        text = data.get("result") or (data.get("choices") or [{}])[0].get("message", {}).get("content", "")
        return _normalise(_extract_json(text))


class MockProvider(BaseProvider):
    """Deterministic offline scorer. Heuristics from skill code + evidence text.
    Lets the entire pipeline run with no keys/network for demos & tests."""
    name = "mock"

    def score_dimension(self, skill_md: str, context: dict, images: list[str]) -> dict:
        code = _front_matter(skill_md).get("code", "")
        scale = _front_matter(skill_md).get("scale", "0/1/2")
        ev = str(context.get("evidence", "")).lower()
        max_v = 1 if scale == "0/1" else 2
        # crude deterministic heuristic so results are reproducible
        seed = sum(ord(ch) for ch in (code + str(context.get("data_id", "")) + str(context.get("model_id", ""))))
        if "白屏" in ev or "error" in ev or "无法访问" in ev:
            score = 0
        elif scale == "0/1":
            # gateway / binary: no real signal in offline mode -> pass
            score = 1
        elif "溢出" in ev and "无" not in ev:
            score = max(0, max_v - 1)
        else:
            score = [max_v, max_v, max_v - 1, max_v][seed % 4]
        return {"code": code, "score": int(max(0, min(max_v, score))),
                "exempt": False, "reason": f"[mock] 基于证据启发式: {ev[:30] or '默认'}"}


def _front_matter(md: str) -> dict:
    m = re.match(r"^---\n(.*?)\n---", md, re.DOTALL)
    out = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                out[k.strip()] = v.strip().strip('"')
    return out


def _normalise(d: dict) -> dict:
    if not d:
        return {"score": None, "exempt": False, "reason": "解析失败"}
    score = d.get("score")
    try:
        score = int(score) if score is not None else None
    except (TypeError, ValueError):
        score = None
    return {"code": d.get("code"), "score": score,
            "exempt": bool(d.get("exempt", False)), "reason": d.get("reason", "")}


_REGISTRY = {"anthropic": AnthropicProvider, "openai": OpenAIProvider,
             "ernie": ErnieProvider, "mock": MockProvider}


def get_provider(name: Optional[str] = None) -> BaseProvider:
    name = (name or os.environ.get("PROVIDER", "anthropic")).lower()
    cls = _REGISTRY.get(name, MockProvider)
    try:
        return cls()
    except Exception as e:
        print(f"[providers] '{name}' 初始化失败 ({e}); 回退到 mock。")
        return MockProvider()
