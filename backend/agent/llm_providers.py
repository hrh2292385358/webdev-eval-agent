"""Pluggable vision-LLM providers for subjective dimension scoring.

Every provider exposes `score(skill_md, prompt, image_paths) -> dict`
returning {"score", "exempted", "rationale"}. Switch via LLM_PROVIDER env.

`mock` runs fully offline (no network/keys) so the whole pipeline is testable.
"""
from __future__ import annotations
import base64, json, hashlib, re
from pathlib import Path
import config


def _extract_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        return {"score": None, "exempted": False, "rationale": text[:120]}
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return {"score": None, "exempted": False, "rationale": "parse_error"}


def _b64(path: str) -> tuple[str, str]:
    data = base64.b64encode(Path(path).read_bytes()).decode()
    media = "image/png" if path.lower().endswith("png") else "image/jpeg"
    return media, data


class MockProvider:
    """Deterministic offline scorer. Stable per (code,data_id) so demo runs reproduce."""
    name = "mock"

    def score(self, skill_md, prompt, image_paths, code="", data_id=""):
        scale_two = "0/1/2" in skill_md
        h = int(hashlib.md5(f"{code}:{data_id}".encode()).hexdigest(), 16)
        if "0/1\n" in skill_md or skill_md.count("0/1") and not scale_two:
            s = 1  # gateway: assume pass in offline mode
        else:
            s = [1, 2, 2][h % 3]
        return {"score": s, "exempted": False,
                "rationale": f"[mock] 依据 {code} 量级离线给分", "source": "mock"}


class AnthropicProvider:
    name = "anthropic"

    def __init__(self):
        import anthropic
        self.client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
        self.model = config.ANTHROPIC_MODEL

    def score(self, skill_md, prompt, image_paths, code="", data_id=""):
        content = [{"type": "text", "text": skill_md + "\n\n" + prompt}]
        for p in image_paths or []:
            media, data = _b64(p)
            content.append({"type": "image",
                            "source": {"type": "base64", "media_type": media, "data": data}})
        msg = self.client.messages.create(
            model=self.model, max_tokens=400,
            messages=[{"role": "user", "content": content}])
        out = _extract_json("".join(b.text for b in msg.content if b.type == "text"))
        out["source"] = "vision-llm"
        return out


class OpenAIProvider:
    name = "openai"

    def __init__(self):
        from openai import OpenAI
        self.client = OpenAI(api_key=config.OPENAI_API_KEY)
        self.model = config.OPENAI_MODEL

    def score(self, skill_md, prompt, image_paths, code="", data_id=""):
        content = [{"type": "text", "text": skill_md + "\n\n" + prompt}]
        for p in image_paths or []:
            media, data = _b64(p)
            content.append({"type": "image_url",
                            "image_url": {"url": f"data:{media};base64,{data}"}})
        r = self.client.chat.completions.create(
            model=self.model, max_tokens=400,
            messages=[{"role": "user", "content": content}])
        out = _extract_json(r.choices[0].message.content)
        out["source"] = "vision-llm"
        return out


class ErnieProvider:
    """文心一言 VL via OpenAI-compatible endpoint (set ERNIE_BASE_URL)."""
    name = "ernie"

    def __init__(self):
        from openai import OpenAI
        self.client = OpenAI(api_key=config.ERNIE_API_KEY, base_url=config.ERNIE_BASE_URL)
        self.model = config.ERNIE_MODEL

    score = OpenAIProvider.score


def get_provider():
    return {
        "anthropic": AnthropicProvider,
        "openai": OpenAIProvider,
        "ernie": ErnieProvider,
        "mock": MockProvider,
    }.get(config.LLM_PROVIDER, MockProvider)()
