# -*- coding: utf-8 -*-
"""
Secret redaction for code exports.

Exports are pasted into AI assistants (SiemensGPT, Claude …). Code that talks to
company systems often carries passwords, tokens or connection strings; this
masks the *values* while keeping the structure so the export stays useful for
mapping connections between tools.
"""
from __future__ import annotations

import re
from typing import List, Tuple

MASK = "«REDACTED»"

_PATTERNS: List[Tuple[str, "re.Pattern[str]", str]] = [
    # -----BEGIN PRIVATE KEY----- blocks
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "-----BEGIN PRIVATE KEY-----" + MASK + "-----END PRIVATE KEY-----"),
    # key = "value" / key: 'value' for sensitive key names
    ("assignment", re.compile(
        r"""(?ix)
        (?P<key>["']?[\w.\-]*(?:password|passwd|pwd|secret|token|api[_\-]?key|apikey|access[_\-]?key|
             client[_\-]?secret|private[_\-]?key|auth[_\-]?key|sas|bearer|credential)s?[\w.\-]*["']?)
        (?P<sep>\s*(?:=|:|=>|:=)\s*)
        (?P<q>["'])(?P<val>[^"'\r\n]{3,})(?P=q)
        """), r"\g<key>\g<sep>\g<q>" + MASK + r"\g<q>"),
    # Authorization: Bearer xxx / Basic xxx
    ("auth_header", re.compile(r"(?i)(authorization\s*[:=]\s*[\"']?\s*(?:bearer|basic|token)\s+)[A-Za-z0-9._~+/=\-]{8,}"),
     r"\1" + MASK),
    # connection strings  Password=...; Pwd=...;
    ("conn_pwd", re.compile(r"(?i)((?:password|pwd|accountkey|sharedaccesskey)\s*=\s*)[^;\"'\s]+"), r"\1" + MASK),
    # credentials inside URLs  scheme://user:pass@host
    ("url_creds", re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://[^/\s:@\"']+:)[^@\s/\"']+(@)"), r"\1" + MASK + r"\2"),
    # well-known token formats
    ("aws_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b"), MASK),
    ("github_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr|github_pat)_[A-Za-z0-9_]{20,}\b"), MASK),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9\-]{10,}\b"), MASK),
    ("openai_like", re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_\-]{20,}\b"), MASK),
    ("google_api", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"), MASK),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\b"), MASK),
]


# The "assignment" pattern is very slow when the regex engine tries it at every
# position. Every match contains one of these words, so we only try it where one
# of them appears (same result, many times faster).
_KEYWORDS = re.compile(r"(?i)password|passwd|pwd|secret|token|api[_\-]?key|apikey|access[_\-]?key|"
                       r"private[_\-]?key|auth[_\-]?key|sas|bearer|credential")
# same words, case-sensitive on the lower-cased text (much faster than re.I)
_KEYWORDS_LOW = re.compile(_KEYWORDS.pattern.replace("(?i)", ""))
_WORD = re.compile(r"[\w.\-]*")
_WORD_CHAR = re.compile(r"[\w.\-]")


def _sub_assignment(pat: "re.Pattern[str]", repl: str, text: str, low: str) -> Tuple[str, int]:
    """Same result as pat.subn(repl, text) for the "assignment" pattern."""
    out: List[str] = []
    copied = 0   # text already written to `out`
    skip = 0     # positions before this were already tried
    n = 0
    # `low` has the same positions as `text`; None when lower() is not safe
    for hit in (_KEYWORDS_LOW.finditer(low) if low is not None else _KEYWORDS.finditer(text)):
        start = hit.start()
        if start < skip:
            continue
        while start > copied and _WORD_CHAR.match(text, start - 1):
            start -= 1
        if start > copied and text[start - 1] in "\"'":
            start -= 1
        m = pat.match(text, start)
        if m is None:
            skip = _WORD.match(text, hit.start()).end()
            continue
        out.append(text[copied:start])
        out.append(m.expand(repl))
        copied = skip = m.end()
        n += 1
    if not n:
        return text, 0
    out.append(text[copied:])
    return "".join(out), n


# A pattern can only match if the text contains one of its markers (lower case).
_MARKERS = {
    "private_key": ("private key-----",),
    "auth_header": ("authorization",),
    "conn_pwd": ("password", "pwd", "accountkey", "sharedaccesskey"),
    "url_creds": ("://",),
    "aws_key": ("akia",),
    "github_token": ("ghp_", "gho_", "ghu_", "ghs_", "ghr_", "github_pat_"),
    "slack_token": ("xox",),
    "openai_like": ("sk-",),
    "google_api": ("aiza",),
    "jwt": ("eyj",),
}


def redact(text: str) -> Tuple[str, int]:
    """Return (redacted_text, number_of_replacements)."""
    total = 0
    low = text.lower()
    # lower() cannot stand in for re.I on a few non-ASCII letters (ſ, K, İ, ı)
    exact = any(c in text for c in "\u017f\u212a\u0130\u0131")
    for name, pat, repl in _PATTERNS:
        if name == "assignment":
            # earlier replacements change positions, so lower the current text
            text, n = _sub_assignment(pat, repl, text, None if exact else text.lower())
        else:
            markers = _MARKERS.get(name)
            if markers and not exact and not any(k in low for k in markers):
                continue
            text, n = pat.subn(repl, text)
        total += n
    return text, total
