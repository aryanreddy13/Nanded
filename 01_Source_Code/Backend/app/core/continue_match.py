"""Which unfinished complaint does the citizen mean? Compares what they say now with drafts they left open.

The caller of this module has already narrowed the drafts to the citizen's own. The kind of problem must be the same, and a
place that was named must not contradict the saved one. When two fit equally, nothing is chosen (RULE-12)."""
import re

from app.agents.nodes.intake import DraftOut, _intake_rules
from app.domain.models import DomainConfig

SAME_KIND, NEAR_KIND, SAME_WORDS = 3, 1, 1


def _words(*texts: str | None) -> set[str]:
    r"""Words that can tell one problem from another. The range keeps Devanagari words whole (vowel signs are not in \w)."""
    common = set(_intake_rules().get("continue_common_words") or [])
    return {w for t in texts for w in re.findall(r"[\w\u0900-\u0963]{4,}", (t or "").lower())} - common


def _kinds(d: DraftOut) -> tuple[str | None, set[str]]:
    first = d.category_suggestion or d.category_guess
    return (first.category_id if first else None), set(d.other_guesses)


def says_something(now: DraftOut, words: str) -> bool:
    return bool(_kinds(now)[0] or _words(words))


def score(now: DraftOut, taluka: str | None, words: str, saved: DraftOut, domain: DomainConfig) -> int:
    """0: not this one."""
    if taluka and saved.location.taluka and taluka != saved.location.taluka:
        return 0
    kind, others = _kinds(now)
    was, was_others = _kinds(saved)
    if kind and was:
        near = kind in was_others or was in others or domain.categories[kind].category == domain.categories[was].category
        points = SAME_KIND if kind == was else NEAR_KIND if near else 0
    else:  # one of them has no category (none fits, or the model was away): the problem's own words must be the same
        places = _words(*(p.id for p in domain.places), saved.location.taluka, saved.location.locality)
        points = SAME_WORDS if (_words(now.english_text, words) & _words(saved.english_text, saved.raw_text)) - places else 0
    if not points:
        return 0
    points += bool(taluka and taluka == saved.location.taluka)
    return points + bool(_words(saved.location.locality) & _words(now.location.locality, words))


def choose(scores: list[int], places: list[tuple], ages_h: list[float], hours_ago: float | None) -> int | None:
    """The index of the one that is meant; -1: several fit equally; None: none fits."""
    best = max(scores, default=0)
    if not best:
        return None
    top = [i for i, s in enumerate(scores) if s == best]
    if len(top) > 1 and hours_ago is not None:
        top.sort(key=lambda i: abs(ages_h[i] - hours_ago))
        if abs(ages_h[top[1]] - hours_ago) - abs(ages_h[top[0]] - hours_ago) >= 1:  # clearly nearer
            return top[0]
    if len({places[i] for i in top}) == 1:  # the same matter told twice: the latest
        return min(top, key=lambda i: ages_h[i])
    return -1
