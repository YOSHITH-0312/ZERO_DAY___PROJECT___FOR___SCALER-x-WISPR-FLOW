import os
import tempfile

from app import abdm, db, extractor


def run(text):
    return extractor.finalize(extractor.extract(text))


def codes(rec):
    return {f["code"] for f in rec["red_flags"]}


def test_pregnant_english_urgent():
    r = run("Patient name is Lakshmi, 24 years old, pregnant 34 weeks. BP 150/100, headache and blurry vision since morning. Hb 9.5. Weight 58 kg. No bleeding.")
    assert r["patient_name"] == "Lakshmi" and r["age_years"] == 24
    assert r["category"] == "pregnant" and r["pregnancy_weeks"] == 34
    assert r["vitals"]["bp_systolic"] == 150 and r["vitals"]["hb"] == 9.5 and r["vitals"]["weight_kg"] == 58
    assert "bleeding" not in r["symptoms"]  # negated
    assert {"pre_eclampsia", "eclampsia_signs", "anaemia"} <= codes(r)
    assert r["risk_level"] == "urgent"


def test_hinglish_fever():
    r = run("Patient Sunita, 28 saal, garbhavati 30 hafte. BP 130/80. Bukhar hai 101 degree, khansi 2 din se. Hb 10.")
    assert r["patient_name"] == "Sunita" and r["pregnancy_weeks"] == 30
    assert r["vitals"]["temp_c"] == 38.3
    assert {"fever", "cough"} <= set(r["symptoms"])


def test_telugu_script_and_digits():
    r = run("పేరు సీత, 26 సంవత్సరాలు, గర్భిణి 8 వారాలు. జ్వరం ఉంది, వాంతులు. బీపీ 110/70")
    assert r["patient_name"] == "సీత" and r["age_years"] == 26 and r["pregnancy_weeks"] == 8
    assert {"fever", "vomiting"} <= set(r["symptoms"])
    assert r["vitals"]["bp_systolic"] == 110


def test_hindi_script_digits_and_negation():
    r = run("नाम सुनीता, २८ साल, गर्भवती १२ हफ्ते। बुखार नहीं है, सिरदर्द है।")
    assert r["age_years"] == 28 and r["pregnancy_weeks"] == 12
    assert "fever" not in r["symptoms"] and "headache" in r["symptoms"]


def test_newborn_danger_signs():
    r = run("Newborn 3 days old, baby not feeding well, fever 100.4, weight 2.4 kg.")
    assert r["category"] == "newborn" and r["age_days"] == 3
    assert {"newborn_fever", "newborn_not_feeding"} <= codes(r)


def test_routine_has_no_flags_and_asks_followups():
    r = run("Ravi, 40 years. Mild cough, no fever. BP 118/76.")
    assert r["risk_level"] == "routine" and r["red_flags"] == []


def test_nothing_understood_is_never_reassuring():
    r = run("Visited house, patient is fine")
    assert r["risk_level"] == "unclear" and r["follow_up_questions"]
    assert "No red flags" not in r["summary_en"]


def test_llm_output_is_untrusted():
    base = extractor.extract("Patient is pregnant. BP 150/100")
    evil = {"patient_name": "<script>alert(1)</script>", "age_years": "999", "pregnancy_weeks": True,
            "vitals": {"hb": True, "spo2": 150, "bp_systolic": 90, "temp_c": 39.0},
            "symptoms": ["fever", "not_a_symptom", {"x": 1}], "category": "hacker", "sex": "robot"}
    out = extractor.merge(base, evil)
    assert out["patient_name"] is None and out["age_years"] is None and out["pregnancy_weeks"] is None
    assert out["vitals"]["bp_systolic"] == 150  # rule-found numbers are never overwritten
    assert "hb" not in out["vitals"] and "spo2" not in out["vitals"] and out["vitals"]["temp_c"] == 39.0
    assert out["symptoms"] == ["fever"] and out["category"] == "pregnant" and out["sex"] == "female"
    assert extractor.merge(base, "garbage") == base


def test_huge_input_is_fast():
    import time
    t = time.perf_counter()
    run("no " * 1300 + "fever " + "BP 150/100 " * 300)
    assert time.perf_counter() - t < 1.0


def test_db_and_abdm_roundtrip():
    db.DB_PATH = os.path.join(tempfile.mkdtemp(), "t.db")
    db.init()
    rec = run("Patient Lakshmi, 24 years, pregnant 34 weeks. BP 150/100, bleeding.")
    rid = db.save("client-aaaa-1111", "x", "en-IN", "rules", rec)
    assert db.get("someone-else-22", rid) is None and db.list_records("someone-else-22") == []
    bundle = abdm.build_bundle(db.get("client-aaaa-1111", rid))
    kinds = [e["resource"]["resourceType"] for e in bundle["entry"]]
    assert bundle["resourceType"] == "Bundle" and "Patient" in kinds and "Observation" in kinds and "Flag" in kinds
    assert db.list_records("client-aaaa-1111")[0]["id"] == rid
    assert db.delete("someone-else-22", rid) is False and db.delete("client-aaaa-1111", rid) is True
    assert db.purge_old(7) == 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
