import logging
from functools import lru_cache

import yaml

from app.config import REPO_ROOT

LANGS = ("mr", "hi", "en")
logger = logging.getLogger(__name__)


@lru_cache
def load_templates() -> dict[str, dict[str, str]]:
    return yaml.safe_load((REPO_ROOT / "config" / "i18n.yaml").read_text(encoding="utf-8"))


def t(key: str, lang: str, **kw) -> str:
    templates = load_templates()
    entry = templates.get(key)
    if not entry:
        logger.warning("Missing UI template key %s; falling back to key name", key)
        return key
    target = lang if lang in LANGS else "en"
    text = entry.get(target)
    if not text:
        if target in ("mr", "hi"):
            logger.warning("Missing %s translation for UI key %s; falling back to English", target, key)
        text = entry.get("en", key)
    return str(text).format(**kw)


def status_name(status: str, lang: str) -> str:
    """A case status in words a citizen understands, never the internal code."""
    return t(f"status_{status}", lang)
