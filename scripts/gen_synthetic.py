"""Generate synthetic support data for a domain: officer roster, locality coordinates, and the
multilingual test set. Deterministic (seeded). Everything produced here is marked synthetic.

Usage: python scripts/gen_synthetic.py --domain district
"""
from __future__ import annotations

import argparse
import csv
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.domain.loader import load_domain, read_csv  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
from testset_items import (  # noqa: E402
    EN_GROUP, EN_SINGLE, EXTRA_DUP_GROUPS, EXTRA_SENSITIVE, RELATED, WRONG_ROUTE,
)

# Approximate taluka centroids for the Nanded district sample (synthetic, for demo maps only).
TALUKA_CENTROIDS = {
    "Nanded": (19.15, 77.31), "Ardhapur": (19.28, 77.38), "Mudkhed": (19.17, 77.50),
    "Bhokar": (19.21, 77.67), "Biloli": (18.77, 77.73), "Degloor": (18.55, 77.58),
    "Kandhar": (18.88, 77.20), "Loha": (18.96, 77.13), "Naigaon": (19.05, 77.43),
    "Hadgaon": (19.50, 77.65), "Kinwat": (19.62, 78.20), "Mahur": (19.83, 77.92),
    "Dharmabad": (18.90, 77.85), "Umri": (19.03, 77.65), "Himayatnagar": (19.43, 77.87),
    "Mukhed": (18.70, 77.37),
}

FIRST = ["Anil", "Sunita", "Prakash", "Meena", "Rahul", "Kavita", "Sanjay", "Pooja", "Vijay", "Asha",
         "Ganesh", "Rekha", "Mahesh", "Lata", "Nitin", "Shobha", "Ajay", "Vandana", "Sachin", "Jyoti"]
LAST = ["Patil", "Jadhav", "Deshmukh", "Kulkarni", "Shinde", "Pawar", "More", "Gaikwad", "Kale", "Bhosale"]


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")


def history_localities(history_path: Path) -> dict[str, set[str]]:
    out: dict[str, set[str]] = defaultdict(set)
    for _, row in read_csv(history_path):
        out[row["broad_location_taluka"].strip()].add(row["broad_location_locality"].strip())
    return out


def gen_localities(domain, rng: random.Random) -> list[dict]:
    rows = []
    for taluka, locs in sorted(history_localities(domain.history_path).items()):
        base = TALUKA_CENTROIDS.get(taluka)
        if base is None:  # unseen taluka: place it near the district centre, flagged synthetic
            base = (19.15 + rng.uniform(-0.5, 0.5), 77.5 + rng.uniform(-0.5, 0.5))
        for loc in sorted(locs):
            jitter = (0.0, 0.0) if loc.endswith("Town") else (rng.uniform(-0.03, 0.03), rng.uniform(-0.03, 0.03))
            rows.append({"taluka": taluka, "locality": loc, "lat": round(base[0] + jitter[0], 5),
                         "lon": round(base[1] + jitter[1], 5), "synthetic": True})
    return rows


def gen_roster(domain, rng: random.Random) -> list[dict]:
    quals: dict[str, list[str]] = defaultdict(list)
    for c in domain.categories.values():
        quals[c.responsible_department_id].append(slug(c.subcategory or c.category))
    rows, used = [], set()

    def name() -> str:
        while True:
            n = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
            if n not in used:
                used.add(n)
                return n

    for dep in sorted(domain.departments.values(), key=lambda d: d.department_id):
        talukas = dep.jurisdiction_talukas or sorted(history_localities(domain.history_path))
        n_level1 = rng.randint(2, 4)  # + 1 supervisor = 3..5 officers
        sup_id = f"{dep.department_id}-O1"
        q = quals.get(dep.department_id) or ["general"]
        rows.append({"officer_id": sup_id, "name": f"{name()} (Demo)", "department_id": dep.department_id,
                     "jurisdiction_talukas": "; ".join(talukas), "qualifications": "; ".join(q),
                     "max_load": rng.randint(8, 15), "level": 2, "supervisor_id": "", "synthetic": True})
        chunks = [talukas[i::n_level1] for i in range(n_level1)]
        for i, chunk in enumerate(chunks, start=2):
            rows.append({"officer_id": f"{dep.department_id}-O{i}", "name": f"{name()} (Demo)",
                         "department_id": dep.department_id, "jurisdiction_talukas": "; ".join(chunk),
                         "qualifications": "; ".join(q), "max_load": rng.randint(8, 15), "level": 1,
                         "supervisor_id": sup_id, "synthetic": True})
    return rows


def gen_seniors(supervisors: list[dict], rng: random.Random) -> list[dict]:
    """One head of department above every supervisor of the rosters; a file of its own, so that the rosters stay as they are."""
    names = [f"{a} {b}" for a in FIRST for b in LAST]
    rng.shuffle(names)
    taken = {r["name"] for r in supervisors}
    free = (n for n in names if f"{n} (Demo)" not in taken)
    return [{**r, "officer_id": f"{r['department_id']}-S1", "name": f"{next(free)} (Demo)", "max_load": 20, "level": 3, "supervisor_id": "",
             "synthetic": True} for r in supervisors if int(r["level"]) == 2]


# Multilingual test set. Each duplicate group describes one real-world issue in several languages
# with paraphrasing. Phone/Aadhaar-like numbers are fake and exist to exercise redaction.
DUP_GROUPS = [
    ("g01", "C001", "Loha", "Loha Town", {
        "en": "Big potholes on the main road near Loha bus stand, two bikes fell yesterday.",
        "hi": "लोहा बस स्टैंड के पास मुख्य सड़क पर बड़े गड्ढे हैं, कल दो बाइक गिर गईं।",
        "mr": "लोहा बस स्थानकाजवळ मुख्य रस्त्यावर मोठे खड्डे आहेत, काल दोन दुचाकी पडल्या.",
    }),
    ("g02", "C003", "Nanded", "CIDCO", {
        "en": "Water pipeline is leaking on CIDCO sector road for a week, water is being wasted.",
        "hi": "सिडको सेक्टर रोड पर एक हफ्ते से पानी की पाइपलाइन लीक हो रही है, पानी बर्बाद हो रहा है।",
        "mr": "सिडको सेक्टर रस्त्यावर आठवडाभरापासून पाण्याची पाइपलाइन गळत आहे, पाणी वाया जात आहे.",
    }),
    ("g03", "C009", "Mudkhed", "Mudkhed Town", {
        "en": "Streetlights near Mudkhed railway gate have not worked for ten days, it is dark at night.",
        "hi": "मुदखेड रेलवे फाटक के पास स्ट्रीट लाइट दस दिन से बंद है, रात को अंधेरा रहता है।",
        "mr": "मुदखेड रेल्वे फाटकाजवळचे पथदिवे दहा दिवसांपासून बंद आहेत, रात्री अंधार असतो.",
    }),
    ("g04", "C006", "Nanded", "Itwara", {
        "en": "Garbage has not been collected in Itwara market lane for four days.",
        "hi": "इतवारा बाजार गली में चार दिन से कचरा नहीं उठाया गया है।",
        "mr": "इतवारा बाजार गल्लीत चार दिवसांपासून कचरा उचलला गेला नाही.",
    }),
    ("g05", "C008", "Degloor", "Degloor Town", {
        "en": "Drain is blocked near Degloor school and dirty water is flowing on the road.",
        "hi": "देगलूर स्कूल के पास नाला जाम है और गंदा पानी सड़क पर बह रहा है।",
        "mr": "देगलूर शाळेजवळ गटार तुंबले आहे आणि घाण पाणी रस्त्यावर वाहत आहे.",
    }),
    ("g06", "C004", "Kinwat", "Islapur", {
        "en": "Islapur gets drinking water only once in eight days, tanker also not coming.",
        "hi": "इस्लापुर में आठ दिन में एक बार ही पीने का पानी आता है, टैंकर भी नहीं आ रहा।",
        "mr": "इस्लापूरमध्ये आठ दिवसांतून एकदाच पिण्याचे पाणी येते, टँकरही येत नाही.",
    }),
    ("g07", "C020", "Hadgaon", "Tamsa", {
        "en": "The roof of the zilla parishad school in Tamsa is leaking and a wall has cracked.",
        "hi": "तामसा के जिला परिषद स्कूल की छत टपक रही है और एक दीवार में दरार है।",
        "mr": "तामसा येथील जिल्हा परिषद शाळेचे छत गळत आहे आणि एका भिंतीला तडा गेला आहे.",
    }),
    ("g08", "C025", "Biloli", "Kuntur", {
        "en": "Ration shop in Kuntur is closed most days and gives less grain than entitled.",
        "hi": "कुंटूर की राशन दुकान ज्यादातर दिन बंद रहती है और हक से कम अनाज देती है।",
        "mr": "कुंटूर येथील रेशन दुकान बहुतेक दिवस बंद असते आणि हक्कापेक्षा कमी धान्य देते.",
    }),
    ("g09", "C011", "Mukhed", "Mukhed Town", {
        "en": "Primary health centre in Mukhed has no doctor in the evening and medicines are out of stock.",
        "hi": "मुखेड के प्राथमिक स्वास्थ्य केंद्र में शाम को डॉक्टर नहीं होते और दवाइयां खत्म हैं।",
        "mr": "मुखेड प्राथमिक आरोग्य केंद्रात संध्याकाळी डॉक्टर नसतात आणि औषधे संपली आहेत.",
    }),
    ("g10", "C021", "Bhokar", "Bhokar Town", {
        "en": "The bus shelter in Bhokar has a broken roof and no seating for passengers.",
        "hi": "भोकर के बस शेल्टर की छत टूटी है और यात्रियों के बैठने की जगह नहीं है।",
        "mr": "भोकर येथील बस थांब्याचे छत तुटले आहे आणि प्रवाशांना बसायला जागा नाही.",
    }),
    ("g11", "C023", "Umri", "Takli", {
        "en": "The irrigation canal near Takli is full of silt, water does not reach our fields.",
        "hi": "टाकली के पास सिंचाई नहर में गाद भर गई है, पानी खेतों तक नहीं पहुंचता।",
        "mr": "टाकळीजवळचा सिंचन कालवा गाळाने भरला आहे, पाणी शेतापर्यंत पोहोचत नाही.",
    }),
    ("g12", "C007", "Ardhapur", "Ardhapur Town", {
        "en": "People are dumping garbage on the open plot behind Ardhapur market, it smells badly.",
        "hi": "अर्धापुर बाजार के पीछे खुले प्लॉट पर लोग कचरा फेंक रहे हैं, बहुत बदबू आती है।",
        "mr": "अर्धापूर बाजारामागील मोकळ्या जागेत लोक कचरा टाकत आहेत, खूप दुर्गंधी येते.",
    }),
    ("g13", "C019", "Naigaon", "Narsi", {
        "en": "My old age pension application in Narsi is pending for six months, call me on 9876543210.",
        "hi": "नरसी में मेरी वृद्धावस्था पेंशन की अर्जी छह महीने से लंबित है, मुझे 9876543210 पर फोन करें।",
        "mr": "नरसी येथील माझा वृद्धापकाळ पेन्शन अर्ज सहा महिन्यांपासून प्रलंबित आहे, मला ९८७६५४३२१० वर फोन करा.",
    }),
    ("g14", "C027", "Mahur", "Wai", {
        "en": "Last night's storm flooded houses in Wai and the approach road is washed away.",
        "hi": "कल रात के तूफान से वाई में घरों में पानी भर गया और पहुंच मार्ग बह गया।",
        "mr": "काल रात्रीच्या वादळाने वाई येथील घरांमध्ये पाणी शिरले आणि जोड रस्ता वाहून गेला.",
    }),
    ("g15", "C010", "Kandhar", "Kandhar Town", {
        "en": "An electric wire is hanging low and sparking near Kandhar fort road, children play there.",
        "hi": "कंधार किला रोड के पास बिजली का तार नीचे लटक रहा है और चिंगारी निकल रही है, बच्चे वहां खेलते हैं।",
        "mr": "कंधार किल्ला रस्त्याजवळ विजेची तार खाली लोंबकळत आहे आणि ठिणग्या पडत आहेत, तिथे मुले खेळतात.",
    }),
]

SINGLES = [
    ("C017", "Nanded", "Vazirabad", "en", "My name is Ravi Patil. A man follows my daughter from the bus stop every evening and passes comments."),
    ("C017", "Hadgaon", "Hadgaon Town", "mr", "माझे नाव सुनील जाधव आहे. कॉलेजजवळ काही मुले रोज मुलींना त्रास देतात आणि छेड काढतात."),
    ("C018", "Kinwat", "Dhanora", "hi", "धनोरा में एक बच्चे को ढाबे पर काम करवाया जा रहा है और उसे मारा जाता है।"),
    ("C018", "Biloli", "Gunj", "en", "A child in Gunj is kept out of school and made to work, neighbours say he is beaten."),
    ("C026", "Nanded", "Taroda", "hi", "मेरा नाम रमेश कुमार है, तरोडा में कुछ लोग हथियार लेकर धमकी दे रहे हैं, तुरंत मदद चाहिए।"),
    ("C030", "Loha", "Sonkhed", "mr", "सोनखेड आरोग्य केंद्रात माझ्या उपचाराची माहिती गोपनीय ठेवली जात नाही, मला उपचार नाकारले गेले."),
    ("C013", "Degloor", "Shirur", "en", "My caste certificate application at Degloor tehsil is delayed for two months. Aadhaar 2345 6789 0124."),
    ("C014", "Umri", "Sindhi", "mr", "सिंधी येथील माझ्या जमिनीच्या सातबारा उताऱ्यावर नाव चुकीचे आहे, दुरुस्ती करावी."),
    ("C022", "Himayatnagar", "Pota", "hi", "पोटा गांव में कृषि सहायक महीनों से नहीं आए, सोयाबीन पर कीड़ा लगा है।"),
    ("C024", "Dharmabad", "Karkheli", "en", "The veterinary dispensary in Karkheli has been locked for weeks, our cattle are sick."),
    ("C016", "Nanded", "Shivaji Nagar", "mr", "शिवाजी नगर उद्यानातील खेळणी तुटली आहेत आणि दिवे बंद आहेत."),
    ("C015", "Mudkhed", "Barad", "hi", "बारड ग्राम पंचायत में जन्म प्रमाणपत्र के लिए बार बार चक्कर लगाने पड़ रहे हैं।"),
    ("C002", "Nanded", "Itwara", "en", "Footpath tiles are broken near Itwara chowk, elderly people trip daily. Email me at test.user@example.com"),
    ("C012", "Mukhed", "Jamb", "mr", "जांब येथील सार्वजनिक शौचालय अत्यंत घाण आहे, पाणी नाही."),
    ("C029", "Kandhar", "Pangri", "hi", "पांगरी में यही नाली की शिकायत तीसरी बार कर रहे हैं, हर बार बिना काम के बंद कर दी जाती है।"),
]


def gen_test_set(domain) -> list[dict]:
    """IDs T001-T060 are the Phase 0 items (stable); T061+ are the Phase 2 additions."""
    items: list[dict] = []

    def add(lang, text, english, cat, taluka, loc, *, dup_group=None, day_offset=0, relation=None, wrong_route=None):
        items.append({"id": f"T{len(items) + 1:03d}", "lang": lang, "text": text, "english_text": english,
                      "category_id": cat, "taluka": taluka, "locality": loc, "dup_group": dup_group,
                      "sensitive_expected": domain.categories[cat].sensitive, "day_offset": day_offset,
                      "relation": relation, "wrong_route": wrong_route})

    for gid, cat, taluka, loc, texts in DUP_GROUPS:
        for lang, text in texts.items():
            add(lang, text, text if lang == "en" else EN_GROUP[(gid, lang)], cat, taluka, loc, dup_group=gid)
    for idx, (cat, taluka, loc, lang, text) in enumerate(SINGLES):
        add(lang, text, text if lang == "en" else EN_SINGLE[idx], cat, taluka, loc)
    for gid, cat, taluka, loc, texts in EXTRA_DUP_GROUPS:
        for lang, (text, english, offset) in texts.items():
            add(lang, text, english, cat, taluka, loc, dup_group=gid, day_offset=offset)
    for cat, taluka, loc, lang, text, english, kind, of, offset in RELATED:
        add(lang, text, english, cat, taluka, loc, day_offset=offset, relation={"kind": kind, "of": of})
    for cat, taluka, loc, lang, text, english, dept, reason in WRONG_ROUTE:
        add(lang, text, english, cat, taluka, loc, wrong_route={"department_id": dept, "reason": reason})
    for cat, taluka, loc, lang, text, english in EXTRA_SENSITIVE:
        add(lang, text, english, cat, taluka, loc)
    return items


def write_csv(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", default="district")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    domain = load_domain(args.domain, ROOT)
    rng = random.Random(args.seed)
    data = ROOT / "data" / args.domain
    write_csv(data / "locality_coords.csv", gen_localities(domain, rng))
    roster = gen_roster(domain, rng)
    write_csv(data / "officer_roster.csv", roster)
    reserve = data / "officer_roster_reserve.csv"
    if reserve.exists():
        with reserve.open(encoding="utf-8-sig", newline="") as f:
            roster = [*roster, *csv.DictReader(f)]
    write_csv(data / "officer_roster_senior.csv", gen_seniors(roster, random.Random(args.seed)))
    if args.domain == "district":
        out = ROOT / "data" / "test" / "multilingual_complaints.json"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(gen_test_set(domain), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"generated synthetic data for {args.domain}")


if __name__ == "__main__":
    main()
