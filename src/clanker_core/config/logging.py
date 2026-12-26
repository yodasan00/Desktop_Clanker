"""Secret-redacting logging setup for Clanker."""

import logging
import re
from collections.abc import Iterable


_SECRET_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{16,}"),
    re.compile(r"(?i)(bearer\s+)[0-9A-Za-z\-._~+/]+=*"),
    re.compile(r"(?i)(api[_-]?key\s*[=:]\s*)[^\s,;\"']+"),
)


class SecretRedactingFilter(logging.Filter):
    """Logging filter that masks known secret patterns and explicit secret strings."""

    def __init__(self, explicit_secrets: Iterable[str] = ()) -> None:
        super().__init__()
        self._explicit_secrets = [s for s in explicit_secrets if s and len(s) >= 6]

    def redact(self, text: str) -> str:
        """Return *text* with any matching secrets replaced by [REDACTED]."""
        result = text
        for secret in self._explicit_secrets:
            if secret in result:
                result = result.replace(secret, "[REDACTED]")
        for pattern in _SECRET_PATTERNS:
            if pattern.groups:
                result = pattern.sub(r"\1[REDACTED]", result)
            else:
                result = pattern.sub("[REDACTED]", result)
        return result

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = self.redact(record.msg)
        if record.args:
            if isinstance(record.args, tuple):
                record.args = tuple(
                    self.redact(a) if isinstance(a, str) else a for a in record.args
                )
            elif isinstance(record.args, dict):
                record.args = {
                    k: self.redact(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
        return True


def configure_logging(
    level: str = "INFO",
    explicit_secrets: Iterable[str] = (),
) -> logging.Logger:
    """Configure root clanker_core logger with secret redaction."""
    logger = logging.getLogger("clanker_core")
    logger.setLevel(getattr(logging, level.upper(), logging.INFO))
    logger.handlers.clear()

    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)-7s | %(name)s | %(message)s")
    )
    handler.addFilter(SecretRedactingFilter(explicit_secrets=explicit_secrets))
    logger.addHandler(handler)
    logger.propagate = False
    return logger
