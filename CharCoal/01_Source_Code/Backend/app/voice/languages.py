"""Language code mapping loaded from config/language_codes.json (mr, hi, en)."""
import json
from functools import lru_cache
from pathlib import Path

from app.config import REPO_ROOT

SUPPORTED_LANGS = ("mr", "hi", "en")


@lru_cache
def load_language_codes(path: Path | None = None) -> dict[str, dict[str, str]]:
    p = path or (REPO_ROOT / "config" / "language_codes.json")
    return json.loads(p.read_text(encoding="utf-8"))


def normalize_lang(language: str | None, default: str = "en") -> str:
    if not language:
        return default
    code = language.strip().lower().split("-")[0]
    return code if code in SUPPORTED_LANGS else default


def provider_code(language: str | None, kind: str) -> str:
    lang = normalize_lang(language)
    codes = load_language_codes()
    return codes[lang][kind]
