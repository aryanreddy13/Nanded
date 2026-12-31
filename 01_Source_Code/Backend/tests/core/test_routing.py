from datetime import datetime, timedelta, timezone

from app.config import REPO_ROOT
from app.core.fcaw.profiles import load_profiles
from app.core.routing import RouteInput, route
from app.domain.loader import load_domain
from app.domain.models import Priority

DOMAIN = load_domain("district", REPO_ROOT)
PROFILES, TIERS = load_profiles(REPO_ROOT / "config" / "fcaw_profiles.yaml")
NOW = datetime(2026, 12, 1, 10, tzinfo=timezone.utc)
PLAIN = next(c for c in DOMAIN.categories.values() if not c.sensitive)


def inp(category=PLAIN, taluka="Loha", description="road broken", urgency="medium", citizens=1, load=None):
    return RouteInput(category=category, taluka=taluka, description=description, urgency=urgency,
                      distinct_citizens=citizens, open_load=load or {}, now=NOW)


def test_route_uses_master_department():
    r = route(inp(), DOMAIN, PROFILES, TIERS)
    assert r.department_id == PLAIN.responsible_department_id


def test_the_department_of_the_category_answers_however_busy_it_is():
    r = route(inp(load={o: 10_000 for o in DOMAIN.officers}), DOMAIN, PROFILES, TIERS)
    assert r.officer_id == r.department_id == PLAIN.responsible_department_id


def test_priority_counts_distinct_citizens_not_submissions():
    one_person = route(inp(citizens=1), DOMAIN, PROFILES, TIERS)
    five_people = route(inp(citizens=5), DOMAIN, PROFILES, TIERS)
    assert five_people.priority_fcaw.score > one_person.priority_fcaw.score


def test_priority_never_below_category_default():
    order = list(Priority)
    for cat in DOMAIN.categories.values():
        r = route(inp(category=cat, urgency="low"), DOMAIN, PROFILES, TIERS)
        assert order.index(r.priority) >= order.index(cat.default_priority)


def test_vulnerable_site_raises_priority_score():
    base = route(inp(description="road broken"), DOMAIN, PROFILES, TIERS)
    school = route(inp(description="road broken near the school gate"), DOMAIN, PROFILES, TIERS)
    marathi = route(inp(description="शाळेजवळ रस्ता खराब, शाळा"), DOMAIN, PROFILES, TIERS)
    assert school.priority_fcaw.signals["vulnerable_site"] == 1.0 and school.priority_fcaw.score > base.priority_fcaw.score
    assert marathi.priority_fcaw.signals["vulnerable_site"] == 1.0


def test_due_date_is_sla_days():
    r = route(inp(), DOMAIN, PROFILES, TIERS)
    assert r.due_at == NOW + timedelta(days=PLAIN.sla_days)
