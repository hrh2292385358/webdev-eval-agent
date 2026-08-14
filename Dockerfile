# Real evaluation needs a browser that can reach the intranet (172.26.x.x) +
# your LLM API key. This image bundles Playwright + Chromium and runs the app
# on a host inside your network. (Vercel can't do this — public cloud can't
# route to intranet addresses.)
FROM mcr.microsoft.com/playwright/python:v1.44.0-jammy

WORKDIR /app

# App deps + real provider SDKs (anthropic / requests for ERNIE gateway).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt anthropic requests

COPY . .

# Real mode: use a real provider and the live browser capture.
ENV PROVIDER=anthropic \
    BROWSER_ENABLED=true \
    PYTHONUNBUFFERED=1

# Pre-generate skills from the bundled rubric if not already present.
RUN python -c "import os; \
from backend.rubric.rubric_parser import default_dimensions; \
from backend.rubric.skill_generator import generate_skills; \
(generate_skills(default_dimensions(), 'skills') if not os.path.exists('skills/index.json') else None)" || true

EXPOSE 8000
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
