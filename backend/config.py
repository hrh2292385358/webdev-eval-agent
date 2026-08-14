"""Central configuration. Reads from environment with sane defaults."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT / "skills"
# On a read-only serverless filesystem (e.g. Vercel) only /tmp is writable.
_default_data = "/tmp/data" if os.getenv("VERCEL") else str(ROOT / "data")
DATA_DIR = Path(os.getenv("DATA_DIR", _default_data))
UPLOADS_DIR = DATA_DIR / "uploads"
OUTPUTS_DIR = DATA_DIR / "outputs"
SCREENSHOTS_DIR = DATA_DIR / "screenshots"
DB_PATH = DATA_DIR / "library.db"

for d in (SKILLS_DIR, UPLOADS_DIR, OUTPUTS_DIR, SCREENSHOTS_DIR):
    d.mkdir(parents=True, exist_ok=True)

# ---- LLM provider ----
# one of: anthropic | openai | ernie | mock
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-opus-4-8")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5.1")
ERNIE_API_KEY = os.getenv("ERNIE_API_KEY", "")
ERNIE_BASE_URL = os.getenv("ERNIE_BASE_URL", "")
ERNIE_MODEL = os.getenv("ERNIE_MODEL", "ernie-4.5-vl")

# ---- browser automation ----
# When false (e.g. this sandbox), the browser layer returns mock observations
# so the full pipeline still runs offline against the sample.
BROWSER_ENABLED = os.getenv("BROWSER_ENABLED", "false").lower() == "true"
BROWSER_VIEWPORTS = {
    "desktop": (1440, 900),
    "tablet": (768, 1024),
    "mobile": (390, 844),
}
PAGE_SETTLE_MS = int(os.getenv("PAGE_SETTLE_MS", "5000"))  # G3 idle white-screen check
