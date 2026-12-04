"""Stage-1 (metadata only) relevance filter, topic suggestion and India-provenance evidence.

Suggestions are search-metadata guesses, never ground truth: material_tags stays null until a human sets it.
"""
from __future__ import annotations

import re
from typing import Any

MIMES = ("image/jpeg", "image/png", "image/webp")
MIN_SHORT_SIDE, MIN_PIXELS, MAX_PIXELS, MAX_BYTES = 480, 480_000, 80_000_000, 30_000_000

REJECT = re.compile(
    r"\b(maps?|diagram|infographic|chart|graph|plan of|floor plan|blueprint|drawing|sketch|render(ing)?|illustration|"
    r"painting|engraving|lithograph|etching|poster|logo|icon|screenshot|stamp|coin|banknote|postcard|cartoon|"
    r"book (cover|page)|title page|newspaper|advertisement|brochure|catalog(ue)?|scale model|miniature|lego|"
    r"video ?game|watermark(ed)?|coat of arms|signature|manuscript)\b", re.I)
OFF_TOPIC = re.compile(
    r"\b(portrait|wedding|concert|football|insect|species|flower|food|e-?waste fashion|space debris|marine debris|"
    r"orbital|asteroid|plane crash|aircraft|shipwreck|museum exhibit|sculpture|cemetery|gravestone|archaeolog\w+|"
    r"roman ruins|rubble masonry|rubble stone wall|dry stone)\b", re.I)

TOPICS: dict[str, str] = {   # topic -> keyword regex over title + description + categories
    "mixed_debris": r"\b(debris|rubble|demolition waste|construction waste|c&d|c ?and ?d waste|building waste|schutt|"
                    r"gravats|escombros|malba)\b",
    "incoming_loads": r"\b(skips?\b(?! to)|skip bin|dumpster|container of rubble|truck ?load|dump truck|tipper|roll-off)",
    "recycling_facility": r"\b(recycling (plant|facility|centre|center|yard)|sorting (plant|line|facility)|"
                          r"material recovery|crusher|crushing plant|scrap ?yard|landfill)\b",
    "concrete": r"\b(concrete|reinforced concrete|beton)\b",
    "brick_masonry": r"\b(bricks?|brickwork|masonry)\b",
    "aac_flyash_block": r"\b(aac|aerated (autoclaved )?concrete|autoclaved|fly ?ash|cellular concrete|ytong)\b",
    "tiles_ceramics": r"\b(tiles?|ceramics?|porcelain|vitrified|sanitary ?ware)\b",
    "timber": r"\b(timber|wood(en)?|lumber|planks?|pallets?)\b",
    "metal": r"\b(metal|steel|rebar|reinforcing bar|scrap|alumini?um|copper|iron)\b",
    "glass": r"\b(glass|glazing|window panes?)\b",
    "plastic": r"\b(plastics?|pvc|pipes?)\b",
    "soil_fines_plaster": r"\b(soil|sand|aggregate|gravel|plaster|mortar|gypsum|drywall)\b",
    "stone": r"\b(stone|granite|marble|kota|sandstone|limestone)\b",
    "reusable_component": r"\b(salvage[d]?|reclaimed|architectural salvage|reuse[d]?|second-?hand (doors?|windows?)|"
                          r"doors?|window frames?|radiators?|sinks?)\b",
}
SCENE = re.compile(r"\b(demoli\w+|debris|rubble|waste|scrap|recycl\w+|salvage\w*|skips?|dumpster|landfill|"
                   r"reclaim\w+|crush\w+)\b", re.I)
DISASTER = re.compile(r"\b(earthquake|war|bomb\w*|airstrike|missile|tsunami|flood|hurricane|tornado|explosion|"
                      r"fire damage|conflict)\b", re.I)
PEOPLE = re.compile(r"\b(workers?|people|man|men|woman|women|child(ren)?|crowd|portrait)\b", re.I)

INDIA_WORDS = re.compile(
    r"\b(india|delhi|new delhi|noida|gurgaon|gurugram|faridabad|ghaziabad|mumbai|bombay|pune|nagpur|bengaluru|bangalore|"
    r"chennai|madras|hyderabad|kolkata|calcutta|ahmedabad|surat|jaipur|jodhpur|kota|lucknow|kanpur|patna|bhopal|indore|"
    r"chandigarh|kochi|cochin|thiruvananthapuram|coimbatore|madurai|mysore|mysuru|mangalore|visakhapatnam|guwahati|"
    r"bhubaneswar|ranchi|raipur|dehradun|shimla|srinagar|amritsar|ludhiana|varanasi|agra|kerala|tamil nadu|karnataka|"
    r"maharashtra|gujarat|rajasthan|punjab, india|haryana|uttar pradesh|madhya pradesh|west bengal|odisha|assam|bihar|"
    r"telangana|andhra pradesh|goa|jharkhand|chhattisgarh|uttarakhand|himachal pradesh)\b", re.I)
NOT_INDIA = re.compile(r"\b(indiana\w*|indian (ocean|river|head|creek|springs|trail|point|harbou?r|wells)|west indian|"
                       r"american indian|east indies)\b", re.I)
# coarse outline of India (lon, lat). Approximate; used only as supporting evidence and reported separately.
INDIA_POLY = [(68.2, 23.7), (71.0, 24.4), (70.2, 27.7), (72.9, 29.0), (74.6, 31.1), (74.0, 34.7), (77.8, 35.5),
              (79.0, 32.9), (78.9, 31.3), (81.0, 30.2), (80.1, 28.8), (84.0, 27.4), (88.1, 26.4), (88.1, 27.9),
              (88.9, 27.3), (89.8, 26.7), (92.1, 26.9), (97.3, 28.2), (95.1, 26.6), (94.2, 23.9), (92.6, 22.0),
              (91.2, 23.0), (92.4, 25.0), (89.8, 25.3), (88.1, 24.5), (89.1, 21.7), (86.9, 20.7), (80.3, 15.7),
              (80.3, 13.0), (79.8, 10.3), (77.5, 8.0), (76.3, 9.5), (73.5, 16.0), (72.6, 21.0), (68.9, 22.3)]


def in_india_outline(lon: float, lat: float) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(INDIA_POLY, INDIA_POLY[1:] + INDIA_POLY[:1]):
        if (y1 > lat) != (y2 > lat) and lon < (x2 - x1) * (lat - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


# Found by spot-checking the first selection: art, collections, heritage objects, vehicles/rail transport, litter and
# architecture portraits that matched material words.
NOISE = re.compile(
    r"\b(sculptures?|artworks?|junk art|metal art|art installation|statues?|mosaics?|rock garden|museums?|v&a|temples?|"
    r"monaster\w+|monuments?|dpla|shipbreaking|ships?|boats?|trams?|trolleybus\w*|locomotives?|trains?|wagons?|railway|"
    r"winterdienst\w*|snow|aerogel|plastic bags?|litter\w*|rats?|pigeons?|scrap drives?|collection drive|"
    r"requisition\w*|skyscrapers?|petronas|fa(c|ç)ade|aircraft|airplanes?|military vehicle|tanks? scrap)\b", re.I)
NOISE_CATEGORY = re.compile(r"sculpture|\bart\b|drives|transport of|skip trucks|rock garden|museum|requisition|trams|"
                            r"scrapped (ships|vehicles)|skylines|towers in", re.I)


def india_evidence(title: str, description: str, categories: list[str], lat: float | None, lon: float | None) -> list[str]:
    """Which independent sources support an Indian location: description, category, coordinates."""
    ev = []
    if INDIA_WORDS.search(NOT_INDIA.sub(" ", f"{title} {description}")):
        ev.append("description")
    if INDIA_WORDS.search(NOT_INDIA.sub(" ", " | ".join(categories))):
        ev.append("category")
    if lat is not None and lon is not None:
        if in_india_outline(lon, lat):
            ev.append("coordinates")
        else:
            return []          # stated coordinates elsewhere override a keyword match
    return ev


def stage1(rec: dict[str, Any]) -> dict[str, Any]:
    """-> {"pass": bool, "reasons": [...], "topics": [...], "tier": 1..3, "disaster": bool, "mentions_people": bool}"""
    title, desc = rec.get("title") or "", rec.get("description") or ""
    cats = [c.split(":", 1)[-1] for c in rec.get("categories") or []]
    text = f"{title} | {desc} | {' | '.join(cats)}".replace("_", " ")
    reasons = []
    if rec.get("mime") not in MIMES:
        reasons.append(f"format {rec.get('mime')}")
    w, h = rec.get("width") or 0, rec.get("height") or 0
    if min(w, h) < MIN_SHORT_SIDE or w * h < MIN_PIXELS:
        reasons.append("resolution too low")
    if w * h > MAX_PIXELS or (rec.get("file_size") or 0) > MAX_BYTES:
        reasons.append("file too large")
    if w and h and max(w, h) / max(min(w, h), 1) > 3.0:
        reasons.append("panorama/strip aspect ratio")
    m = REJECT.search(text)
    if m:
        reasons.append(f"not a photograph of a scene: {m.group(0).lower()}")
    m = OFF_TOPIC.search(text)
    if m:
        reasons.append(f"off topic: {m.group(0).lower()}")
    m = NOISE.search(text)
    if m:
        reasons.append(f"noise term: {m.group(0).lower()}")
    if any(NOISE_CATEGORY.search(c) for c in cats):
        reasons.append("noise category (art, collection, vehicle or transport)")
    year = re.search(r"\b(1[89]\d\d|20\d\d)\b", rec.get("date_original") or "")
    if year and int(year.group(1)) < 1990:
        reasons.append("historical photograph (before 1990)")
    topics = [t for t, rx in TOPICS.items() if re.search(rx, text, re.I)]
    scene = bool(SCENE.search(text))
    if not scene and not set(topics) & {"aac_flyash_block", "tiles_ceramics", "brick_masonry", "reusable_component"}:
        reasons.append("no waste/demolition/recycling or target-material wording")
    if not topics:
        reasons.append("no material or scene topic")
    waste_topics = {"mixed_debris", "incoming_loads", "recycling_facility"}
    tier = 1 if scene and set(topics) & waste_topics else 2 if scene else 3
    return {"pass": not reasons, "reasons": reasons, "topics": topics, "tier": tier,
            "disaster": bool(DISASTER.search(text)), "mentions_people": bool(PEOPLE.search(text))}
