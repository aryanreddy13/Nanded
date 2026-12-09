from functools import lru_cache

import yaml

from app.config import REPO_ROOT

LANGS = ("mr", "hi", "en")


@lru_cache
def load_templates() -> dict[str, dict[str, str]]:
    return yaml.safe_load((REPO_ROOT / "config" / "i18n.yaml").read_text(encoding="utf-8"))


def t(key: str, lang: str, **kw) -> str:
    entry = load_templates()[key]
    return entry.get(lang if lang in LANGS else "en", entry["en"]).format(**kw)
