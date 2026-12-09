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


def test_route_picks_least_loaded_in_jurisdiction():
    officers = [o for o in DOMAIN.officers.values()
                if o.department_id == PLAIN.responsible_department_id and o.level == 1 and "Loha" in o.jurisdiction_talukas]
    assert officers
    load = {o.officer_id: o.max_load - 1 for o in officers}
    best = officers[0]
    load[best.officer_id] = 0
    r = route(inp(load=load), DOMAIN, PROFILES, TIERS)
    assert r.officer_id == best.officer_id and not r.needs_supervisor
    assert "Loha" in DOMAIN.officers[r.officer_id].jurisdiction_talukas


def test_unknown_taluka_queues_supervisor():
    r = route(inp(taluka="Atlantis"), DOMAIN, PROFILES, TIERS)
    assert r.officer_id is None and r.needs_supervisor and r.department_id == PLAIN.responsible_department_id


def test_all_officers_full_queues_supervisor():
    full = {o.officer_id: o.max_load for o in DOMAIN.officers.values()}
    r = route(inp(load=full), DOMAIN, PROFILES, TIERS)
    assert r.officer_id is None and r.needs_supervisor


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
