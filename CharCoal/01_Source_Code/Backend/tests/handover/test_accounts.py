"""One account for each department and one supervisor; nobody else."""
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.auth import set_password
from app.config import Settings
from app.domain.loader import load_domain
from app.domain.models import AccountsConfig
from app.main import create_app
from app.rules.bundle import apply_to, read
from tests.auth import auth
from tests.rules.helpers import files

ROOT = Settings().repo_root


@pytest.mark.parametrize("name,first,many", [("district", "D001", 20), ("college", "D101", 12)])
def test_every_department_is_one_account_and_there_is_one_supervisor(name, first, many):
    domain = load_domain(name, ROOT)
    assert set(domain.officers) == {*domain.departments, "SUPERVISOR"} and len(domain.departments) == many
    dep, me = domain.departments[first], domain.officers[first]
    assert (me.officer_id, me.name, me.department_id, me.level) == (first, dep.department_name, first, 1)
    assert me.jurisdiction_talukas == dep.jurisdiction_talukas and me.head_of_talukas == ()
    boss = domain.officers["SUPERVISOR"]
    assert boss.level == 2 and set(boss.head_of_talukas) == {t for d in domain.departments.values() for t in d.jurisdiction_talukas}


def test_departments_of_a_policy_update_get_an_account_without_a_roster():
    base = load_domain("district", ROOT)
    v2 = apply_to(base, read(files("V2")), 2)
    assert {f"D0{n}" for n in range(21, 29)} <= set(v2.officers) and "SUPERVISOR" in v2.officers
    assert v2.officers["D021"].name == v2.departments["D021"].department_name


@pytest.fixture
def c():
    app = create_app(Settings(database_url="sqlite://", hmac_secret="t"))
    with TestClient(app) as client:
        with Session(app.state.engine) as s:
            for who in ("D004", "SUPERVISOR"):
                set_password(s, "district", who, "a-long-password")
            s.commit()
        yield client


def test_the_login_page_lists_departments_and_the_supervisor_only(c):
    found = c.get("/api/accounts").json()
    assert found[0] == {"account_id": "SUPERVISOR", "login_id": "D001", "name": "Supervisor", "supervisor": True} and len(found) == 21
    assert {"account_id": "D004", "login_id": "D005", "name": "Public Health Department", "supervisor": False} in found


def test_the_supervisor_has_the_first_login_number_and_no_two_accounts_share_one(c):
    found = c.get("/api/accounts").json()
    assert [(a["login_id"], a["account_id"]) for a in found[:3]] == [("D001", "SUPERVISOR"), ("D002", "D001"), ("D003", "D002")]
    assert len({a["login_id"] for a in found}) == len(found)


def test_the_login_numbers_are_a_setting_and_a_department_added_later_does_not_move_the_others():
    first, own = AccountsConfig(), AccountsConfig(login_ids="department")
    assert first.login_id("D021", ["D001", "D021"]) == "D022" and first.login_id("D001", ["D001"]) == first.login_id("D001", ["D001", "D021"]) == "D002"
    assert first.login_id("SUPERVISOR", ["D101", "D102"]) == "D101" and first.login_id("D109", ["D101"]) == "D110"
    assert own.login_id("D001", ["D001"]) == "D001" and own.login_id("SUPERVISOR", ["D001"]) == "SUPERVISOR"


def test_a_department_logs_in_with_its_id_and_an_old_officer_no_longer(c):
    r = c.post("/api/auth/login", json={"officer_id": "d004", "password": "a-long-password"})
    assert r.status_code == 200 and r.json()["name"] == "Public Health Department" and r.json()["level"] == 1
    assert c.post("/api/auth/login", json={"officer_id": "SUPERVISOR", "password": "a-long-password"}).json()["level"] == 2
    assert c.post("/api/auth/login", json={"officer_id": "D004-O1", "password": "a-long-password"}).status_code == 401
    assert c.get("/api/grievances", headers=auth("D004-O1")).status_code == 401  # a token from before the change
