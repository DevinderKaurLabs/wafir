"""Voice notes -> text. Groq Whisper (free, fast) first; local faster-whisper as backup.
Handles Arabic, English, Hindi, Urdu, Malayalam, Tagalog..."""
import logging
import os
import tempfile

import requests

import config

log = logging.getLogger("wafir")

# Whisper's verbose output names languages in English; map the common UAE ones to ISO codes
LANG_CODES = {"arabic": "ar", "english": "en", "hindi": "hi", "urdu": "ur", "malayalam": "ml",
              "tagalog": "tl", "filipino": "tl", "bengali": "bn", "tamil": "ta", "persian": "fa",
              "russian": "ru", "french": "fr", "punjabi": "pa", "nepali": "ne", "sinhala": "si"}

_model = None


def _lang_code(lang):
    if not lang:
        return None
    lang = str(lang).lower().strip()
    return lang if len(lang) <= 3 else LANG_CODES.get(lang)


def transcribe_groq(path):
    from openai import OpenAI
    client = OpenAI(base_url="https://api.groq.com/openai/v1", api_key=config.GROQ_API_KEY,
                    timeout=60, max_retries=0)
    with open(path, "rb") as f:
        r = client.audio.transcriptions.create(model=config.GROQ_WHISPER_MODEL, file=f,
                                               response_format="verbose_json")
    return (getattr(r, "text", "") or "").strip(), _lang_code(getattr(r, "language", None))


def transcribe_local(path):
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        _model = WhisperModel(config.WHISPER_MODEL, device="cpu", compute_type="int8")
    segments, info = _model.transcribe(path, beam_size=1, vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip(), info.language


def transcribe_file(path):
    if config.GROQ_API_KEY:
        try:
            text, lang = transcribe_groq(path)
            if text:
                return text, lang
        except Exception as e:
            log.warning("Groq Whisper failed, using local model: %s", e)
    return transcribe_local(path)


def transcribe_url(media_url):
    """Download a Twilio WhatsApp voice note (needs account auth) and transcribe it."""
    r = requests.get(media_url, auth=(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN), timeout=60)
    r.raise_for_status()
    fd, path = tempfile.mkstemp(suffix=".ogg")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(r.content)
        return transcribe_file(path)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
