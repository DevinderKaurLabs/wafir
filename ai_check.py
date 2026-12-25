"""Check which free AI services work with your keys.   Run:  python ai_check.py

For each provider in .env it sends two tiny test requests (plain reply + JSON) and shows
OK / FAIL, the model used and the speed. Wafir uses them in this order and switches
automatically when one fails.
"""
import sys
import time

import config
import llm

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


def mask(key):
    return (key[:4] + "…" + key[-3:]) if key and len(key) > 10 else ("set" if key else "missing")


def main():
    print("Keys in .env:")
    print(f"  GROQ_API_KEY    {mask(config.GROQ_API_KEY)}   models: {', '.join(config.GROQ_MODELS)}")
    print(f"  NVIDIA_API_KEY  {mask(config.NVIDIA_API_KEY)}")
    print(f"  GEMINI_API_KEY  {mask(config.GEMINI_API_KEY)}   model: {config.GEMINI_MODEL}")
    chain = llm.providers()
    if not chain:
        print("\n❌ No AI keys found. Add GROQ_API_KEY and/or GEMINI_API_KEY to .env")
        return 1
    print(f"\nFailover order: {' → '.join(p.label for p in chain)}\n")
    working = 0
    for p in chain:
        t0 = time.time()
        try:
            reply = p.complete("Reply with exactly: OK", "Test", 20, 0)
            data = llm.extract_json(p.complete(
                "Return only JSON.", 'Return {"items": ["milk", "eggs"], "language": "en"}', 200, 0))
            ok_json = isinstance(data, dict) and data.get("items")
            secs = time.time() - t0
            print(f"✅ {p.label:<45} {secs:4.1f}s  reply={reply[:20]!r}  json={'ok' if ok_json else 'odd'}")
            working += 1
        except Exception as e:
            print(f"❌ {p.label:<45} {type(e).__name__}: {str(e)[:150]}")
    print(f"\n{working} of {len(chain)} working.", "Wafir is ready." if working else
          "Fix at least one key before testing.")

    if config.GROQ_API_KEY:
        print("\nVoice notes: Groq Whisper will be used first (local model as backup).")
    else:
        print("\nVoice notes: local faster-whisper (add GROQ_API_KEY for faster transcription).")
    return 0 if working else 1


if __name__ == "__main__":
    sys.exit(main())
