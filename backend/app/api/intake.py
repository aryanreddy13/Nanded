import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from app.agents.i18n import t
from app.agents.nodes.intake import DraftOut, build_draft
from app.api.deps import get_domain, get_llm, get_session
from app.db.models import Draft
from app.domain.models import DomainConfig

router = APIRouter(prefix="/api/intake", tags=["intake"])
MAX_DRAFT_CHARS = 2000  # whole draft, across all chat turns


class DraftIn(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1, max_length=MAX_DRAFT_CHARS)
    language: Literal["mr", "hi", "en"] | None = None
    draft_id: str | None = None


@router.post("/draft", response_model=DraftOut, response_model_exclude={"raw_text"})
def draft(body: DraftIn, session: Session = Depends(get_session), domain: DomainConfig = Depends(get_domain),
          llm=Depends(get_llm)) -> DraftOut:
    prev = None
    if body.draft_id:
        row = session.get(Draft, body.draft_id)
        if row is None or row.session_id != body.session_id:
            raise HTTPException(404, "draft not found")
        if row.confirmed:
            raise HTTPException(409, "draft already submitted")
        prev = json.loads(row.payload_json)
        if len(prev.get("raw_text", "")) + 1 + len(body.text.strip()) > MAX_DRAFT_CHARS:
            lang = body.language or prev.get("language") or "en"
            raise HTTPException(422, {"code": "draft_too_long", "max_chars": MAX_DRAFT_CHARS,
                                      "message": t("draft_too_long", lang, max=MAX_DRAFT_CHARS)})
    out = build_draft(body.text, body.language, domain, llm, session_draft=prev)
    row = session.get(Draft, out.draft_id) or Draft(id=out.draft_id, session_id=body.session_id)
    row.language = out.language
    row.payload_json = out.model_dump_json()
    session.add(row)
    session.commit()
    return out
