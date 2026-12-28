# -*- coding: utf-8 -*-
"""
Masking for web captures: secrets in URLs (OAuth codes, tokens, signatures) and in
captured response / request bodies. Basic, rule-based protection — not a guarantee.
"""
from __future__ import annotations

import json
import re
from typing import Any, Tuple
from urllib.parse import unquote_plus, urlsplit, urlunsplit

from ..codex.redact import MASK, redact

URL_MASK = "REDACTED"  # plain ASCII so masked URLs stay readable (no %-encoding)

# query / fragment parameters whose values are credentials or one-time codes
SECRET_PARAMS = {
    "code", "state", "session_state", "nonce", "token", "access_token", "id_token", "refresh_token",
    "client_secret", "client_info", "password", "pwd", "passwd", "secret", "sig", "signature", "sas",
    "key", "apikey", "api_key", "api-key", "assertion", "samlresponse", "samlrequest", "relaystate",
    "x-amz-signature", "x-amz-credential", "x-amz-security-token", "se", "skoid", "sktid", "code_verifier",
    "code_challenge", "auth", "authorization", "jwt", "ticket", "otp",
}

# JSON keys whose values are masked in captured bodies
_SECRET_KEY = re.compile(
    r"(?i)(token|secret|passw|pwd|api[_\-]?key|apikey|consumer[_\-]?key|private[_\-]?key|credential|"
    r"authorization|cookie|signature|^key$|^code$|^sig$|client[_\-]?info|session[_\-]?id)")


def _mask_pairs(text: str) -> Tuple[str, bool]:
    """Mask secret ``k=v`` values in a query/fragment, keeping every other byte as it was."""
    if not text or "=" not in text:
        return text, False
    changed = False
    out = []
    for seg in text.split("&"):
        k, sep, v = seg.partition("=")
        if sep and v and unquote_plus(k).lower() in SECRET_PARAMS:
            out.append(k + "=" + URL_MASK)
            changed = True
        else:
            out.append(seg)
    return "&".join(out), changed


def mask_url(url: str) -> str:
    """Hide secret query/fragment values (``?code=…&state=…``) and ``user:pass@`` credentials."""
    if not url or not isinstance(url, str) or url.startswith(("data:", "blob:", "about:")):
        return url
    try:
        parts = urlsplit(url)
    except ValueError:
        return url
    query, q_changed = _mask_pairs(parts.query)
    fragment, f_changed = _mask_pairs(parts.fragment)
    netloc = parts.netloc
    if "@" in netloc and ":" in netloc.split("@", 1)[0]:
        netloc = netloc.split(":", 1)[0] + ":" + URL_MASK + "@" + netloc.split("@", 1)[1]
        q_changed = True
    if not (q_changed or f_changed):
        return url
    return urlunsplit((parts.scheme, netloc, parts.path, query, fragment))


def _mask_json(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: (MASK if (isinstance(k, str) and _SECRET_KEY.search(k) and v not in (None, "", [], {})
                             and not isinstance(v, (bool, int, float, dict, list)))
                    else _mask_json(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_mask_json(v) for v in obj]
    if isinstance(obj, str) and obj.startswith(("http://", "https://")):
        return mask_url(obj)
    return obj


def mask_body(text: str, content_type: str = "") -> Tuple[str, bool]:
    """Return (masked_text, is_json). JSON is pretty-printed with secret keys masked."""
    if text is None:
        return "", False
    stripped = text.lstrip()
    if "json" in (content_type or "").lower() or stripped[:1] in ("{", "["):
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            pass
        else:
            masked = json.dumps(_mask_json(data), indent=2, ensure_ascii=False)
            return redact(masked)[0], True
    return redact(text)[0], False


def safe_filename(text: str, limit: int = 60) -> str:
    s = re.sub(r"[^A-Za-z0-9._-]+", "_", text or "").strip("._")
    return (s[:limit] or "page").rstrip("._")
