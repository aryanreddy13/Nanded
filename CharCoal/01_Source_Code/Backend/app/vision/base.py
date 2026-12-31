"""Photo reading behind a small interface. Every reading is a recommendation (RULE-7): a citizen or an officer
decides. A provider runs on this machine and never sends the photo anywhere (RULE-6)."""
from dataclasses import dataclass
from typing import Protocol


class VisionError(Exception):
    """The model cannot run: callers fall back to a human, never to an automatic action (RULE-12)."""


class PhotoError(ValueError):
    """The upload is not a readable photo."""


@dataclass(frozen=True)
class PhotoLabel:
    name: str  # model class
    description: str
    confidence: float


@dataclass(frozen=True)
class PhotoReading:
    clear_issue: bool  # False: an ordinary scene, or nothing the model recognises
    labels: tuple[PhotoLabel, ...] = ()  # most likely first


class VisionProvider(Protocol):
    model: str

    def read(self, data: bytes, domain: str) -> PhotoReading: ...
