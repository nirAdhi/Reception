import os

from dotenv import load_dotenv

load_dotenv()


def _b(name: str, default: bool = False) -> bool:
    v = os.environ.get(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


# --- Clinivoice backend (where completed/live calls are posted) ---
BACKEND_URL = os.environ.get("BACKEND_URL", "http://backend:8000").rstrip("/")
# The clinic API key the voice agent authenticates to the backend with
# (Authorization: Bearer <key>). Printed in the backend logs on first boot.
CLINIC_API_KEY = os.environ.get("CLINIC_API_KEY", "")
CLINIC_NAME = os.environ.get("CLINIC_NAME", "the clinic")

# --- Voice / server ---
PORT = int(os.environ.get("VOICE_PORT", "5050"))
# Which dialogue brain drives the turn-based (Twilio <Gather>) phone flow.
VOICE_BRAIN = os.environ.get("VOICE_BRAIN", "claude").lower()  # claude | openai
# Twilio <Say> voice + speech-recognition language for the turn-based flow.
TWILIO_VOICE = os.environ.get("TWILIO_VOICE", "Google.en-GB-Standard-A")
SPEECH_LANGUAGE = os.environ.get("SPEECH_LANGUAGE", "en-IE")
MAX_TURNS = int(os.environ.get("VOICE_MAX_TURNS", "12"))  # safety cap on conversation length

# --- Claude (Anthropic) ---
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
# Default per Anthropic guidance; set ANTHROPIC_MODEL=claude-haiku-4-5 for lower
# latency/cost on a phone line if you prefer.
ANTHROPIC_MODEL = os.environ.get("ANTHROPIC_MODEL", "claude-opus-5")

# --- OpenAI (turn-based brain and/or the Realtime media-stream bridge) ---
OPENAI_API_KEY = os.environ.get("OPENAI_API_KEY", "")
OPENAI_MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o")
OPENAI_REALTIME_MODEL = os.environ.get("OPENAI_REALTIME_MODEL", "gpt-realtime")
OPENAI_REALTIME_VOICE = os.environ.get("OPENAI_REALTIME_VOICE", "alloy")
