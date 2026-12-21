"""Redacts secrets/PII and bounds size BEFORE any text leaves the machine.

Order matters: control characters are stripped, secrets are redacted, and only
then is the text truncated, so a secret cannot survive by being split in half.
Redaction deliberately errs on the side of over-redacting.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

_ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

Pattern = tuple[str, "re.Pattern[str]", str]  # (name, regex, replacement)

DEFAULT_PATTERNS: tuple[Pattern, ...] = (
    ("private_key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?-----END [A-Z ]*PRIVATE KEY-----", re.S),
     "<REDACTED:private_key>"),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}"), "<REDACTED:jwt>"),
    ("aws_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"), "<REDACTED:aws_key>"),
    ("github_token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})\b"),
     "<REDACTED:github_token>"),
    ("slack_token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"), "<REDACTED:slack_token>"),
    ("api_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), "<REDACTED:api_key>"),
    ("url_credentials", re.compile(r"(?<=://)[^\s/:@]+:[^\s/@]+(?=@)"), "<REDACTED:url_credentials>"),
    ("auth_header", re.compile(r"(?i)\b(proxy-authorization|authorization)\s*[:=]\s*(?:(?:bearer|basic|token)\s+)?\S+"),
     r"\1: <REDACTED:auth_header>"),
    ("bearer", re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]{8,}"), "Bearer <REDACTED:bearer>"),
    # Whole header value: session ids are not recognisable by shape.
    ("cookie_header", re.compile(r"(?i)\b(set-cookie|cookie)\s*:[^\r\n]+"), r"\1: <REDACTED:cookie>"),
    ("azure_key", re.compile(r"(?i)\b(AccountKey|SharedAccessKey|SharedAccessSignature|sig)=[^;\s&\"']+"), r"\1=<REDACTED:azure_key>"),
    ("stripe_key", re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{10,}"), "<REDACTED:stripe_key>"),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}"), "<REDACTED:google_api_key>"),
    ("slack_webhook", re.compile(r"hooks\.slack\.com/services/[A-Za-z0-9/_-]+"), "hooks.slack.com/services/<REDACTED:slack_webhook>"),
    ("cli_secret_flag",
     re.compile(r"(?i)(--?(?:password|passwd|pwd|token|secret|api-?key|access-?key|auth-?token)\b)(\s+|=)(\"[^\"]*\"|'[^']*'|\S+)"),
     r"\1\2<REDACTED:secret>"),
    ("basic_auth_flag", re.compile(r"(?i)((?:\s-u|--user)\s+)([^\s:]+):\S+"), r"\1\2:<REDACTED:secret>"),
    ("secret_assignment",
     re.compile(r"(?i)\b([\w.-]*(?:api[_-]?key|secret|token|passw(?:or)?d|pwd|credential|private[_-]?key|access[_-]?key"
                r"|account[_-]?key|session[_-]?(?:id|key)|sessionid)[\w.-]*)([\"']?\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s\"',;]+)"),
     r"\1\2<REDACTED:secret>"),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<REDACTED:email>"),
    ("home_dir_posix", re.compile(r"(/(?:home|Users)/)[^/\s]+"), r"\1<user>"),
    ("home_dir_windows", re.compile(r"(?i)([A-Z]:\\Users\\)[^\\\s]+"), r"\1<user>"),
)


@dataclass(frozen=True, slots=True)
class SanitizedText:
    text: str
    redactions: dict[str, int] = field(default_factory=dict)
    truncated: bool = False

    @property
    def redaction_count(self) -> int:
        return sum(self.redactions.values())


class Sanitizer:
    def __init__(self, extra_patterns: Sequence[Pattern] = ()) -> None:
        self._patterns = (*DEFAULT_PATTERNS, *extra_patterns)

    def redact(self, text: str) -> SanitizedText:
        text = _CONTROL.sub("", _ANSI.sub("", text.replace("\r\n", "\n").replace("\r", "\n")))
        counts: dict[str, int] = {}
        for name, pattern, replacement in self._patterns:
            text, n = pattern.subn(replacement, text)
            if n:
                counts[name] = counts.get(name, 0) + n
        return SanitizedText(text, counts)

    def sanitize(self, text: str, *, max_chars: int | None = None, head_ratio: float = 0.3) -> SanitizedText:
        redacted = self.redact(text)
        if max_chars is None or len(redacted.text) <= max_chars:
            return redacted
        return SanitizedText(truncate_middle(redacted.text, max_chars, head_ratio), redacted.redactions, True)


def truncate_middle(text: str, max_chars: int, head_ratio: float = 0.3) -> str:
    """Keep the start and (more of) the end: for logs and tracebacks the end matters most."""
    if len(text) <= max_chars:
        return text
    marker = f"\n...[{len(text) - max_chars} characters truncated]...\n"
    budget = max_chars - len(marker)
    if budget <= 0:
        return text[:max_chars]
    head = int(budget * head_ratio)
    tail = budget - head
    return text[:head] + marker + (text[-tail:] if tail else "")
