"""AI layer with automatic failover across free providers.

Order (change with AI_ORDER in .env): Groq -> NVIDIA -> Gemini -> custom LLM_*.
Every provider speaks the OpenAI chat format. If one fails (rate limit, outage, wrong model,
bad key, empty reply) Wafir moves to the next one and rests the failing one for a while.
Run `python ai_check.py` to see which providers work with your keys.
"""
import json
import re
import time

import config


class LLMNotConfigured(RuntimeError):
    pass


class AllProvidersFailed(RuntimeError):
    pass


class Provider:
    def __init__(self, name, base_url, api_key, model, extra=None, extra_tokens=0, auto_pick=False):
        self.name, self.base_url, self.api_key, self.model = name, base_url, api_key, model
        self.extra = extra or {}
        self.extra_tokens = extra_tokens
        self.auto_pick = auto_pick
        self.client = None
        self.resting_until = 0.0
        self.last_error = None

    @property
    def label(self):
        return f"{self.name}:{self.model}"

    def _client(self):
        if self.client is None:
            from openai import OpenAI
            self.client = OpenAI(base_url=self.base_url, api_key=self.api_key, timeout=90, max_retries=0)
        return self.client

    def pick_model(self):
        """Gemini renames models often: if ours isn't listed, use the newest available Flash."""
        if not self.auto_pick:
            return self.model
        try:
            ids = [m.id.split("/")[-1] for m in self._client().models.list()]
            if ids and self.model not in ids:
                flash = [i for i in ids if "flash" in i and not any(
                    x in i for x in ("image", "tts", "live", "audio", "embedding"))]
                if flash:
                    full = [i for i in flash if "lite" not in i]
                    self.model = sorted(full or flash)[-1]
        except Exception:
            pass
        self.auto_pick = False
        return self.model

    def complete(self, system, user, max_tokens, temperature):
        resp = self._client().chat.completions.create(
            model=self.pick_model(),
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            temperature=temperature,
            max_tokens=max_tokens + self.extra_tokens,
            **self.extra,
        )
        text = (resp.choices[0].message.content or "").strip()
        if not text:
            raise RuntimeError("empty reply")
        return text


_providers = None


def providers():
    """Build the provider chain from .env (once)."""
    global _providers
    if _providers is not None:
        return _providers
    found = {"groq": [], "nvidia": [], "gemini": [], "custom": []}
    if config.GROQ_API_KEY:
        for m in config.GROQ_MODELS:
            # gpt-oss models reason before answering: keep it short, leave room for the answer
            extra = {"reasoning_effort": "low"} if "gpt-oss" in m else {}
            found["groq"].append(Provider("Groq", "https://api.groq.com/openai/v1", config.GROQ_API_KEY, m,
                                          extra=extra, extra_tokens=1024 if extra else 0))
    if config.NVIDIA_API_KEY:
        found["nvidia"].append(Provider("NVIDIA", "https://integrate.api.nvidia.com/v1",
                                        config.NVIDIA_API_KEY, config.NVIDIA_MODEL))
    if config.GEMINI_API_KEY:
        found["gemini"].append(Provider("Gemini", "https://generativelanguage.googleapis.com/v1beta/openai/",
                                        config.GEMINI_API_KEY, config.GEMINI_MODEL,
                                        extra={"reasoning_effort": "low"}, extra_tokens=2048, auto_pick=True))
    if config.LLM_API_KEY and config.LLM_BASE_URL:
        found["custom"].append(Provider("Custom", config.LLM_BASE_URL, config.LLM_API_KEY, config.LLM_MODEL))
    order = config.AI_ORDER + [k for k in found if k not in config.AI_ORDER]
    _providers = [p for k in order for p in found.get(k, [])]
    return _providers


def reset_providers():
    global _providers
    _providers = None


def _rest_seconds(err):
    msg = str(err).lower()
    code = getattr(err, "status_code", None)
    if code == 429 or "rate" in msg or "quota" in msg or "resource_exhausted" in msg:
        return 60
    if code in (401, 403, 404) or "not found" in msg or "invalid api key" in msg or "permission" in msg:
        return 1800  # bad key / wrong model / region block: don't keep hammering it
    return 20  # timeouts, 5xx, empty replies


_last_used = None


def last_used():
    return _last_used


def chat(system, user, max_tokens=1500, temperature=0.1):
    global _last_used
    chain = providers()
    if not chain:
        raise LLMNotConfigured("no AI key in .env: add GROQ_API_KEY (console.groq.com) and/or "
                               "GEMINI_API_KEY (aistudio.google.com/apikey)")
    errors = []
    now = time.time()
    ready = [p for p in chain if p.resting_until <= now] or chain  # if all resting, try anyway
    for p in ready:
        try:
            text = p.complete(system, user, max_tokens, temperature)
            p.last_error = None
            _last_used = p.label
            return text
        except Exception as e:
            p.last_error = f"{type(e).__name__}: {str(e)[:160]}"
            p.resting_until = time.time() + _rest_seconds(e)
            errors.append(f"{p.label} -> {p.last_error}")
    raise AllProvidersFailed("all AI providers failed: " + " | ".join(errors))


def extract_json(text):
    """Pull the first JSON object/array out of a model reply."""
    text = re.sub(r"```(?:json)?", "", text)
    starts = [i for i in (text.find("{"), text.find("[")) if i != -1]
    if not starts:
        raise ValueError("no JSON in reply")
    start = min(starts)
    opener = text[start]
    closer = "}" if opener == "{" else "]"
    depth, in_str, esc = 0, False, False
    for i in range(start, len(text)):
        ch = text[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == opener:
            depth += 1
        elif ch == closer:
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unterminated JSON")


def chat_json(system, user, max_tokens=1500):
    reply = chat(system, user, max_tokens=max_tokens)
    try:
        return extract_json(reply)
    except Exception:
        reply = chat(system + "\nReturn ONLY valid JSON. No prose.", user, max_tokens=max_tokens)
        return extract_json(reply)


# ---------------- tasks ----------------
PARSE_SYSTEM = """You read grocery requests sent on WhatsApp in the UAE, often by elderly people,
in any language (Arabic, English, Hindi, Urdu, Malayalam, Tagalog...), sometimes as a voice-note transcript.
Return JSON:
{"language": "<ISO 639-1 code of the user's language>",
 "is_list": true|false,
 "items": [{"name": "<short English product name>", "qty": <number of packs/units, default 1>,
            "size": "<size if said, e.g. '2 L', '5 kg', '30 pcs', else ''>",
            "search": "<best English search phrase for a UAE supermarket website, include size/brand if given>"}]}
Rules: is_list=false if the message is not asking to buy products. Max 15 items. Merge duplicates.
Keep brands the user names (e.g. Almarai, Al Ain). Translate product names to English."""


def parse_list(text):
    data = chat_json(PARSE_SYSTEM, text, max_tokens=1200)
    items = []
    for it in (data.get("items") or [])[: config.MAX_ITEMS]:
        name = str(it.get("name", "")).strip()
        if not name:
            continue
        try:
            qty = max(1, int(round(float(it.get("qty") or 1))))
        except (TypeError, ValueError):
            qty = 1
        items.append({
            "name": name,
            "qty": qty,
            "size": str(it.get("size") or "").strip(),
            "search": str(it.get("search") or name).strip(),
        })
    return {
        "language": str(data.get("language") or "en")[:5].lower(),
        "is_list": bool(data.get("is_list")) and bool(items),
        "items": items,
    }


def translate(text, lang):
    if not lang or lang.startswith("en"):
        return text
    system = (f"Translate this WhatsApp message into the language with ISO code '{lang}'. "
              "Keep emojis, numbers, AED amounts, store names, card names and URLs exactly as they are. "
              "Use simple, warm words an elderly person understands. Return only the translation.")
    try:
        return chat(system, text, max_tokens=1500)
    except Exception:
        return text
