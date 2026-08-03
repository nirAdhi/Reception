"""Pluggable dialogue brain for the turn-based (Twilio <Gather>) phone flow.

A brain does two things:
  reply(history)   -> (spoken_text, finished)   one conversational turn
  extract(transcript) -> dict                   one-shot structured intake

Two implementations ship: ClaudeBrain (now) and OpenAIBrain (when you add a key).
SDK imports are lazy so the service (and its tests, which inject a fake brain)
run without either SDK installed.
"""

from __future__ import annotations

import json
import logging

from . import config
from .prompt import EXTRACT_SYSTEM, SYSTEM_PROMPT, intake_json_schema

log = logging.getLogger("voice.brain")

END_MARKER = "<<END>>"


class ClaudeBrain:
    """Anthropic Messages API. Text reply per turn; structured extraction at the end."""

    def __init__(self) -> None:
        self._client = None

    def _c(self):
        if self._client is None:
            import anthropic  # lazy

            self._client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY or None)
        return self._client

    def reply(self, history: list[dict]) -> tuple[str, bool]:
        resp = self._c().messages.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=300,
            system=SYSTEM_PROMPT,
            messages=history,
            # Keep thinking on (recommended on Opus 5) but at low effort for phone latency.
            thinking={"type": "adaptive"},
            output_config={"effort": "low"},
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text").strip()
        finished = END_MARKER in text
        text = text.replace(END_MARKER, "").strip()
        return text, finished

    def extract(self, transcript: str) -> dict:
        import anthropic  # noqa: F401  (ensures SDK present)

        resp = self._c().messages.create(
            model=config.ANTHROPIC_MODEL,
            max_tokens=700,
            system=EXTRACT_SYSTEM,
            messages=[{"role": "user", "content": transcript}],
            output_config={"format": {"type": "json_schema", "schema": intake_json_schema()},
                           "effort": "low"},
        )
        text = "".join(b.text for b in resp.content if getattr(b, "type", None) == "text")
        try:
            return json.loads(text)
        except Exception:  # noqa: BLE001
            return {}


class OpenAIBrain:
    """OpenAI Chat Completions turn-based brain (for when you add an OpenAI key)."""

    def __init__(self) -> None:
        self._client = None

    def _c(self):
        if self._client is None:
            from openai import OpenAI  # lazy

            self._client = OpenAI(api_key=config.OPENAI_API_KEY or None)
        return self._client

    def reply(self, history: list[dict]) -> tuple[str, bool]:
        messages = [{"role": "system", "content": SYSTEM_PROMPT}] + history
        resp = self._c().chat.completions.create(
            model=config.OPENAI_MODEL, max_tokens=300, messages=messages,
        )
        text = (resp.choices[0].message.content or "").strip()
        finished = END_MARKER in text
        return text.replace(END_MARKER, "").strip(), finished

    def extract(self, transcript: str) -> dict:
        resp = self._c().chat.completions.create(
            model=config.OPENAI_MODEL, max_tokens=700,
            messages=[
                {"role": "system", "content": EXTRACT_SYSTEM},
                {"role": "user", "content": transcript},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "intake", "schema": intake_json_schema(), "strict": True},
            },
        )
        try:
            return json.loads(resp.choices[0].message.content or "{}")
        except Exception:  # noqa: BLE001
            return {}


def get_brain():
    if config.VOICE_BRAIN == "openai":
        return OpenAIBrain()
    return ClaudeBrain()
