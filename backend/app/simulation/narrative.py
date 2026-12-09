"""Optional Groq narrative enrichment; numeric simulation facts stay Python-owned."""

import json
import re
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.config import Settings

GROQ_CHAT_COMPLETIONS_URL = "https://api.groq.com/openai/v1/chat/completions"
NARRATIVE_PROMPT_VERSION = "support-narrative-v1"
ALLOWED_CATEGORIES = {"delivery", "quality", "refund", "payment", "product", "other"}
NUMBER_TOKENS = re.compile(
    r"\d|[$€£%]|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|hundred|thousand)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class SyntheticNarrative:
    text: str
    provider: str
    model: str
    prompt_version: str


class NarrativeProviderError(RuntimeError):
    """Raised when the configured narrative provider cannot return safe text."""


def _template(category: str, priority: str) -> str:
    return f"Synthetic {priority.lower()} priority support report about {category.lower()}."


def enrich_support_narrative(
    settings: Settings,
    category: str,
    priority: str,
) -> SyntheticNarrative:
    """Create clearly synthetic text from controlled facts, with an offline fallback."""
    if category not in ALLOWED_CATEGORIES:
        raise ValueError("Category must use a supported controlled label.")
    if priority not in {"LOW", "NORMAL", "HIGH"}:
        raise ValueError("Priority must be a supported controlled value.")

    if settings.groq_api_key is None or settings.groq_model is None:
        return SyntheticNarrative(
            text=_template(category, priority),
            provider="template",
            model="support-template-v1",
            prompt_version=NARRATIVE_PROMPT_VERSION,
        )

    request_body = {
        "model": settings.groq_model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "Write one short, clearly fictional support-ticket description using only the "
                    "provided category and priority. Do not invent names, dates, quantities, "
                    "money, causes, or resolutions. Return plain text only."
                ),
            },
            {"role": "user", "content": f"Category: {category}\nPriority: {priority}"},
        ],
        "max_tokens": 60,
        "temperature": 0.4,
    }
    request = Request(
        GROQ_CHAT_COMPLETIONS_URL,
        data=json.dumps(request_body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.groq_api_key.get_secret_value()}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            payload = json.loads(response.read(64_000))
    except (HTTPError, URLError, TimeoutError, OSError, json.JSONDecodeError) as error:
        raise NarrativeProviderError("Groq narrative generation failed.") from error

    try:
        text = payload["choices"][0]["message"]["content"].strip()
        model = payload.get("model", settings.groq_model)
    except (KeyError, IndexError, AttributeError, TypeError) as error:
        raise NarrativeProviderError("Groq returned an invalid narrative response.") from error
    if not text or len(text) > 500 or NUMBER_TOKENS.search(text):
        raise NarrativeProviderError("Groq returned an invalid or oversized narrative.")
    return SyntheticNarrative(
        text=text,
        provider="groq",
        model=str(model),
        prompt_version=NARRATIVE_PROMPT_VERSION,
    )
