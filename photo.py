"""Photo of a shopping list (handwritten or printed, any language) -> one line of items.

Uses a vision model that is free to use: Gemini first, then Groq's Llama 4 Scout.
The photo is downloaded from Twilio, read once, and not stored.
"""
import base64
import logging

import requests

import config

log = logging.getLogger("wafir")

PROMPT = ("This photo should show a shopping or grocery list. It may be handwritten, in any language, "
          "on paper, a receipt or a screen. Write every item on ONE line in English, separated by commas, "
          "keeping quantities and sizes exactly as written (e.g. 'milk 2L, eggs 30, basmati rice 5kg'). "
          "Fix obvious spelling only. If you cannot see a shopping list, reply exactly NONE.")

GROQ_VISION_MODEL = "meta-llama/llama-4-scout-17b-16e-instruct"


def _ask(base_url, key, model, data_url, extra=None):
    from openai import OpenAI
    client = OpenAI(base_url=base_url, api_key=key, timeout=60, max_retries=0)
    resp = client.chat.completions.create(
        model=model, temperature=0, max_tokens=400 + (2048 if extra else 0), **(extra or {}),
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": data_url}}]}])
    return (resp.choices[0].message.content or "").strip()


def read_list_from_bytes(content, mime="image/jpeg"):
    """Returns the list as one line, or '' if no list was found or no vision model answered."""
    data_url = f"data:{mime};base64,{base64.b64encode(content).decode()}"
    tries = []
    if config.GEMINI_API_KEY:
        tries.append(("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/",
                      config.GEMINI_API_KEY, config.GEMINI_MODEL, {"reasoning_effort": "low"}))
    if config.GROQ_API_KEY:
        tries.append(("Groq", "https://api.groq.com/openai/v1", config.GROQ_API_KEY, GROQ_VISION_MODEL, None))
    for name, url, key, model, extra in tries:
        try:
            text = _ask(url, key, model, data_url, extra)
            if text:
                __import__("agent_trace").step("photo", f"list read from a photo by {name}:{model}")
                return "" if text.strip(" .").upper() == "NONE" else text.splitlines()[0].strip()
        except Exception as e:
            log.warning("photo reader %s failed: %s", name, type(e).__name__)
    return ""


def read_list_from_url(media_url, mime="image/jpeg"):
    """Download a Twilio WhatsApp photo (needs account auth) and read the list on it."""
    r = requests.get(media_url, auth=(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN), timeout=60)
    r.raise_for_status()
    return read_list_from_bytes(r.content, r.headers.get("Content-Type", mime).split(";")[0] or mime)
