"""Photo of a shopping list (handwritten or printed, any language) -> one line of items.

Uses vision models that are free to use: Gemini first, then a Groq vision model.
The photo is shrunk first (phone photos are large and slow to send), read once, and not stored.
"""
import base64
import io
import logging
import os

import requests

import config

log = logging.getLogger("wafir")

PROMPT = ("This photo should show a shopping or grocery list. It may be handwritten, in any language, "
          "on paper, a receipt or a screen. Write every item on ONE line in English, separated by commas, "
          "keeping quantities and sizes exactly as written (e.g. 'milk 2L, eggs 30, basmati rice 5kg'). "
          "Fix obvious spelling only. If you cannot see a shopping list, reply exactly NONE.")

GROQ_VISION_MODEL = os.getenv("GROQ_VISION_MODEL", "").strip()
_groq_vision = None  # picked once from Groq's model list


def shrink(content, mime, max_side=1280):
    """Make a phone photo small enough to send quickly (JPEG, longest side 1280 px).
    Without Pillow installed the photo is sent as it is."""
    try:
        from PIL import Image, ImageOps
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(content)))
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        out = io.BytesIO()
        im.save(out, "JPEG", quality=85)
        return out.getvalue(), "image/jpeg"
    except Exception:
        return content, mime


def _ask(base_url, key, model, data_url, extra=None, timeout=90):
    from openai import OpenAI
    client = OpenAI(base_url=base_url, api_key=key, timeout=timeout, max_retries=0)
    resp = client.chat.completions.create(
        model=model, temperature=0, max_tokens=400 + (2048 if extra else 0), **(extra or {}),
        messages=[{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": data_url}}]}])
    return (resp.choices[0].message.content or "").strip()


def _gemini_model():
    """The same Gemini model the rest of Wafir uses (picked from Google's list at start-up)."""
    import llm
    for p in llm.providers():
        if p.name.lower().startswith("gemini"):
            return p.pick_model()
    return config.GEMINI_MODEL


def _groq_vision_model():
    """Groq renames and retires models: use GROQ_VISION_MODEL, else pick a vision model it lists now."""
    global _groq_vision
    if GROQ_VISION_MODEL:
        return GROQ_VISION_MODEL
    if _groq_vision is None:
        _groq_vision = ""
        try:
            from openai import OpenAI
            ids = [m.id for m in OpenAI(base_url="https://api.groq.com/openai/v1", api_key=config.GROQ_API_KEY,
                                        timeout=20, max_retries=0).models.list()]
            for word in ("scout", "maverick", "vision", "llama-4"):
                hit = [i for i in ids if word in i.lower()]
                if hit:
                    _groq_vision = sorted(hit)[-1]
                    break
        except Exception:
            pass
    return _groq_vision


def read_list_from_bytes(content, mime="image/jpeg"):
    """Returns the list as one line, or '' if no list was found or no vision model answered."""
    content, mime = shrink(content, mime)
    data_url = f"data:{mime};base64,{base64.b64encode(content).decode()}"
    tries = []
    if config.GEMINI_API_KEY:
        tries.append(("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/",
                      config.GEMINI_API_KEY, _gemini_model, {"reasoning_effort": "low"}))
    if config.GROQ_API_KEY:
        tries.append(("Groq", "https://api.groq.com/openai/v1", config.GROQ_API_KEY, _groq_vision_model, None))
    for name, url, key, model_fn, extra in tries:
        model = model_fn()
        if not model:
            log.warning("photo reader %s: no vision model available", name)
            continue
        try:
            text = _ask(url, key, model, data_url, extra)
            if text:
                __import__("agent_trace").step("photo", f"list read from a photo by {name}:{model}")
                return "" if text.strip(" .").upper() == "NONE" else text.splitlines()[0].strip()
        except Exception as e:
            log.warning("photo reader %s (%s) failed: %s", name, model, type(e).__name__)
    return ""


def read_list_from_url(media_url, mime="image/jpeg"):
    """Download a Twilio WhatsApp photo (needs account auth) and read the list on it."""
    r = requests.get(media_url, auth=(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN), timeout=60)
    r.raise_for_status()
    return read_list_from_bytes(r.content, r.headers.get("Content-Type", mime).split(";")[0] or mime)
