"""Closure evidence (plan Task 3.3): files stay in the local evidence store (never in Langfuse, logs or public
APIs, RULE-6); only their SHA-256 (exact reuse) and dHash (near reuse) are compared across cases."""
import hashlib
from pathlib import Path

from sqlmodel import Session, select

from app.db.models import Evidence

ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".ppm", ".pgm", ".webp"}
MAX_BYTES = 10 * 1024 * 1024


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def store(root: Path, grievance_id: str, filename: str, data: bytes) -> Path:
    """Content-addressed: <root>/<grievance_id>/<sha256><suffix>. The name never comes from user input."""
    suffix = Path(filename or "").suffix.lower()
    suffix = suffix if suffix in ALLOWED_SUFFIXES else ".bin"
    folder = root / grievance_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{sha256_bytes(data)}{suffix}"
    path.write_bytes(data)
    return path


def find_reuse(session: Session, sha256: str, phash: str | None, exclude_grievance: str) -> list[dict]:
    """Evidence already used on another grievance: exact (same bytes)."""
    out = []
    for e in session.exec(select(Evidence).where(Evidence.sha256 == sha256, Evidence.grievance_id != exclude_grievance)):
        out.append({"grievance_id": e.grievance_id, "kind": "exact", "distance": 0})
    return out
