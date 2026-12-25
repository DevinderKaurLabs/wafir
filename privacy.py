"""Phone-number protection.

Phone numbers are never stored in plain text:
- hid(phone): a one-way scrambled ID (HMAC-SHA256 with PHONE_HASH_SALT), used to look people up.
- enc(phone): an encrypted copy (Fernet/AES with a key derived from PHONE_HASH_SALT), needed only
  to send WhatsApp messages (family approvals, petrol alerts).
Without the salt, wafir.db reveals no phone numbers. Keep PHONE_HASH_SALT safe: if you change or
lose it, existing users can't be matched and Wafir starts them fresh.
"""
import base64
import hashlib
import hmac
import logging
import re
import secrets

import config

log = logging.getLogger("wafir")
_fernet = None


def ensure_env_secret(name):
    """Return config.<name>; if empty, create a strong random value and save it to .env."""
    current = getattr(config, name, "")
    if current:
        return current
    if config.IN_CLOUD:
        import glob
        import os
        found = sorted(glob.glob("/etc/secrets/*") + glob.glob("/etc/secrets/.*"))
        log.error("Secret files Render gave Wafir: %s", found or "none")
        for f in found:
            try:
                names = [ln.split("=", 1)[0].strip() for ln in open(f, encoding="utf-8", errors="replace")
                         if "=" in ln and not ln.lstrip().startswith("#")]
                log.error("  %s holds settings named: %s", f, ", ".join(names) or "(none)")
            except OSError as e:
                log.error("  %s can't be read: %s", f, e)
        log.error("%s in normal environment variables: %s", name, "yes" if os.getenv(name) else "no")
        # A new random value on every cloud restart would lock out Muse (new key) and lose users
        # (new salt). In the cloud these must be set once in the host's environment settings.
        raise RuntimeError(f"{name} is not set. Add it in Render > Environment (copy it from your laptop's .env).")
    value = secrets.token_hex(32)
    env = config.BASE_DIR / ".env"
    try:
        lines = env.read_text(encoding="utf-8").splitlines() if env.exists() else []
        lines = [ln for ln in lines if not ln.startswith(f"{name}=")]
        lines.append(f"{name}={value}")
        env.write_text("\n".join(lines) + "\n", encoding="utf-8")
        log.warning("%s was empty: created a new one and saved it in .env. Keep it safe.", name)
    except OSError:
        log.warning("%s is empty and .env couldn't be written; using a temporary value until restart.", name)
    setattr(config, name, value)
    return value


def ensure_salt():
    """Create a strong salt and save it to .env on first run if none is set."""
    return ensure_env_secret("PHONE_HASH_SALT")


def _norm(phone):
    return re.sub(r"[^\d+]", "", phone or "")


def hid(phone):
    if not phone:
        return None
    key = ensure_salt().encode()
    return hmac.new(key, _norm(phone).encode(), hashlib.sha256).hexdigest()[:32]


def _f():
    global _fernet
    if _fernet is None:
        from cryptography.fernet import Fernet
        key = hashlib.sha256(("wafir-enc|" + ensure_salt()).encode()).digest()
        _fernet = Fernet(base64.urlsafe_b64encode(key))
    return _fernet


def enc(phone):
    return _f().encrypt(_norm(phone).encode()).decode() if phone else None


def dec(token):
    if not token:
        return None
    try:
        return _f().decrypt(token.encode()).decode()
    except Exception:
        return None


def mask(phone):
    """For logs: +9715•••••4567"""
    p = _norm(phone)
    return p[:5] + "•" * max(0, len(p) - 9) + p[-4:] if len(p) > 9 else "•••"


def reset_for_tests(salt):
    global _fernet
    config.PHONE_HASH_SALT = salt
    _fernet = None
