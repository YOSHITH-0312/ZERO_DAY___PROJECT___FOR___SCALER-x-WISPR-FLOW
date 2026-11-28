"""Offline, rule-based extraction + safety rules for ASHA / PHC visit notes.

Works with English, Hinglish (romanised Hindi), Telugu and Hindi script, with no
API key. An optional LLM (see llm.py) can improve extraction; the red-flag rules
below ALWAYS run on the final record, so safety never depends on the AI.
"""
import re

DIGITS = str.maketrans("०१२३४५६७८९౦౧౨౩౪౫౬౭౮౯", "01234567890123456789")
TE = "[\u0C00-\u0C7F]*"  # trailing Telugu letters/vowel signs (\w skips combining marks)
SPLIT = r"[,.;:\n]| and | but | aur | mariyu |और|మరియు"
NEG_BEFORE = re.compile(r"\b(no|not|without|denies|nil|never)\b")
NEG_AFTER = re.compile(r"\b(nahi|nahin|ledu|ledhu|lede)\b|नहीं|లేదు|లేవు|లేదని")

# code -> (label, keywords). Latin keywords match at a word start; Indic ones as substrings.
SYMPTOMS = {
    "fever": ("Fever", ["fever", "bukhar", "bukhaar", "jwaram", "jvaram", "జ్వర", "बुखार"]),
    "bleeding": ("Bleeding", ["bleeding", "bleed", "blood loss", "khoon beh", "khoon aa", "khoon nikal",
                              "raktham", "రక్తస్రావం", "రక్తం పడ", "రక్తం కారు", "रक्तस्राव", "खून बह", "खून आ", "खून निकल"]),
    "headache": ("Headache", ["headache", "sir dard", "sar dard", "sirdard", "talanoppi", "తలనొప్పి", "తల నొప్పి", "सिरदर्द", "सिर दर्द"]),
    "blurred_vision": ("Blurred vision", ["blurry", "blurred", "blur", "dhundhla", "dhundhli", "మసక", "धुंधला", "धुंधली", "धुँधला"]),
    "vomiting": ("Vomiting", ["vomit", "ulti", "vanthulu", "vaanthulu", "వాంతి", "వాంతులు", "उल्टी"]),
    "cough": ("Cough", ["cough", "khansi", "daggu", "దగ్గు", "खांसी", "खाँसी"]),
    "breathlessness": ("Breathlessness", ["breathless", "short of breath", "difficulty breathing", "breathing difficulty",
                                          "saans phool", "saans lene", "ayasam", "ఆయాసం", "ఊపిరి", "सांस फूल", "सांस लेने"]),
    "abdominal_pain": ("Abdominal pain", ["abdominal pain", "stomach pain", "belly pain", "pet dard", "pet mein dard",
                                          "kadupu noppi", "కడుపు నొప్పి", "కడుపునొప్పి", "पेट दर्द", "पेट में दर्द"]),
    "swelling": ("Swelling", ["swelling", "swollen", "oedema", "edema", "sujan", "vaapu", "వాపు", "सूजन"]),
    "convulsions": ("Convulsions / fits", ["convulsion", "seizure", "fits", "daure", "jhatke", "ఫిట్స్", "మూర్ఛ", "दौरे", "दौरा", "झटके"]),
    "unconscious": ("Unconscious / fainting", ["unconscious", "faint", "unresponsive", "behosh", "స్పృహ తప్ప", "बेहोश"]),
    "chest_pain": ("Chest pain", ["chest pain", "seene mein dard", "ఛాతీ నొప్పి", "छाती में दर्द", "सीने में दर्द"]),
    "diarrhoea": ("Diarrhoea", ["diarrh", "loose motion", "loose stool", "dast", "విరేచన", "दस्त"]),
    "reduced_fetal_movement": ("Reduced baby movement", ["reduced fetal movement", "decreased fetal movement", "less fetal movement",
                                                         "no fetal movement", "baby not moving", "baby is not moving", "baby movement less",
                                                         "కదలిక తక్కువ", "బిడ్డ కదలడం లేదు", "बच्चा हिल नहीं", "हलचल कम"]),
    "not_feeding": ("Not feeding", ["not feeding", "not sucking", "not breastfeeding", "poor feeding",
                                    "పాలు తాగడం లేదు", "दूध नहीं पी"]),
    "weakness": ("Weakness / pallor", ["pale", "paleness", "weakness", "anemia", "anaemia", "anaemic", "kamzori",
                                       "నీరసం", "రక్తహీనత", "खून की कमी", "कमजोरी"]),
}
NO_NEG = {"not_feeding", "reduced_fetal_movement", "unconscious"}  # phrases that already contain a negation

CATEGORY_KW = {
    "newborn": ["newborn", "new born", "neonate", "నవజాత", "नवजात"],
    "pregnant": ["pregnan", "antenatal", "garbhini", "garbhavati", "garbhvati", "garbhwati", "గర్భిణి", "గర్భవతి", "గర్భం", "गर्भवती", "गर्भ"],
    "child": ["child", "infant", "baby", "toddler", "bachcha", "bacha", "పిల్ల", "బిడ్డ", "बच्चा", "बच्ची", "शिशु"],
}

VITAL_KEYS = ("bp_systolic", "bp_diastolic", "temp_c", "hb", "weight_kg", "spo2")


def _pat(kw):
    return r"\b" + re.escape(kw) if kw.isascii() else re.escape(kw)


def _negated(low, start, end):
    before = re.split(SPLIT, low[max(0, start - 30):start])[-1]
    after = re.split(SPLIT, low[end:end + 14])[0]
    return bool(NEG_BEFORE.search(before) or NEG_AFTER.search(after))


def _has(low, kws, check_neg=True):
    for kw in kws:
        for m in re.finditer(_pat(kw), low):
            if not check_neg or not _negated(low, m.start(), m.end()):
                return True
    return False


def _category(low):
    for cat in ("newborn", "pregnant", "child"):
        if _has(low, CATEGORY_KW[cat]):
            return cat
    return "adult"


def _vitals(low):
    v = {}
    m = re.search(r"(\d{2,3})\s*(?:/|by|over|upon|बाई|బై)\s*(\d{2,3})", low)
    if m:
        s, d = int(m.group(1)), int(m.group(2))
        if 60 <= s <= 260 and 30 <= d <= 160 and s > d:
            v["bp_systolic"], v["bp_diastolic"] = s, d
    m = re.search(r"(?:temp(?:erature)?|fever|bukhar|bukhaar|jwaram|జ్వరం|बुखार|तापमान)[^\d]{0,20}(\d{2,3}(?:\.\d)?)\s*(?:°|degrees?|deg)?\s*([cf])?\b", low)
    if m:
        val, unit = float(m.group(1)), m.group(2)
        if unit == "f" or 90 <= val <= 110:
            val = (val - 32) * 5 / 9
        if 34 <= val <= 43:
            v["temp_c"] = round(val, 1)
    m = re.search(r"(?:\bhb\b|haemoglobin|hemoglobin|హిమోగ్లోబిన్|हीमोग्लोबिन)[^\d]{0,15}(\d{1,2}(?:\.\d)?)", low)
    if m and 2 <= float(m.group(1)) <= 20:
        v["hb"] = float(m.group(1))
    m = re.search(r"(\d{1,3}(?:\.\d)?)\s*(?:kgs?\b|kilos?\b|కిలో" + TE + "|किलो)", low)
    if m and 1 <= float(m.group(1)) <= 250:
        v["weight_kg"] = float(m.group(1))
    m = re.search(r"(?:spo2|oxygen|saturation)[^\d]{0,12}(\d{2,3})", low)
    if m and 50 <= int(m.group(1)) <= 100:
        v["spo2"] = int(m.group(1))
    return v


def extract(text):
    """Turn a free-text / spoken transcript into a structured record."""
    t = text.translate(DIGITS)
    low = t.lower()
    cat = _category(low)
    rec = {"patient_name": None, "age_years": None, "age_days": None, "sex": None,
           "category": cat, "pregnancy_weeks": None, "vitals": _vitals(low), "symptoms": []}

    m = re.search(r"(?i:patient(?:'s)? name is|name is|name|naam|peru|patient is|patient|పేరు|नाम)\s*[:\-]?\s*"
                  r"([A-Z\u0900-\u097F\u0C00-\u0C7F][A-Za-z\u0900-\u097F\u0C00-\u0C7F]+)", t)
    if m and m.group(1).lower() not in ("is", "has", "pregnant", "was"):
        rec["patient_name"] = m.group(1)

    m = re.search(r"(?:age\s*(?:is|:)?\s*(\d{1,3}))|(?:(\d{1,3})\s*[- ]?\s*(?:(?:years?|yrs?|yr|saal|sal)\b|సంవత్సర" + TE
                  + "|ఏళ్ల" + TE + "|साल|वर्ष|बरस))", low)
    if m:
        rec["age_years"] = int(m.group(1) or m.group(2))

    if cat == "pregnant":
        m = re.search(r"(\d{1,2})\s*(?:weeks?|wks?|hafte|haftey|వార" + TE + "|हफ्ते|हफ़्ते|सप्ताह)", low)
        if m and 1 <= int(m.group(1)) <= 45:
            rec["pregnancy_weeks"] = int(m.group(1))
        rec["sex"] = "female"
    if cat == "newborn":
        m = re.search(r"(\d{1,3})\s*(?:days?|din|రోజుల" + TE + "|दिन)", low)
        if m:
            rec["age_days"] = int(m.group(1))
    if not rec["sex"]:
        if re.search(r"\b(female|woman|girl|lady|she)\b|महिला|స్త్రీ", low):
            rec["sex"] = "female"
        elif re.search(r"\b(male|man|boy|he)\b|पुरुष|పురుష", low):
            rec["sex"] = "male"

    for code, (_, kws) in SYMPTOMS.items():
        if _has(low, kws, check_neg=code not in NO_NEG):
            rec["symptoms"].append(code)
    return rec


VITAL_RANGES = {"bp_systolic": (60, 260), "bp_diastolic": (30, 160), "temp_c": (34, 43),
                "hb": (2, 20), "weight_kg": (1, 250), "spo2": (50, 100)}
NAME_OK = re.compile(r"^[A-Za-z\u0900-\u097F\u0C00-\u0C7F .'-]{1,60}$")


def _clean_num(v, lo, hi):
    """Accept only real numbers in range (bool is an int in Python, so reject it explicitly)."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
        return None
    return v


def merge(rule_rec, llm_rec):
    """Add LLM output to the rule-based record.

    The LLM is untrusted input: every value is validated, rule-found numbers are never
    overwritten, and symptoms are unioned from a fixed whitelist (conservative).
    """
    if not isinstance(llm_rec, dict):
        return rule_rec
    out = {**rule_rec, "vitals": dict(rule_rec["vitals"]), "symptoms": list(rule_rec["symptoms"])}
    name = llm_rec.get("patient_name")
    if not out["patient_name"] and isinstance(name, str) and NAME_OK.match(name.strip()):
        out["patient_name"] = name.strip()
    for key, hi in (("age_years", 120), ("age_days", 60), ("pregnancy_weeks", 45)):
        val = _clean_num(llm_rec.get(key), 0, hi)
        if out[key] is None and val is not None:
            out[key] = int(val)
    if not out["sex"] and llm_rec.get("sex") in ("female", "male"):
        out["sex"] = llm_rec["sex"]
    if out["category"] == "adult" and llm_rec.get("category") in ("pregnant", "newborn", "child"):
        out["category"] = llm_rec["category"]
    vit = llm_rec.get("vitals") if isinstance(llm_rec.get("vitals"), dict) else {}
    for k, (lo, hi) in VITAL_RANGES.items():
        val = _clean_num(vit.get(k), lo, hi)
        if k not in out["vitals"] and val is not None:
            out["vitals"][k] = val
    syms = llm_rec.get("symptoms") if isinstance(llm_rec.get("symptoms"), list) else []
    for sym in syms:
        if isinstance(sym, str) and sym in SYMPTOMS and sym not in out["symptoms"]:
            out["symptoms"].append(sym)
    return out


def red_flags(rec):
    """Safety rules. Each flag: {code, severity: urgent|watch, title, action}."""
    flags = []
    v, sym, cat = rec["vitals"], set(rec["symptoms"]), rec["category"]
    preg, newborn = cat == "pregnant", cat == "newborn"

    def add(code, sev, title, action):
        flags.append({"code": code, "severity": sev, "title": title, "action": action})

    s, d = v.get("bp_systolic"), v.get("bp_diastolic")
    if s and d:
        if s >= 160 or d >= 110:
            add("severe_bp", "urgent", f"Severe high BP ({s}/{d})", "Refer to the nearest FRU/hospital now. Do not wait for the next visit.")
        elif s >= 140 or d >= 90:
            if preg:
                add("pre_eclampsia", "urgent", f"High BP in pregnancy ({s}/{d})", "Possible pre-eclampsia. Inform the PHC doctor today and recheck BP in 4 hours.")
            else:
                add("high_bp", "watch", f"High BP ({s}/{d})", "Recheck BP after rest and advise a PHC visit.")
        elif s < 90:
            add("low_bp", "watch", f"Low BP ({s}/{d})", "Check for dehydration or bleeding. Advise a PHC visit.")
    if preg and "bleeding" in sym:
        add("preg_bleeding", "urgent", "Bleeding in pregnancy", "Refer immediately. Arrange transport (108) to the nearest facility.")
    if preg and ("headache" in sym or "blurred_vision" in sym) and ({"blurred_vision", "swelling"} & sym or (s and s >= 140)):
        add("eclampsia_signs", "urgent", "Warning signs of eclampsia", "Severe headache with blurred vision, swelling or high BP: refer immediately.")
    if "convulsions" in sym:
        add("convulsions", "urgent", "Convulsions / fits", "Emergency. Protect from injury, do not put anything in the mouth, and call 108.")
    if "unconscious" in sym:
        add("unconscious", "urgent", "Unconscious / fainting", "Emergency. Check breathing and call 108.")
    if preg and "reduced_fetal_movement" in sym:
        add("fetal_movement", "urgent", "Reduced baby movement", "Refer for a fetal heart check today.")
    t = v.get("temp_c")
    if newborn and ("fever" in sym or (t and t >= 37.5)):
        add("newborn_fever", "urgent", "Fever in a newborn", "Any fever in a newborn is an emergency. Refer to the SNCU/hospital now.")
    elif t and t >= 39.4:
        add("high_fever", "urgent", f"Very high fever ({t} °C)", "Cool the patient and refer to the PHC today.")
    elif (t and t >= 38) or "fever" in sym:
        add("fever", "watch", "Fever" + (f" ({t} °C)" if t else ""), "Check the duration. Advise PHC testing if it lasts over 2 days.")
    if newborn and "not_feeding" in sym:
        add("newborn_not_feeding", "urgent", "Newborn not feeding", "A feeding problem in a newborn is a danger sign. Refer now.")
    hb = v.get("hb")
    if hb is not None:
        if hb < 7:
            add("severe_anaemia", "urgent", f"Severe anaemia (Hb {hb})", "Refer for evaluation, possible transfusion.")
        elif hb < (11 if preg else 12):
            add("anaemia", "watch", f"Anaemia (Hb {hb})", "Start or continue IFA tablets and give diet advice.")
    if "breathlessness" in sym:
        add("breathless", "urgent", "Breathlessness", "Refer to the PHC today. Keep the patient upright.")
    if "chest_pain" in sym:
        add("chest_pain", "urgent", "Chest pain", "Refer immediately and call 108.")
    sp = v.get("spo2")
    if sp is not None and sp < 94:
        add("low_spo2", "urgent" if sp < 90 else "watch", f"Low oxygen (SpO2 {sp}%)", "Refer to the PHC today." if sp < 90 else "Recheck in 30 minutes.")
    if preg and "abdominal_pain" in sym and "bleeding" not in sym:
        add("preg_pain", "watch", "Abdominal pain in pregnancy", "Ask about labour signs and inform the PHC doctor.")
    if cat in ("child", "newborn") and "diarrhoea" in sym:
        add("child_diarrhoea", "watch", "Diarrhoea in a child", "Start ORS and zinc. Refer if the child is drinking poorly.")
    return flags


def follow_ups(rec):
    q, v = [], rec["vitals"]
    if not rec["patient_name"]:
        q.append("What is the patient's name?")
    if rec["category"] == "newborn":
        if rec["age_days"] is None:
            q.append("How many days old is the baby?")
    elif rec["age_years"] is None:
        q.append("What is the patient's age?")
    if rec["category"] == "pregnant":
        if rec["pregnancy_weeks"] is None:
            q.append("How many weeks pregnant?")
        if "bp_systolic" not in v:
            q.append("What is the BP reading?")
    if "fever" in rec["symptoms"] and "temp_c" not in v:
        q.append("What is the temperature reading?")
    return q


def summarize(rec, flags):
    v = rec["vitals"]
    who = rec["patient_name"] or "Patient"
    bits = []
    if rec["age_years"] is not None:
        bits.append(f"{rec['age_years']}-year-old")
    if rec["age_days"] is not None:
        bits.append(f"{rec['age_days']}-day-old newborn")
    if rec["category"] == "pregnant":
        bits.append("pregnant" + (f" ({rec['pregnancy_weeks']} weeks)" if rec["pregnancy_weeks"] else ""))
    text = who + (" is " + ", ".join(bits) if bits else "") + "."
    if rec["symptoms"]:
        text += " Reports: " + ", ".join(SYMPTOMS[c][0].lower() for c in rec["symptoms"]) + "."
    readings = []
    if "bp_systolic" in v:
        readings.append(f"BP {v['bp_systolic']}/{v['bp_diastolic']}")
    if "temp_c" in v:
        readings.append(f"temperature {v['temp_c']} °C")
    if "hb" in v:
        readings.append(f"Hb {v['hb']} g/dL")
    if "weight_kg" in v:
        readings.append(f"weight {v['weight_kg']} kg")
    if "spo2" in v:
        readings.append(f"SpO2 {v['spo2']}%")
    if readings:
        text += " Readings: " + ", ".join(readings) + "."
    urgent = [f["title"] for f in flags if f["severity"] == "urgent"]
    if urgent:
        text += " URGENT: " + "; ".join(urgent) + "."
    elif flags:
        text += " Watch: " + "; ".join(f["title"] for f in flags) + "."
    elif not rec["symptoms"] and not v:
        text += " Not enough clinical detail was understood. Please re-record with symptoms and readings."
    else:
        text += " No red flags detected in this note."
    return text


def finalize(rec):
    """Add labels, red flags, risk level, English summary and follow-up questions."""
    flags = red_flags(rec)
    if any(f["severity"] == "urgent" for f in flags):
        risk = "urgent"
    elif flags:
        risk = "watch"
    elif not rec["symptoms"] and not rec["vitals"]:
        risk = "unclear"  # never show a reassuring result when nothing was understood
    else:
        risk = "routine"
    flags.sort(key=lambda f: f["severity"] != "urgent")
    return {**rec, "symptom_labels": [SYMPTOMS[c][0] for c in rec["symptoms"]],
            "red_flags": flags, "risk_level": risk,
            "summary_en": summarize(rec, flags), "follow_up_questions": follow_ups(rec)}
