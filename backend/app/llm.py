"""Provider-agnostic LLM adapter.

The LLM receives ONLY the optimiser's food basket (food ids + grams) and the output language -
never personal data. It must return a 7-day plan as JSON using those exact food ids.

Providers (selected by environment variables):
  GEMINI_API_KEY  [+ GEMINI_MODEL, default gemini-2.5-flash]   -> Google Gemini
  GROQ_API_KEY    [+ GROQ_MODEL, default openai/gpt-oss-120b]      -> Groq (OpenAI-compatible)
"""
from __future__ import annotations

import json
import os
import re
import time

import httpx

TIMEOUT = 60.0
MAX_WAIT_S = float(os.getenv("LLM_MAX_WAIT_S", "30"))   # longest rate-limit wait worth sitting through
QUOTA_MSG = "LLM quota exhausted"


def _load_dotenv() -> None:
    """Minimal .env loader (backend/.env), so keys never live in code."""
    from pathlib import Path
    env = Path(__file__).resolve().parents[1] / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_dotenv()


class LLMError(RuntimeError):
    pass


def available_provider() -> str | None:
    if os.getenv("GEMINI_API_KEY"):
        return "gemini"
    if os.getenv("GROQ_API_KEY"):
        return "groq"
    return None


def _gemini(prompt: str) -> str:
    model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"responseMimeType": "application/json", "temperature": 0.3},
    }
    r = httpx.post(url, json=body, timeout=TIMEOUT,
                   headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    if r.status_code != 200:
        raise LLMError(f"Gemini HTTP {r.status_code}: {r.text[:300]}")
    data = r.json()
    try:
        return "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
    except (KeyError, IndexError) as e:
        raise LLMError(f"Gemini returned no text: {str(data)[:300]}") from e


def _retry_after(r) -> float:
    """Seconds Groq asks us to wait (header or 'try again in 12.3s' in the message)."""
    h = r.headers.get("retry-after")
    if h:
        try:
            return float(h) + 1
        except ValueError:
            pass
    m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", r.text)
    if m:
        return int(m.group(1) or 0) * 60 + float(m.group(2)) + 1
    return 20.0


def _groq(prompt: str) -> str:
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
    # Free tier: 8,000 tokens/minute (prompt + max_tokens), so keep the reply budget at 6,000.
    body = {"model": model, "temperature": 0.3, "max_tokens": int(os.getenv("GROQ_MAX_TOKENS", "6000")),
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": "You reply with a single valid JSON object only."},
                         {"role": "user", "content": prompt}]}
    if "gpt-oss" in model:
        body["reasoning_effort"] = "low"   # keep tokens for the plan, not hidden reasoning
    for attempt in range(5):  # per-minute rate limits: wait as long as Groq asks, then retry
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=TIMEOUT,
                       headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"}, json=body)
        if r.status_code != 429:
            break
        wait = _retry_after(r)
        # Daily quota used up, or a long wait: fail fast so the user gets the template plan
        # instead of watching a spinner for minutes.
        if "per day" in r.text or wait > MAX_WAIT_S:
            raise LLMError(f"{QUOTA_MSG} (HTTP 429, retry in {wait:.0f}s)")
        time.sleep(wait)
    if r.status_code != 200:
        raise LLMError(f"Groq HTTP {r.status_code}: {r.text[:300]}")
    choice = r.json()["choices"][0]
    if choice.get("finish_reason") == "length":
        raise LLMError("Groq reply cut off at the token limit")
    return choice["message"]["content"]


def complete_json(prompt: str) -> tuple[dict, str, float]:
    """Return (parsed JSON, provider, latency_ms)."""
    provider = available_provider()
    if provider is None:
        raise LLMError("No LLM API key configured")
    t0 = time.perf_counter()
    for tries in range(3):  # transient network errors (connection reset, timeout): retry, then give up
        try:
            text = _gemini(prompt) if provider == "gemini" else _groq(prompt)
            break
        except httpx.HTTPError as e:
            if tries == 2:
                raise LLMError(f"Network error: {type(e).__name__}") from e
            time.sleep(10)
    ms = (time.perf_counter() - t0) * 1000
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    try:
        return json.loads(text), provider, ms
    except json.JSONDecodeError as e:
        raise LLMError(f"Invalid JSON from LLM: {e}") from e


PLAN_SCHEMA_HINT = """{
  "days": [
    {"day": 1, "meals": [
      {"meal": "breakfast|lunch|snack|dinner",
       "dish_en": "English dish name", "dish_hi": "Hindi dish name (Devanagari)",
       "ingredients": [{"food_id": "<id from basket>", "grams": <number>}],
       "recipe": ["short step", "short step"]}
    ]}
  ]
}"""


def build_plan_prompt(basket_lines: list[str], region_label: str, diet: str,
                      feedback: str | None = None, language: str = "en") -> str:
    lang_name = "Hindi (Devanagari script)" if language == "hi" else "simple English"
    p = f"""You are an Indian nutrition cook. Turn this WEEKLY household food basket into a
7-day meal plan of familiar, simple home-cooked {region_label} dishes.

STRICT RULES
1. Use ONLY these food_ids. Across all 7 days, the total grams of each food_id must equal the
   basket amount (within 3%). Do not add, remove or substitute foods. Salt, spices, water are free
   and must NOT be listed as ingredients.
2. Exactly 7 days; each day has breakfast, lunch, snack and dinner.
3. Diet type: {diet}. Respect it strictly.
4. Vary dishes across the week. "recipe" = at most 2 very short steps for a low-literacy reader.
5. Give dish names in both English and Hindi (Devanagari). Write the recipe steps in {lang_name} only.
6. Output JSON only, matching this shape:
{PLAN_SCHEMA_HINT}

WEEKLY BASKET (food_id: grams per WEEK, about grams per DAY - name).
Spread each food over the 7 days so the day amounts add up to the weekly total.
""" + "\n".join(basket_lines)
    if feedback:
        p += f"\n\nYOUR PREVIOUS ATTEMPT FAILED VALIDATION:\n{feedback}\nFix these errors exactly."
    return p


ASSIGN_SCHEMA_HINT = """{
  "days": [
    {"day": 1, "meals": [
      {"meal": "breakfast|lunch|snack|dinner",
       "dish_en": "English dish name", "dish_hi": "Hindi dish name (Devanagari)",
       "foods": ["<food_id from the basket>", "..."],
       "recipe": ["short step", "short step"]}
    ]}
  ]
}"""


def build_assign_prompt(basket_lines: list[str], region_label: str, diet: str,
                        feedback: str | None = None, language: str = "en") -> str:
    """The LLM chooses dishes and which basket foods go into each meal. It never writes
    quantities: the system splits each food's weekly grams over the meals that use it."""
    lang_name = "Hindi (Devanagari script)" if language == "hi" else "simple English"
    p = f"""You are an Indian home cook. Plan 7 days of familiar, simple {region_label} home meals
using ONLY the foods in this weekly basket. Do NOT give quantities - the system calculates them.

RULES
1. Exactly 7 days; each day has breakfast, lunch, snack and dinner.
2. Each meal lists the basket food_ids it uses (only ids from the list; salt, spices, water are free
   and must not be listed). Use EVERY food in the basket somewhere in the week, and use big items
   (more grams per day) on most days so portions stay realistic.
3. Diet type: {diet}. Respect it strictly.
4. Vary dishes across the week. Dish names in English and Hindi (Devanagari).
5. "recipe" = at most 2 very short steps, written in {lang_name}, for a low-literacy reader.
6. Output JSON only, matching this shape:
{ASSIGN_SCHEMA_HINT}

WEEKLY BASKET (food_id: about grams per day - name)
""" + "\n".join(basket_lines)
    if feedback:
        p += f"\n\nYOUR PREVIOUS ATTEMPT WAS REJECTED:\n{feedback}\nFix these problems."
    return p
