"""The final report as a letter somebody likes to read: the outcome first, then the facts, what was said and done, the
photos and the way of the case. The complete record travels beside it as a file (case_report.build)."""
import html
from datetime import timedelta

from sqlmodel import Session, select

from app.core import rework
from app.core.dates import aware, ist
from app.core.own_work import ACK
from app.db.models import CitizenAnswer, ClosureReport, Grievance, GrievanceStatus as S, StatusEvent, WorkOrder
from app.domain.models import DomainConfig

INK, SOFT, LINE, GREEN, DEEP, GOLD, TINT = "#10231c", "#5a6b63", "#dfe6e2", "#0a5c43", "#063b2c", "#ffc526", "#eef5f1"
FONT = "font-family:'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


def _when(t) -> str:
    d = ist(t)
    return f"{d.day} {d:%b %Y}, {d.hour % 12 or 12}:{d:%M} {'am' if d.hour < 12 else 'pm'}"


def _span(d: timedelta) -> str:
    minutes = max(1, round(abs(d).total_seconds() / 60))
    days, hours, rest = minutes // 1440, minutes % 1440 // 60, minutes % 60
    parts = [(days, "day"), (hours, "hour")] if days else [(hours, "hour"), (rest, "minute")]
    return " ".join(f"{n} {w}{'' if n == 1 else 's'}" for n, w in parts if n) or "1 minute"


def _officer(domain: DomainConfig, officer_id: str | None) -> str:
    o = domain.officers.get(officer_id or "")
    return f"{o.name} ({officer_id})" if o else officer_id or "Nobody"


def _steps(domain: DomainConfig, events: list[StatusEvent], orders: list[WorkOrder]) -> list[tuple[str, str]]:
    """The way of the case in plain words, without the entries that only matter to the program."""
    out = []
    for e in events:
        who, changed = _officer(domain, e.user_id), e.from_status != e.to_status
        say = None
        if not changed:
            say = f"{who} acknowledged the case" if e.note == ACK else None
        elif e.from_status is None:
            say = "The citizen registered the complaint"
        elif e.to_status == S.ASSIGNED:
            to = next((o for o in domain.officers if e.note and o in e.note), None)
            say = f"Sent to {_officer(domain, to)}" + (f" by {who}" if e.actor == "HUMAN" and e.user_id in domain.officers else "") if to else "Sent to the department"
        elif e.to_status == S.IN_PROGRESS:
            say = "Work started" if e.from_status != S.PROVISIONALLY_CLOSED else "A supervisor asked for more evidence"
        elif e.to_status == S.PROVISIONALLY_CLOSED:
            say = "The final report was sent to the citizen"
        elif e.to_status == S.REOPENED:
            say = "The citizen refused the work, the case was reopened" if e.actor == "CITIZEN" else "A supervisor reopened the case"
        elif e.to_status == S.CLOSED:
            say = "The citizen approved the work, the case was closed" if e.actor == "CITIZEN" else "A supervisor accepted the work, the case was closed"
        if say:
            out.append((e.at, say))
    out += [(w.created_at, f"{_officer(domain, w.created_by)} gave the work to {_officer(domain, w.officer_id)}") for w in orders
            if w.created_by in domain.officers and w.created_by != w.officer_id]
    return [(_when(at), say) for at, say in sorted(out, key=lambda x: aware(x[0]))]


def page(session: Session, domain: DomainConfig, g: Grievance, photos: list[dict[str, str]]) -> tuple[str, str]:
    """(plain text, HTML). `photos`: the attachments that have a `content_id`, shown where they belong."""
    def rows(model):
        return list(session.exec(select(model).where(model.grievance_id == g.id).order_by(model.id)))

    hidden = g.sensitive or g.identity_hiding or g.category_id is None
    cat, dep = domain.categories.get(g.category_id or ""), domain.departments.get(g.department_id or "")
    events, reports = rows(StatusEvent), rows(ClosureReport)
    closed, due = aware(g.closed_at), aware(g.due_at)
    answers = session.exec(select(CitizenAnswer).where(CitizenAnswer.grievance_id == g.id).order_by(CitizenAnswer.at)).all()
    last = next((e for e in reversed(events) if e.to_status == S.CLOSED), None)
    by_citizen = last is not None and last.actor == "CITIZEN"
    outcome = "Approved by the citizen" if by_citizen else "Accepted by a supervisor"
    refused = [a for a in answers if a.answer != "ACCEPTED"]
    rounds = rework.view(g, rework.rounds(session, g.id), events, closed)["rework"]
    facts = [
        ("Category", f"{cat.category}: {cat.subcategory}" if cat else "Not set"),
        ("Department", dep.department_name if dep else "Not set"),
        ("Department", _officer(domain, g.officer_id)),
        ("Place", ", ".join(x for x in (g.locality, g.taluka) if x) or "Not given"),
        ("Registered", _when(g.submitted_at)), ("Closed", _when(g.closed_at)), ("Time taken", _span(closed - aware(g.submitted_at))),
        ("Deadline", f"Met, {_span(due - closed)} early" if closed <= due else f"Missed by {_span(closed - due)}"),
        ("Priority", (g.priority or "Not set").capitalize()),
        *([("Reopened", f"{len(rounds)} time{'' if len(rounds) == 1 else 's'}")] if rounds else []),
        *([("Citizen", "Anonymous. The details are only in the console, on request.")] if g.anonymous else []),
        *([("Confidential", "Yes. Photos and exact places are only in the console.")] if hidden else []),
    ]
    said, done = (g.description_redacted if hidden or g.anonymous else g.description) or "", reports[-1].action_text if reports else "No report was filed."
    steps = _steps(domain, events, rows(WorkOrder))
    no = [f"{_when(a.at)}: {'refused' if hidden or not a.reason else a.reason}" for a in refused]

    text = "\n".join([f"FINAL REPORT, CASE {g.id}", outcome, "", *(f"{k}: {v}" for k, v in facts), "", "WHAT THE CITIZEN REPORTED", said,
                      *([f"In short: {g.summary_en}"] if g.summary_en else []), "", "WHAT WAS DONE", done, *(["", "REFUSED BEFORE THAT", *no] if no else []),
                      "", "HOW THE CASE WENT", *(f"{at}: {say}" for at, say in steps), "", "The complete record is attached."])

    esc = lambda s: html.escape(str(s)).replace("\n", "<br>")  # noqa: E731
    head = lambda s: f"<h2 style='margin:30px 0 10px;font-size:17px;line-height:1.3;color:{INK}'>{esc(s)}</h2>"  # noqa: E731
    box = lambda s: f"<div style='background:{TINT};border-radius:10px;padding:14px 16px;font-size:16px;line-height:1.5'>{s}</div>"  # noqa: E731
    table = "".join(f"<tr><td style='padding:9px 16px 9px 0;border-bottom:1px solid {LINE};color:{SOFT};font-size:14px;width:120px;vertical-align:top'>{esc(k)}</td>"
                    f"<td style='padding:9px 0;border-bottom:1px solid {LINE};font-size:15px;font-weight:600;vertical-align:top'>{esc(v)}</td></tr>" for k, v in facts)

    def shown(kind: str, title: str) -> str:
        found = [p for p in photos if p.get("content_id", "").startswith(kind)]
        return "" if not found else f"<p style='margin:14px 0 6px;font-size:14px;color:{SOFT}'>{title}</p>" + "".join(
            f"<img src='cid:{p['content_id']}' alt='{title}' width='268' style='width:268px;max-width:100%;height:auto;border-radius:10px;margin:0 8px 8px 0;vertical-align:top'>" for p in found)
    way = "".join(f"<tr><td style='padding:7px 16px 7px 0;color:{SOFT};font-size:14px;white-space:nowrap;vertical-align:top'>{esc(at)}</td>"
                  f"<td style='padding:7px 0;font-size:15px;vertical-align:top'>{esc(say)}</td></tr>" for at, say in steps)
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"></head>
<body style="margin:0;padding:0;background:#f1f5f2">
<div style="display:none;max-height:0;overflow:hidden">{esc(outcome)}. {esc(done)[:120]}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f1f5f2"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:640px;background:#ffffff;border-radius:16px;overflow:hidden;{FONT};color:{INK};text-align:left">
<tr><td style="background:{DEEP};padding:24px 32px">
<p style="margin:0;color:{GOLD};font-size:18px;font-weight:700">Nyaya Setu</p>
<h1 style="margin:14px 0 0;color:#ffffff;font-size:26px;line-height:1.25">Final report, case {esc(g.id)}</h1>
<p style="margin:14px 0 0"><span style="display:inline-block;background:{GOLD};color:{INK};font-size:15px;font-weight:700;border-radius:999px;padding:6px 14px">{esc(outcome)}</span></p>
</td></tr>
<tr><td style="padding:20px 32px 34px">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{table}</table>
{head("What the citizen reported")}{box(esc(said) + (f"<p style='margin:10px 0 0;font-size:14px;color:{SOFT}'>In short: {esc(g.summary_en)}</p>" if g.summary_en else ""))}{shown("before", "Photos from the citizen")}
{head("What was done")}{box(esc(done))}{shown("after", "Photos from the department")}
{head("Refused before that") + box("<br>".join(esc(x) for x in no)) if no else ""}
{head("How the case went")}<table role="presentation" cellpadding="0" cellspacing="0">{way}</table>
<p style="margin:30px 0 0;padding-top:16px;border-top:1px solid {LINE};font-size:13px;line-height:1.5;color:{SOFT}">The complete record of the case, with scores, messages and the audit trail, is attached as a text file. This mail was sent automatically when the case was closed.</p>
</td></tr></table></td></tr></table></body></html>"""
    return text, body
