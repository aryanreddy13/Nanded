from typing import TypedDict


class GrievanceState(TypedDict, total=False):
    grievance_id: str
    stop: bool  # set by policy_guard when the case leaves the AI path
    shielded: bool
    precedents: list[dict]
    route: dict
    audit: dict
    duplicates: list[dict]
    decision: str
    notifications: dict
