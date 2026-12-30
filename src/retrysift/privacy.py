# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Only send validated labels, categories and closed-vocabulary summaries to disk."""

from __future__ import annotations

import re

_LABEL = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,47}")
_SECRET = re.compile(
    r"(?i)secret|access.?token|auth.?token|passwd|password|bearer|credential|private.?key|api.?key|"
    r"^((sk|pk|rk)[_-]|gh[pousr]_|github_pat_|glpat-|xox[baprs]-|AKIA|ASIA|eyJ|hf_)|"
    r"[A-Za-z0-9]{25}|[0-9a-f]{20}"
)
_FAMILIES = (
    "ModuleNotFoundError",
    "ImportError",
    "TimeoutError",
    "FileNotFoundError",
    "PermissionError",
    "ConnectionRefusedError",
    "ConnectionResetError",
    "ConnectionError",
    "ValueError",
    "TypeError",
    "KeyError",
    "IndexError",
    "AttributeError",
    "SyntaxError",
    "AssertionError",
    "IsADirectoryError",
    "NotADirectoryError",
    "FileExistsError",
    "UnicodeDecodeError",
    "OSError",
    "RateLimitError",
    "ValidationError",
    "JSONDecodeError",
    "RuntimeError",
)
_EXCEPTION = re.compile(r"(?m)^[ \t]*(?:[\w.]+\.)?(" + "|".join(_FAMILIES) + r")(?=[:(\s]|$)")
_CODES = {
    -32700: "ParseError",
    -32600: "InvalidRequest",
    -32601: "MethodNotFound",
    -32602: "InvalidParams",
    -32603: "InternalError",
    -32002: "ResourceNotFound",
    -32001: "RequestTimeout",
    401: "Unauthorized",
    403: "Forbidden",
    404: "NotFound",
    429: "RateLimited",
    503: "Unavailable",
    "ETIMEDOUT": "TimeoutError",
    "ENOENT": "FileNotFoundError",
    "EACCES": "PermissionError",
}
# No values or keys from user objects are copied. Allow only entire, short error
# sentences composed of these words. Discard uncertain strings even if just one
# token is unfamiliar. No substring extraction or truncation of a raw message.
_WORDS = frozenset(
    """
a access already an available be blocked broken busy by cannot closed command
connect connection could create database denied directory disk does download
empty endpoint error exceeded exist exists failed failure file find forbidden
found full has host in insufficient invalid is limit locked memory missing network
no not of on open operation out path permission quota rate reached read rejected
remote request required resource response retry server service size space storage
such the timed timeout to token too unable unavailable unknown upload user was
with write writing exceeded refused reset quota exhausted maximum capacity exceeded
client limit many requests queue overflow lock held currently name resolution lookup
resolve exceeded expired authentication failed authorized readonly only
""".split()
)
_SUBJECTS = frozenset(
    """
access authentication command connection database directory disk endpoint file host
memory network path permission quota rate request requests resource server service
space storage timeout queue lock resolution
""".split()
)


def label(value: object) -> str | None:
    if isinstance(value, str) and _LABEL.fullmatch(value) and not _SECRET.search(value):
        return value
    return None


def safe_sentence(value: object) -> str | None:
    if not isinstance(value, str) or len(value) > 120 or not value.isascii():
        return None
    if not re.fullmatch(r"[A-Za-z ]+[.!]?", value) or _SECRET.search(value):
        return None
    words = value.lower().rstrip(".!").split()
    if 2 <= len(words) <= 16 and set(words) <= _WORDS and _SUBJECTS.intersection(words):
        return " ".join(words)
    return None


def failure_info(body: dict, redacted: bool) -> tuple[str | None, str | None]:
    """Inspect only protocol error fields. Entire other subtrees are omitted."""
    family = summary = None
    fields = [body]
    for key in ("data", "structuredContent"):
        if isinstance(body.get(key), dict):
            fields.append(body[key])
    for field in fields:
        code = field.get("code")
        if type(code) in (int, str):
            family = family or _CODES.get(code)
        for key in ("type", "name", "errorType"):
            if field.get(key) in _FAMILIES:
                family = family or field[key]
    texts = [field.get("message") for field in fields]
    if isinstance(body.get("content"), list):
        texts.extend(
            c.get("text")
            for c in body["content"][:8]
            if isinstance(c, dict) and c.get("type") == "text"
        )
    for text in texts:
        if not isinstance(text, str):
            continue
        if family is None and (match := _EXCEPTION.search(text)):
            family = match[1]
        if redacted and summary is None:
            summary = safe_sentence(text)
    return family, summary
