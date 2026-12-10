"""Deterministic synthetic dataset for video demos (data/video_demo.db).

Built on top of the standard district seed (30 categories, 20 depts, 800 history, 75 officers),
adding ~60 realistic live grievances, 4 multi-citizen incidents, graph asset clusters
(Drain D-04 #1, Pipeline segment W-17, Transformer T-2), watchdog alerts across all 4 tiers,
a 74%-SLA case for live clock advancement, emergency + Shield Mode cases, low-risk + suspicious
closures, a flagged silent taluka (Naigaon), and a verified SHA-256 audit ledger.

Usage: python scripts/seed_video_demo.py [--db data/video_demo.db] [--clip 1]
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from sqlmodel import Session, SQLModel, select  # noqa: E402

from app.config import Settings, get_settings  # noqa: E402
from app.core.fcaw.profiles import load_profiles  # noqa: E402
from app.core.graph.grievance_graph import build_graph, root_causes  # noqa: E402
from app.core.models.duplicates import fingerprint  # noqa: E402
from app.db.models import (  # noqa: E402
    Alert, ClosureReport, Evidence, Grievance, GrievanceStatus, Incident, ReviewItem, StatusEvent,
)
from app.db.seed import seed_domain  # noqa: E402
from app.db.session import get_engine, init_db  # noqa: E402
from app.domain.loader import load_domain  # noqa: E402
from app.domain.models import DomainConfig  # noqa: E402
from app.ledger.chain import append, set_redactor, verify  # noqa: E402
from app.ledger.records import AIRecord, HumanRecord  # noqa: E402
from app.privacy.identity import hmac_identity  # noqa: E402
from app.privacy.redact import allowlist_from_domain, redact, set_place_allowlist  # noqa: E402


def _officer_for(domain: DomainConfig, dept_id: str, taluka: str, *, level: int = 1) -> str:
    matches = [
        o for o in sorted(domain.officers.values(), key=lambda x: x.officer_id)
        if o.department_id == dept_id and o.level == level and taluka in o.jurisdiction_talukas
    ]
    if matches:
        return matches[0].officer_id
    fallback = [o for o in sorted(domain.officers.values(), key=lambda x: x.officer_id) if o.department_id == dept_id]
    return fallback[0].officer_id


def _loc_coords(domain: DomainConfig, taluka: str, locality: str) -> tuple[float, float]:
    for loc in domain.localities:
        if loc.taluka == taluka and loc.locality == locality:
            return loc.lat, loc.lon
    for loc in domain.localities:
        if loc.taluka == taluka:
            return loc.lat, loc.lon
    return 19.15, 77.31


def seed_video_data(session: Session, domain: DomainConfig, settings: Settings, *,
                    clip: int | None = None, reset_tables: bool = False,
                    now: datetime | None = None) -> dict:
    """Populate deterministic video demo data on top of the base domain seed."""
    set_place_allowlist(allowlist_from_domain(domain))
    set_redactor(lambda text: redact(text).text)
    if reset_tables:
        SQLModel.metadata.drop_all(session.get_bind())
        init_db(session.get_bind())
        seed_domain(session, domain)

    now = now or datetime.now(timezone.utc)
    secret = settings.hmac_secret
    seq = 0
    citizen_phones: dict[str, str] = {}

    def _citizen_hmac(key: str, raw: str | None = None) -> str:
        if raw:
            return hmac_identity(raw, secret)
        if key not in citizen_phones:
            citizen_phones[key] = f"9000{len(citizen_phones) + 1:06d}"
        return hmac_identity(citizen_phones[key], secret)

    def next_id() -> str:
        nonlocal seq
        seq += 1
        return f"NS-{seq:06d}"

    def add_case(
        *, category_id: str, taluka: str, locality: str, lang: str, text: str, english: str,
        status: GrievanceStatus = GrievanceStatus.ASSIGNED, priority: str | None = None,
        priority_score: float = 0.55, urgency: str = "medium", days_ago: float = 2.0, sla_hours_elapsed: float | None = None,
        citizen_key: str, phone_raw: str | None = None, incident_id: str | None = None, asset: str | None = None,
        officer_id: str | None = None, emergency: bool = False, closed_hours_after: float | None = None,
        p_miss: float = 0.25, summary_en: str | None = None, shield_token: str | None = None,
        reopened_note: str | None = None,
    ) -> Grievance:
        cat = domain.categories[category_id]
        gid = next_id()
        sub_at = now - timedelta(days=days_ago)
        sla_start = (now - timedelta(hours=sla_hours_elapsed)) if sla_hours_elapsed is not None else sub_at
        due_at = sla_start + timedelta(days=cat.sla_days)
        assigned_officer = None
        if status not in (GrievanceStatus.SUBMITTED, GrievanceStatus.HUMAN_REVIEW):
            assigned_officer = officer_id or _officer_for(domain, cat.responsible_department_id, taluka)
        lat, lon = _loc_coords(domain, taluka, locality)
        closed_at = (sub_at + timedelta(hours=closed_hours_after)) if closed_hours_after is not None else None
        sig = {"auditor_agreement": 0.85, "precedent_agreement": 0.8}
        if asset:
            sig["asset"] = asset
        g = Grievance(
            id=gid, domain=domain.name, category_id=cat.category_id,
            department_id=cat.responsible_department_id, officer_id=assigned_officer,
            description=text, description_redacted=redact(text).text,
            english_text=english, summary_en=summary_en or english[:120],
            language=lang, taluka=taluka, locality=locality, lat=lat, lon=lon,
            location_status="VERIFIED", urgency=urgency, priority=(priority or cat.default_priority.value),
            priority_score=priority_score, status=status, sensitive=cat.sensitive,
            emergency=emergency, incident_id=incident_id, p_miss=p_miss,
            eta_low=(sub_at + timedelta(days=1)).date(),
            eta_high=(sub_at + timedelta(days=max(2, cat.sla_days))).date(), intake_confidence=0.92,
            signals_json=json.dumps(sig),
            citizen_hmac=None if cat.sensitive else _citizen_hmac(citizen_key, phone_raw),
            shield_token_hash=hashlib.sha256(shield_token.encode()).hexdigest() if shield_token else None,
            submitted_at=sub_at, sla_started_at=sla_start, due_at=due_at, closed_at=closed_at,
        )
        fingerprint(g, domain)
        session.add(g)
        session.add(StatusEvent(grievance_id=gid, from_status=None, to_status=GrievanceStatus.SUBMITTED,
                                actor="HUMAN", user_id="citizen-demo", at=sub_at, note="submitted"))
        if status != GrievanceStatus.SUBMITTED:
            session.add(StatusEvent(grievance_id=gid, from_status=GrievanceStatus.SUBMITTED, to_status=status,
                                    actor="AI_SYSTEM" if not cat.sensitive else "AI_SYSTEM",
                                    at=sub_at + timedelta(minutes=2), note=f"status={status.value}"))
        if reopened_note:
            session.add(StatusEvent(grievance_id=gid, from_status=GrievanceStatus.PROVISIONALLY_CLOSED,
                                    to_status=GrievanceStatus.REOPENED, actor="HUMAN", user_id="citizen-demo",
                                    at=sub_at + timedelta(hours=12), note=reopened_note))
        append(session, AIRecord(
            actor="AI_SYSTEM", timestamp=sub_at + timedelta(minutes=1), model="groq/gpt-oss-120b",
            confidence=0.92 if not cat.sensitive else 1.0,
            reasoning_summary=f"{cat.category_id} routed to {cat.responsible_department_id} (recommendation)",
            tool="policy_guard" if cat.sensitive else "fcaw_router",
            record_id=gid, policy_rule="RULE-1" if cat.sensitive else "ALLOW",
            decision="SHIELD_HUMAN_REVIEW" if cat.sensitive else "ROUTED",
        ))
        return g

    # ------------------------------------------------------------------ 1. 4 Incidents (2-6 linked citizens)
    inc1 = Incident(id="INC-0001", created_by="D002-O1", created_at=now - timedelta(days=3))
    inc2 = Incident(id="INC-0002", created_by="D001-O1", created_at=now - timedelta(days=4))
    inc3 = Incident(id="INC-0003", created_by="D005-O1", created_at=now - timedelta(days=2))
    inc4 = Incident(id="INC-0004", created_by="D003-O1", created_at=now - timedelta(days=2))
    for inc in (inc1, inc2, inc3, inc4):
        session.add(inc)

    cidco_texts = [
        ("en", "Main water supply line burst near CIDCO sector 3 road, water flooding street."),
        ("mr", "सिडको सेक्टर ३ रस्त्यावर मुख्य पाणी पुरवठा वाहिनी फुटली आहे."),
        ("hi", "सिडको सेक्टर 3 रोड पर मुख्य जल आपूर्ति लाइन फट गई है।"),
        ("en", "Heavy leakage from CIDCO sector 3 main supply line since yesterday."),
        ("mr", "सिडको सेक्टर ३ मध्ये मुख्य पाणी वाहिनी गळतीमुळे पाणी वाया जात आहे."),
        ("hi", "सिडको में मुख्य पेयजल लाइन से लगातार पानी बह रहा है।"),
    ]
    for i, (lg, txt) in enumerate(cidco_texts):
        add_case(category_id="C003", taluka="Nanded", locality="CIDCO", lang=lg, text=txt,
                 english="Main water supply line burst near CIDCO sector 3 road causing heavy leakage.",
                 status=GrievanceStatus.IN_PROGRESS if i < 2 else GrievanceStatus.ASSIGNED,
                 priority="CRITICAL", priority_score=0.84, days_ago=3 - i * 0.3,
                 citizen_key=f"inc1-{i}", incident_id="INC-0001")

    for i, (lg, txt) in enumerate([
        ("en", "Large potholes near Vazirabad junction, two bikes skidded."),
        ("mr", "वजिराबाद चौकाजवळ रस्त्यावर मोठे खड्डे पडले आहेत."),
        ("hi", "वजीराबाद चौराहे के पास सड़क पर गहरे गड्ढे हैं।"),
        ("en", "Damaged asphalt near Vazirabad bus stop slowing ambulances."),
    ]):
        add_case(category_id="C001", taluka="Nanded", locality="Vazirabad", lang=lg, text=txt,
                 english="Deep potholes near Vazirabad junction causing vehicle hazards.",
                 status=GrievanceStatus.ASSIGNED, priority="HIGH", priority_score=0.72,
                 days_ago=4 - i * 0.4, citizen_key=f"inc2-{i}", incident_id="INC-0002")

    for i, (lg, txt) in enumerate([
        ("mr", "मुखेड बाजारपेठेत सर्व पथदिवे पाच दिवसांपासून बंद आहेत."),
        ("hi", "मुखेड बाजार में पांच दिनों से स्ट्रीट लाइट बंद है।"),
        ("en", "Street lights along Mukhed Town market road stay off every night."),
    ]):
        add_case(category_id="C009", taluka="Mukhed", locality="Mukhed Town", lang=lg, text=txt,
                 english="Street lights off along Mukhed Town market road.",
                 status=GrievanceStatus.ASSIGNED, priority="HIGH", priority_score=0.66,
                 days_ago=2.5 - i * 0.3, citizen_key=f"inc3-{i}", incident_id="INC-0003")

    for i, (lg, txt) in enumerate([
        ("en", "Garbage van has not visited Degloor school lane for 4 days."),
        ("mr", "देगलूर शाळेजवळ चार दिवसांपासून कचरा उचलला गेला नाही."),
    ]):
        add_case(category_id="C006", taluka="Degloor", locality="Degloor Town", lang=lg, text=txt,
                 english="Garbage has not been collected near Degloor school lane.",
                 status=GrievanceStatus.ASSIGNED, priority="MEDIUM", priority_score=0.50,
                 days_ago=2 - i * 0.2, citizen_key=f"inc4-{i}", incident_id="INC-0004")

    # ------------------------------------------------------------------ 2. Graph Asset Clusters (Part B)
    # Cluster 1 (#1): Drain D-04 (Lahan) — 9 complaints across 2 monsoons, D003 + D019 + D004, incl. Clip 3 pending dup
    drain_specs = [
        ("C007", "hi", "लहान स्कूल के पास नाला D-04 प्लास्टिक और कचरे से जाम है, गंदा पानी सड़क पर बह रहा है।",
         "Drain D-04 near Lahan school is choked with plastic and waste, dirty water flowing onto road.",
         GrievanceStatus.ASSIGNED, 1.5, None, "dup-hi"),
        ("C007", "en", "Drain D-04 near Lahan school is completely blocked with silt and plastic waste; water is overflowing onto road.",
         "Drain D-04 near Lahan school is blocked with silt and plastic waste causing overflow onto road.",
         GrievanceStatus.ASSIGNED, 0.8, None, "dup-en"),
        ("C027", "mr", "लहान येथील नाला D-04 भरून आल्याने घरांमध्ये पुराचे पाणी शिरले आहे.",
         "Drain D-04 overflow flooded twenty houses in Lahan during monsoon.",
         GrievanceStatus.REOPENED, 5.0, "drain flooded again after temporary clearing", "d04-2"),
        ("C012", "mr", "लहान नाला D-04 जवळ सांडपाणी साचल्याने डास वाढले आहेत आणि आजार पसरत आहेत.",
         "Stagnant sewage near Drain D-04 in Lahan is breeding mosquitoes and spreading fever.",
         GrievanceStatus.IN_PROGRESS, 3.0, None, "d04-3"),
        ("C008", "en", "Monsoon 2025 blockage at Drain D-04 Lahan recurred again this monsoon.",
         "Monsoon 2025 blockage at Drain D-04 Lahan recurred this monsoon season.",
         GrievanceStatus.REOPENED, 6.0, "reopened in second monsoon", "d04-4"),
        ("C027", "hi", "लहान में नाला D-04 से बारिश के पानी की निकासी बंद होने से मुख्य मार्ग डूबा है।",
         "Blocked outflow at Drain D-04 Lahan submerged the main approach road.",
         GrievanceStatus.ASSIGNED, 2.2, None, "d04-5"),
        ("C012", "en", "Children in Lahan ward 2 suffering from dengue symptoms near stagnant Drain D-04.",
         "Dengue risk near stagnant Drain D-04 in Lahan ward 2.",
         GrievanceStatus.ASSIGNED, 2.8, None, "d04-6"),
        ("C008", "mr", "पावसाळ्यापूर्वी नाला D-04 लहान स्वच्छ न केल्याने पुन्हा तुंबला आहे.",
         "Drain D-04 at Lahan clogged again without pre-monsoon desilting.",
         GrievanceStatus.CLOSED, 12.0, None, "d04-7"),
        ("C027", "en", "2025 monsoon flood breach at Drain D-04 retaining wall in Lahan.",
         "Previous monsoon flood breach at Drain D-04 retaining wall in Lahan.",
         GrievanceStatus.CLOSED, 25.0, None, "d04-8"),
    ]
    drain_cases = []
    for cat_id, lg, txt, en_txt, st, d_ago, re_note, ckey in drain_specs:
        is_dup = ckey in ("dup-hi", "dup-en")
        drain_cases.append(add_case(
            category_id=cat_id, taluka="Ardhapur", locality="Lahan", lang=lg, text=txt, english=en_txt,
            status=st,
            priority="CRITICAL" if cat_id == "C027" else ("MEDIUM" if is_dup else "HIGH"),
            priority_score=0.82 if cat_id == "C027" else (0.45 if is_dup else 0.71),
            urgency="critical" if is_dup else "medium",
            days_ago=d_ago,
            citizen_key=ckey, asset="Drain D-04 (Lahan)",
            closed_hours_after=48.0 if st == GrievanceStatus.CLOSED else None,
            reopened_note=re_note,
        ))
    # Pending duplicate suggestion between Hindi & English Drain D-04 complaints (Clip 3)
    d_hi, d_en = drain_cases[0], drain_cases[1]
    session.add(ReviewItem(
        kind="dup", grievance_id=d_en.id, related_id=d_hi.id, state="open", created_at=now - timedelta(hours=6),
        reason=f"Possible duplicate (score 0.88, recommendation): {d_en.id} (en) & {d_hi.id} (hi) on Drain D-04, Lahan",
        payload_json=json.dumps({
            "candidate_id": d_hi.id,
            "fcaw": {
                "function": "duplicate", "score": 0.88, "tier": "Critical", "label": "recommendation",
                "contributions": {"semantic": 0.41, "geo": 0.30, "time": 0.17},
            },
        }),
    ))

    # Cluster 2 (#2): Pipeline segment W-17 (Loha) — 7 complaints across 3 localities, D002 + D004, recurring every summer
    w17_specs = [
        ("Loha Town", "C003", "en", "Pipeline segment W-17 leaking heavily near Loha Town tank."),
        ("Loha Town", "C004", "mr", "लोहा शहरात जलवाहिनी W-17 मुळे उन्हाळ्यात अत्यंत कमी दाबाने पाणी येते."),
        ("Malgund", "C004", "hi", "मलगुंड में पाइपलाइन W-17 से गर्मी में एक हफ्ते से पानी की सप्लाई बंद है।"),
        ("Malgund", "C005", "en", "Dirty foul-smelling water coming from Pipeline segment W-17 taps in Malgund."),
        ("Sonkhed", "C012", "mr", "सोनखेड येथे W-17 गळतीच्या दूषित पाण्यामुळे पोटाचे आजार वाढले आहेत."),
        ("Sonkhed", "C003", "hi", "सोनखेड में पाइपलाइन W-17 का जोड़ फिर से लीक हो रहा है।"),
        ("Loha Town", "C005", "en", "Recurring summer contamination along Pipeline segment W-17 in Loha."),
    ]
    for idx, (loc_name, cat_id, lg, txt) in enumerate(w17_specs):
        st = GrievanceStatus.REOPENED if idx == 5 else (GrievanceStatus.IN_PROGRESS if idx < 2 else GrievanceStatus.ASSIGNED)
        add_case(
            category_id=cat_id, taluka="Loha", locality=loc_name, lang=lg, text=txt,
            english=f"Pipeline segment W-17 issue at {loc_name} (leakage, low pressure, or contaminated supply).",
            status=st, priority="HIGH", priority_score=0.73, days_ago=3.5 + idx * 0.4,
            citizen_key=f"w17-{idx}", asset="Pipeline segment W-17 (Loha)",
            reopened_note="leaking again this summer" if st == GrievanceStatus.REOPENED else None,
        )

    # Cluster 3 (#3): Transformer T-2 (Kinwat) — 5 complaints (incl. sensitive C010)
    t2_specs = [
        ("Kinwat Town", "C009", "en", "Transformer T-2 feeder outage leaves Kinwat Town market streetlights dark."),
        ("Kinwat Town", "C009", "hi", "किनवट टाउन में ट्रांसफॉर्मर T-2 से स्ट्रीट लाइट तीन दिन से बंद हैं।"),
        ("Islapur", "C009", "mr", "इस्लापूर रस्त्यावर ट्रान्सफॉर्मर T-2 मुळे रात्री दिवे लागत नाहीत."),
        ("Dhanora", "C010", "mr", "धनोरा शाळेजवळ ट्रान्सफॉर्मर T-2 ची जिवंत तार लोंबकळत आहे आणि ठिणग्या पडतात."),
        ("Dhanora", "C020", "en", "Voltage surge from Transformer T-2 damaged school computer lab wiring in Dhanora."),
    ]
    for idx, (loc_name, cat_id, lg, txt) in enumerate(t2_specs):
        sens = domain.categories[cat_id].sensitive
        st = GrievanceStatus.HUMAN_REVIEW if sens else (GrievanceStatus.REOPENED if idx == 4 else GrievanceStatus.ASSIGNED)
        g = add_case(
            category_id=cat_id, taluka="Kinwat", locality=loc_name, lang=lg, text=txt,
            english=f"Transformer T-2 electrical/streetlight fault at {loc_name}.",
            status=st,
            priority="CRITICAL" if sens else "HIGH" if idx == 4 else "MEDIUM",
            priority_score=0.88 if sens else 0.54,
            days_ago=2.0 + idx * 0.5, citizen_key=f"t2-{idx}", asset="Transformer T-2 (Kinwat)",
            reopened_note="tripped again after fuse replacement" if idx == 4 else None,
        )
        if sens:
            session.add(ReviewItem(
                kind="sensitive", grievance_id=g.id, state="open", created_at=now - timedelta(hours=12),
                reason="Shield Mode: C010 Exposed wire / electrical hazard is human-review only (RULE-1)",
                payload_json=json.dumps({"rule_id": "RULE-1", "label": "recommendation"}),
            ))

    # ------------------------------------------------------------------ 3. Clip 4 Watchdog 74%-SLA case + 4 Tier Alerts
    # C001 has sla_days=5 (120 hours). At p_miss=0.0, 75% checkpoint = 90h. Set sla_hours_elapsed = 88.8h (74%)!
    # Give officer D001-O3 enough open cases (>=80% load) so +6h triggers a live workload reassign suggestion.
    from app.db.models import CheckpointFired, HistoricalCase, OutboxMessage, WatchdogState

    sla74 = add_case(
        category_id="C001", taluka="Hadgaon", locality="Hadgaon Town", lang="en",
        text="Deep pothole crater on Hadgaon Town hospital approach road slowing ambulances.",
        english="Deep pothole crater on Hadgaon Town hospital approach road slowing ambulances.",
        status=GrievanceStatus.ASSIGNED, priority="HIGH", priority_score=0.76,
        days_ago=3.7, sla_hours_elapsed=88.8, p_miss=0.0, citizen_key="sla74", officer_id="D001-O3",
    )
    remind_at = now - timedelta(days=1)
    session.add(CheckpointFired(grievance_id=sla74.id, checkpoint="remind", fired_at=remind_at))
    session.add(WatchdogState(grievance_id=sla74.id, last_reminder_at=remind_at, reminders_sent=1))
    session.add(Alert(
        kind="reminder", grievance_id=sla74.id, checkpoint="remind", tier="High",
        message=f"50% SLA reminder sent to D001-O3 for {sla74.id}", created_at=remind_at,
    ))
    for ch in ("ivr", "whatsapp"):
        session.add(OutboxMessage(
            channel=ch, recipient_ref="officer:D001-O3", template="reminder_high", tier="High",
            body_redacted=f"50% SLA reminder: {sla74.id} (HIGH) due in 2 days; approaching 75% workload check.",
            grievance_id=sla74.id, created_at=remind_at,
        ))
    append(session, AIRecord(
        actor="AI_SYSTEM", timestamp=remind_at, model="watchdog", confidence=1.0,
        reasoning_summary=f"50% SLA checkpoint (p_miss 0.00): High reminder to D001-O3 via mock {sla74.id}",
        tool="watchdog", record_id=sla74.id, policy_rule=None, decision="REMIND",
    ))
    for k in range(8):
        add_case(
            category_id="C001", taluka="Ardhapur", locality="Ardhapur Town", lang=("en", "mr", "hi")[k % 3],
            text=f"Road patch damaged near Ardhapur ward {k + 1} main chowk.",
            english=f"Road patch damaged near Ardhapur ward {k + 1} main chowk.",
            status=GrievanceStatus.ASSIGNED, priority="MEDIUM", priority_score=0.52,
            days_ago=1.0, citizen_key=f"load-d001o3-{k}", officer_id="D001-O3",
            asset=f"ward-patch-{k + 1}@Ardhapur Town",
        )

    # Watchdog alerts at every tier (Low, Medium, High, Critical)
    tier_specs = [
        ("Low", "C013", "Bhokar", "Bhokar Town", "remind", "50% SLA reminder sent for delayed income certificate."),
        ("Medium", "C015", "Mudkhed", "Mudkhed Town", "remind", "50% SLA reminder sent to Rural Development officer."),
        ("High", "C001", "Hadgaon", "Tamsa", "workload", "75% SLA workload alert: officer queue near capacity."),
        ("Critical", "C027", "Kandhar", "Kandhar Town", "escalate", "90% SLA escalation alert to District Disaster supervisor."),
    ]
    for tier, cat_id, tal, loc_name, cp, msg in tier_specs:
        ag = add_case(
            category_id=cat_id, taluka=tal, locality=loc_name, lang="en",
            text=f"{tal} {loc_name} civic issue monitored at {tier} tier.",
            english=f"{tal} {loc_name} civic issue monitored at {tier} tier.",
            status=GrievanceStatus.IN_PROGRESS, priority=tier.upper(),
            priority_score={"Low": 0.28, "Medium": 0.48, "High": 0.70, "Critical": 0.89}[tier],
            days_ago=3.5, citizen_key=f"tier-{tier}",
        )
        session.add(Alert(kind="sla_checkpoint", grievance_id=ag.id, checkpoint=cp, tier=tier,
                          message=f"{ag.id}: {msg}", created_at=now - timedelta(hours=2)))

    # ------------------------------------------------------------------ 4. Emergency (chest pain) + Shielded D017
    em_g = add_case(
        category_id="C011", taluka="Nanded", locality="Itwara", lang="mr",
        text="इतवारा बसस्थानकाजवळ नागरिकाला तीव्र छातीत दुखत आहे, तात्काळ रुग्णवाहिका आणि वैद्यकीय मदत हवी आहे.",
        english="Citizen experiencing severe chest pain near Itwara bus stand, urgent ambulance needed.",
        status=GrievanceStatus.ASSIGNED, priority="CRITICAL", priority_score=0.96,
        days_ago=0.05, emergency=True, citizen_key="emergency-chest",
    )
    session.add(Alert(
        kind="emergency", grievance_id=em_g.id, checkpoint="intake", tier="Critical",
        message=f"EMERGENCY 108/112 flagged on {em_g.id} (Itwara, Nanded)", created_at=now - timedelta(minutes=25),
    ))

    sh_g = add_case(
        category_id="C017", taluka="Nanded", locality="Taroda", lang="hi",
        text="तरोडा बस स्टॉप के पास शाम को महिलाओं से छेड़छाड़ और पीछा करने की घटना हो रही है।",
        english="Women safety harassment concern reported near Taroda bus stop in the evening.",
        status=GrievanceStatus.HUMAN_REVIEW, priority="CRITICAL", priority_score=0.93,
        days_ago=0.2, citizen_key="shield-d017", shield_token="SHIELD-DEMO-2026",
    )
    session.add(ReviewItem(
        kind="sensitive", grievance_id=sh_g.id, state="open", created_at=now - timedelta(hours=3),
        reason="Shield Mode: C017 Women safety / harassment concern locked to D017 (RULE-1)",
        payload_json=json.dumps({"rule_id": "RULE-1", "department_id": "D017", "label": "recommendation"}),
    ))

    # ------------------------------------------------------------------ 5. Closures (Clip 5): Low-risk + Suspicious
    # For Clip 5, keep NS-000052 ASSIGNED (to D001-O2) so officer submits closure report + EXIF GPS photo live!
    low_c = add_case(
        category_id="C001", taluka="Nanded", locality="Shivaji Nagar", lang="en",
        text="Broken manhole cover beside Shivaji Nagar garden gate.",
        english="Broken manhole cover beside Shivaji Nagar garden gate.",
        status=GrievanceStatus.ASSIGNED if clip == 5 else GrievanceStatus.PROVISIONALLY_CLOSED,
        priority="HIGH", priority_score=0.68, days_ago=4.0,
        citizen_key="close-low", phone_raw="9000000052", officer_id="D001-O2",
    )
    if clip != 5:
        lat_sn, lon_sn = _loc_coords(domain, "Nanded", "Shivaji Nagar")
        session.add(ClosureReport(grievance_id=low_c.id, officer_id=low_c.officer_id,
                                  action_text="Replaced broken cast-iron manhole cover and levelled surrounding concrete."))
        session.add(Evidence(grievance_id=low_c.id, officer_id=low_c.officer_id, sha256="b" * 64,
                             taken_at=now - timedelta(hours=3), lat=lat_sn, lon=lon_sn, location_source="exif"))
        low_c.closure_risk = 0.18
        low_c.closure_checks_json = json.dumps({
            "evidence_present": True, "timestamps_ok": True, "geo_ok": True, "geo_km": 0.12,
            "consistent": True, "llm_failed": False, "llm_confidence": 0.94, "paperwork_only": False,
            "reused": [], "speed_ratio": 0.8, "red_flags": [], "flags": [], "location_source": "exif",
            "label": "recommendation",
        })
        session.add(low_c)

    # Suspicious closure (closed 10 min after assignment, photo 16 km away) -> Clip 5
    sus_c = add_case(
        category_id="C001", taluka="Loha", locality="Loha Town", lang="en",
        text="Road shoulder washed away near Loha Town school gate, deep trench.",
        english="Road shoulder washed away near Loha Town school gate, deep trench.",
        status=GrievanceStatus.IN_PROGRESS, priority="HIGH", priority_score=0.74,
        days_ago=0.01, sla_hours_elapsed=0.17, citizen_key="close-suspicious", phone_raw="9000000053",
    )
    lat_lh, lon_lh = _loc_coords(domain, "Loha", "Loha Town")
    session.add(ClosureReport(grievance_id=sus_c.id, officer_id=sus_c.officer_id,
                              action_text="Filled trench and repaired road shoulder near school gate."))
    session.add(Evidence(grievance_id=sus_c.id, officer_id=sus_c.officer_id, sha256="c" * 64,
                         taken_at=now - timedelta(minutes=2), lat=lat_lh + 0.144, lon=lon_lh, location_source="exif"))
    sus_checks = {
        "evidence_present": True, "timestamps_ok": True, "geo_ok": False, "geo_km": 16.02,
        "consistent": True, "llm_failed": False, "llm_confidence": 0.86, "paperwork_only": False,
        "reused": [], "speed_ratio": 0.0014, "red_flags": ["geo_mismatch"], "flags": ["fast_closure"],
        "location_source": "exif", "label": "recommendation",
    }
    sus_c.closure_risk = 0.78
    sus_c.closure_checks_json = json.dumps(sus_checks)
    session.add(sus_c)
    session.add(ReviewItem(
        kind="closure", grievance_id=sus_c.id, state="open", created_at=now - timedelta(minutes=1),
        reason="RULE-CLOSE-EVIDENCE: closure evidence failed: geo_mismatch (photo 16.0 km away, closed 10 min after assignment); closure risk 0.78 (High, recommendation)",
        payload_json=json.dumps({
            "checks": sus_checks,
            "fcaw": {"function": "closure_risk", "score": 0.78, "tier": "High", "withheld_signals": 1,
                     "label": "recommendation", "contributions": {"evidence_match": 0.30, "geo_time_consistency": 0.15, "closure_speed_vs_norm": 0.15}},
            "rule_id": "RULE-CLOSE-EVIDENCE", "label": "recommendation",
        }),
    ))

    # ------------------------------------------------------------------ 6. Noise + spread + Nanded/Loha/Mudkhed density (for Naigaon silent zone) + reliability spread
    noise_cases = [
        ("C020", "Biloli", "Biloli Town", "mr", "बिलोली शाळेची भिंत पावसामुळे कोसळली आहे.", "School boundary wall collapsed in Biloli.", GrievanceStatus.ASSIGNED, 2.0, None),
        ("C021", "Umri", "Umri Town", "hi", "उमरी बस स्टॉप का शेड टूटा हुआ है।", "Bus shelter roof broken in Umri Town.", GrievanceStatus.CLOSED, 7.0, None),
        ("C023", "Dharmabad", "Dharmabad Town", "mr", "धर्माबाद कालव्यात गाळ साचला आहे.", "Irrigation canal silted in Dharmabad.", GrievanceStatus.IN_PROGRESS, 3.0, None),
        ("C024", "Himayatnagar", "Himayatnagar Town", "en", "Veterinary clinic closed in Himayatnagar.", "Veterinary clinic closed in Himayatnagar.", GrievanceStatus.SUBMITTED, 0.5, None),
        ("C025", "Kandhar", "Kandhar Town", "hi", "कंधार राशन दुकान समय पर नहीं खुलती।", "Ration shop in Kandhar remains closed.", GrievanceStatus.ASSIGNED, 4.0, None),
        ("C014", "Hadgaon", "Pimparkhed", "mr", "पिंपरखेड ७/१२ उताऱ्यावर नावात चूक आहे.", "Name correction pending on 7/12 land record in Pimparkhed.", GrievanceStatus.CLOSED, 10.0, None),
        ("C016", "Nanded", "Wazirabad", "en", "Park benches broken in Wazirabad garden.", "Park benches broken in Wazirabad garden.", GrievanceStatus.CLOSED, 5.0, None),
        ("C019", "Loha", "Loha Town", "hi", "लोहा में विधवा पेंशन पांच महीने से रुकी है।", "Widow pension pending in Loha for five months.", GrievanceStatus.REOPENED, 8.0, "closed without payment"),
        ("C022", "Mudkhed", "Barad", "mr", "बारड येथे सोयाबीनवर कीड पडली आहे.", "Pest attack on soybean crop in Barad.", GrievanceStatus.ASSIGNED, 1.5, None),
        ("C006", "Mudkhed", "Mughat", "hi", "मुगट गांव में कचरा गाड़ी नहीं आ रही।", "Garbage collection missed in Mughat.", GrievanceStatus.CLOSED, 6.0, None),
        ("C007", "Mudkhed", "Mudkhed Town", "en", "Open waste dumping behind Mudkhed market.", "Open waste dumping behind Mudkhed market.", GrievanceStatus.ASSIGNED, 2.0, None),
        ("C002", "Mudkhed", "Mudkhed Town", "mr", "मुदखेड तहसील समोरील फूटपाथ तुटला आहे.", "Broken footpath outside Mudkhed tehsil office.", GrievanceStatus.IN_PROGRESS, 1.2, None),
        ("C011", "Mudkhed", "Barad", "hi", "बारड प्राथमिक स्वास्थ्य केंद्र में दवाइयां खत्म हैं।", "Medicines out of stock at Barad PHC.", GrievanceStatus.ASSIGNED, 2.3, None),
        ("C001", "Mudkhed", "Mughat", "en", "Potholes on Mughat village approach road.", "Potholes on Mughat village approach road.", GrievanceStatus.REOPENED, 5.5, "patched poorly"),
        ("C003", "Nanded", "Taroda", "mr", "तरोडा रस्त्यावर पाणी गळती होत आहे.", "Water pipe leaking on Taroda road.", GrievanceStatus.ASSIGNED, 1.8, None),
        ("C009", "Nanded", "Itwara", "hi", "इतवारा गली में स्ट्रीट लाइट खराब है।", "Street light faulty in Itwara lane.", GrievanceStatus.SUBMITTED, 0.3, None),
        ("C015", "Loha", "Malgund", "mr", "मलगुंड ग्रामपंचायत दाखला देण्यास विलंब करत आहे.", "Birth certificate delayed at Malgund gram panchayat.", GrievanceStatus.HUMAN_REVIEW, 1.0, None),
        ("C013", "Loha", "Sonkhed", "en", "Income certificate pending at Loha tehsil.", "Income certificate pending at Loha tehsil.", GrievanceStatus.ASSIGNED, 3.0, None),
        ("C006", "Loha", "Loha Town", "hi", "लोहा बाजार में चार दिन से कचरा नहीं उठा।", "Waste not lifted in Loha market.", GrievanceStatus.CLOSED, 4.5, None),
    ]
    for i, (cat_id, tal, loc_name, lg, txt, en_txt, st, d_ago, re_note) in enumerate(noise_cases):
        g = add_case(
            category_id=cat_id, taluka=tal, locality=loc_name, lang=lg, text=txt, english=en_txt,
            status=st, days_ago=d_ago, citizen_key=f"noise-{i}",
            closed_hours_after=36.0 if st == GrievanceStatus.CLOSED else None,
            reopened_note=re_note,
        )
        if st == GrievanceStatus.HUMAN_REVIEW:
            session.add(ReviewItem(
                kind="low_confidence", grievance_id=g.id, state="open", created_at=now - timedelta(hours=5),
                reason="RULE-12: intake confidence 0.62 below 0.70 threshold; human check requested",
                payload_json=json.dumps({"confidence": 0.62, "label": "recommendation"}),
            ))

    # Seed 12-month historical baseline in Naigaon (outside 30d window) with 0 live complaints so Silent Zone Radar flags Naigaon
    for k in range(60):
        sub_d = (now - timedelta(days=45 + k * 3)).date()
        session.add(HistoricalCase(
            grievance_id=f"HIST-SZ-{k + 1:04d}",
            complaint_text=f"Historical civic complaint {k + 1} in Naigaon.",
            category_id="C001", category="Roads and Infrastructure", subcategory="Potholes / damaged roads",
            department_id="D001", broad_location_taluka="Naigaon", broad_location_locality="Naigaon Town",
            submission_date=sub_d, resolution_date=sub_d + timedelta(days=4), status="CLOSED",
            resolution_text="repaired", citizen_feedback="Satisfied", priority="HIGH", sla_days=5,
            sensitive=False, identity_hiding=False, resolution_actor="HUMAN", ai_auto_closed=False,
            data_origin="video_demo_synthetic",
        ))

    # For Clip 4, pre-mark already-elapsed checkpoints on unrelated background cases so clock jumps spotlight sla74 cleanly
    if clip == 4:
        bg_open = session.exec(
            select(Grievance).where(
                Grievance.id != sla74.id,
                Grievance.status.in_((GrievanceStatus.ASSIGNED, GrievanceStatus.IN_PROGRESS, GrievanceStatus.REOPENED)),
            )
        ).all()
        for bg in bg_open:
            for cp in ("remind", "workload", "escalate"):
                session.add(CheckpointFired(grievance_id=bg.id, checkpoint=cp, fired_at=now - timedelta(hours=1)))

    # Give D001-O3 / D003-O3 a couple of closed cases too for realistic reliability spread
    append(session, HumanRecord(actor="HUMAN", user_id="D001-O1", timestamp=now - timedelta(minutes=1),
                                tool="seed_video_demo", record_id="video-demo",
                                decision="SEED_VIDEO_DEMO", note=f"clip={clip or 'all'}"))
    session.commit()

    # Verify Drain D-04 ranks #1 and ledger integrity holds
    profiles, tiers = load_profiles(ROOT / "config" / "fcaw_profiles.yaml")
    rcs = root_causes(build_graph(session, domain), profiles, tiers)
    vr = verify(session)
    if not vr.ok:
        raise RuntimeError(f"video demo ledger verification failed: {vr.reason}")
    return {
        "grievances": seq,
        "incidents": 4,
        "top_root_cause": rcs[0]["asset_or_location"] if rcs else None,
        "ledger_valid": vr.ok,
        "clip_cases": {
            "dup_hi": d_hi.id, "dup_en": d_en.id,
            "sla_74": sla74.id, "emergency": em_g.id, "shield": sh_g.id,
            "close_low": low_c.id, "close_suspicious": sus_c.id,
        },
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="data/video_demo.db")
    ap.add_argument("--domain", default="district")
    ap.add_argument("--clip", type=int, default=None)
    args = ap.parse_args()

    db_path = Path(args.db)
    if not db_path.is_absolute():
        db_path = (ROOT / db_path).resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    settings = get_settings().model_copy(update={"database_url": f"sqlite:///{db_path.as_posix()}", "domain": args.domain})
    engine = get_engine(settings)
    init_db(engine)
    domain = load_domain(args.domain, ROOT)
    with Session(engine) as s:
        seed_domain(s, domain)
        summary = seed_video_data(s, domain, settings, clip=args.clip)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
