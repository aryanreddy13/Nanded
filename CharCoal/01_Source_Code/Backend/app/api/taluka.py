"""The Taluka Head's map of departments. Reads only, and only for the officers named in the configuration."""
import time

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlmodel import Session, func, select

from app.api.deps import get_domain, get_session, require_taluka_head
from app.api.grievances import _now
from app.core import taluka_map as tm
from app.db.models import Grievance, LedgerEntry
from app.domain.models import DomainConfig, Officer

router = APIRouter(prefix="/api/taluka", tags=["taluka"])


class Chosen:
    """The part of the map a request asks for: the officer's own talukas or one of them, over one of the configured windows."""

    def __init__(self, request: Request, taluka: str | None = Query(default=None), days: int | None = Query(default=None), me: Officer = Depends(require_taluka_head),
                 session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain)):
        cfg = domain.taluka_map
        if taluka is not None and taluka not in me.head_of_talukas:
            raise HTTPException(403, "you are not the head of this taluka")
        self.days = cfg.window_days if days is None else days
        if self.days not in cfg.windows:
            raise HTTPException(422, f"days must be one of {list(cfg.windows)}")
        self.taluka, self.talukas, self.domain = taluka, me.head_of_talukas, domain
        self.data = self._data(request, session)

    def _data(self, request: Request, session: Session) -> tm.Data:
        """Worked out again when anything was recorded since (every action is in the ledger), else kept for a short time.
        Kept in this process only; the database stays the source."""
        st, scope = request.app.state, (self.taluka,) if self.taluka else tuple(self.talukas)
        stamp = (session.exec(select(func.max(LedgerEntry.seq))).one(), session.exec(select(func.count()).select_from(Grievance)).one())
        key, at = (self.domain.policy_version, scope, self.days), time.monotonic()
        kept = st.taluka_maps.get(key)
        if kept and kept[0] == stamp and at - kept[1] < self.domain.taluka_map.cache_seconds:
            return kept[2]
        data = tm.collect(session, self.domain, scope, self.days, _now(request))
        if len(st.taluka_maps) > 100:
            st.taluka_maps.clear()
        st.taluka_maps[key] = (stamp, at, data)
        return data


@router.get("/map")
def taluka_map(it: Chosen = Depends()) -> dict:
    return {**tm.overview(it.data, it.domain), "taluka": it.taluka, "talukas": sorted(it.talukas), "days": it.days, "windows": it.domain.taluka_map.windows}


@router.get("/links/{link_id}")
def link(link_id: str, it: Chosen = Depends()) -> dict:
    found = tm.link_detail(it.data, it.domain, link_id)
    if found is None:
        raise HTTPException(404, "no such link in this period")
    return found


@router.get("/departments/{department_id}")
def department(department_id: str, it: Chosen = Depends()) -> dict:
    found = tm.department_detail(it.data, it.domain, department_id)
    if found is None:
        raise HTTPException(404, "no such department")
    return found
