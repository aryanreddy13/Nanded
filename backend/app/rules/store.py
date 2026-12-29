"""Which policy is in force. The database is asked every time; the parsed version itself is kept in memory, then in Redis,
then in the database, and a copy counts only if its digest is the one the database names."""
import json
import logging
import threading

from sqlalchemy import Engine
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.db.models import ActivePolicy, PolicyVersion
from app.domain.models import DomainConfig
from app.rules.bundle import DEPARTMENTS, MASTER, apply_to, digest, read
from app.rules.cache import NoCache

log = logging.getLogger("nyaya.policy")


class StalePolicy(RuntimeError):
    """The version in force cannot be loaded. Refusing is better than following old rules."""


def shipped_files(base: DomainConfig) -> dict[str, str]:
    """V1 as it is in data/: it has no local rules and no extra questions."""
    out = {}
    import yaml

    cfg = yaml.safe_load((base.root / "config" / base.name / "domain.yaml").read_text(encoding="utf-8"))["files"]
    for name, key in ((MASTER, "categories"), (DEPARTMENTS, "departments")):
        out[name] = (base.root / cfg[key]).read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    return out


def shipped_digest(files: dict[str, str]) -> str:
    return digest({MASTER: files[MASTER], DEPARTMENTS: files[DEPARTMENTS], "local_rules.csv": "", "fields.csv": ""})


class RuleStore:
    def __init__(self, state, engine: Engine, cache: NoCache):
        self.state, self.engine, self.cache = state, engine, cache  # state.domain: the version in use here
        self._lock = threading.Lock()
        self.base: DomainConfig = state.domain
        self.reloads = 0

    def start(self) -> None:
        """At startup, and after a switch to another domain: record V1 once, then use the version in force."""
        try:
            self._record_v1()
        except IntegrityError:  # another server started at the same moment and has just recorded it
            self._record_v1()
        self.current()

    def _record_v1(self) -> None:
        base = self.state.domain
        files = shipped_files(base)
        self.base = base.model_copy(update={"policy_version": 1, "policy_digest": shipped_digest(files)})
        with Session(self.engine) as s:
            active, first = s.get(ActivePolicy, base.name), s.get(PolicyVersion, (base.name, 1))
            if first is None:
                s.add(PolicyVersion(domain=base.name, version=1, digest=self.base.policy_digest, files_json=json.dumps(files), applied_by="shipped files"))
            elif first.digest != self.base.policy_digest and (active is None or active.version == 1):
                # The evaluation swaps in other CSV files. Nothing was applied on top yet, so they are the new V1.
                log.warning("the shipped CSV files of %s changed; V1 now follows them", base.name)
                first.digest, first.files_json = self.base.policy_digest, json.dumps(files)
                s.add(first)
                if active:
                    active.digest = self.base.policy_digest
                    s.add(active)
            if active is None:
                s.add(ActivePolicy(domain=base.name, version=1, digest=self.base.policy_digest))
            s.commit()
        self.state.domain = self.base

    def current(self) -> DomainConfig:
        """The rules in force now. Costs one small read by key; a new version is loaded before anybody gets an answer."""
        name = self.state.domain.name
        with Session(self.engine) as s:
            now = s.get(ActivePolicy, name)
        here: DomainConfig = self.state.domain
        if now is None or (here.name == name and here.policy_version == now.version and here.policy_digest == now.digest):
            return here
        with self._lock:
            with Session(self.engine) as s:  # again: while this one waited, another may have loaded a newer version
                now = s.get(ActivePolicy, name)
            here = self.state.domain
            if here.name != name or (here.policy_version, here.policy_digest) != (now.version, now.digest):
                self.state.domain = self.load(now.version, now.digest)
                self.reloads += 1
                log.info("policy V%s of %s is in use", now.version, name)
            return self.state.domain

    def load(self, version: int, wanted: str | None = None) -> DomainConfig:
        if version == 1:
            return self.base
        kept = self.cache.get(self.base.name, version)
        if kept and wanted and kept[0] == wanted and digest(kept[1]) == wanted:
            return apply_to(self.base, read(kept[1]), version)
        with Session(self.engine) as s:
            row = s.get(PolicyVersion, (self.base.name, version))
        if row is None or (wanted and row.digest != wanted):
            raise StalePolicy(f"policy V{version} is in force but its contents are not in the database")
        files = json.loads(row.files_json)
        self.cache.put(self.base.name, version, row.digest, files)
        return apply_to(self.base, read(files), version)

    def on_change(self, domain: str, version: int) -> None:
        """Another process applied a version: load it now instead of at the next request."""
        if domain == self.state.domain.name and version != self.state.domain.policy_version:
            try:
                self.current()
            except Exception:  # the next request tries again, and says so if it cannot
                log.exception("policy V%s could not be loaded after its announcement", version)

    def versions(self) -> list[PolicyVersion]:
        with Session(self.engine) as s:
            return list(s.exec(select(PolicyVersion).where(PolicyVersion.domain == self.state.domain.name).order_by(PolicyVersion.version)))
