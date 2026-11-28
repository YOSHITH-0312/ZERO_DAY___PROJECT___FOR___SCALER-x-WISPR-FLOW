"""ABDM-style export: a FHIR R4 Bundle built from a saved record.

PROTOTYPE ONLY. It follows the FHIR resource shapes ABDM builds on, but it is not
certified and does not use ABHA IDs. A production version would use the NDHM FHIR
profiles and be validated against the ABDM sandbox.
"""

LOINC = "http://loinc.org"


def _obs(rid, code, display, value, unit, patient_ref, when):
    return {"resourceType": "Observation", "id": rid, "status": "preliminary",
            "code": {"coding": [{"system": LOINC, "code": code, "display": display}], "text": display},
            "subject": {"reference": patient_ref}, "effectiveDateTime": when,
            "valueQuantity": {"value": value, "unit": unit}}


def build_bundle(row):
    rec, when = row["record"], row["created_at"]
    pid = f"patient-{row['id']}"
    ref = f"Patient/{pid}"
    v = rec["vitals"]
    patient = {"resourceType": "Patient", "id": pid,
               "name": [{"text": rec.get("patient_name") or "Unknown"}]}
    if rec.get("sex") in ("female", "male"):
        patient["gender"] = rec["sex"]
    if rec.get("age_years") is not None:
        patient["extension"] = [{"url": "prototype/age-years", "valueInteger": rec["age_years"]}]
    entries = [patient,
               {"resourceType": "Encounter", "id": f"enc-{row['id']}", "status": "finished",
                "class": {"code": "AMB", "display": "ambulatory (field/PHC visit)"},
                "subject": {"reference": ref}, "period": {"start": when},
                "reasonCode": [{"text": s} for s in rec.get("symptom_labels", [])]}]
    if "bp_systolic" in v:
        o = _obs("bp", "85354-9", "Blood pressure panel", v["bp_systolic"], "mm[Hg]", ref, when)
        del o["valueQuantity"]
        o["component"] = [
            {"code": {"coding": [{"system": LOINC, "code": "8480-6", "display": "Systolic"}]},
             "valueQuantity": {"value": v["bp_systolic"], "unit": "mm[Hg]"}},
            {"code": {"coding": [{"system": LOINC, "code": "8462-4", "display": "Diastolic"}]},
             "valueQuantity": {"value": v["bp_diastolic"], "unit": "mm[Hg]"}}]
        entries.append(o)
    for key, code, name, unit in (("temp_c", "8310-5", "Body temperature", "Cel"),
                                  ("hb", "718-7", "Haemoglobin", "g/dL"),
                                  ("weight_kg", "29463-7", "Body weight", "kg"),
                                  ("spo2", "59408-5", "Oxygen saturation", "%")):
        if key in v:
            entries.append(_obs(key, code, name, v[key], unit, ref, when))
    if rec.get("pregnancy_weeks"):
        entries.append(_obs("ga", "11884-4", "Gestational age", rec["pregnancy_weeks"], "wk", ref, when))
    for i, f in enumerate(rec.get("red_flags", [])):
        entries.append({"resourceType": "Flag", "id": f"flag-{i}", "status": "active",
                        "code": {"text": f["title"]}, "subject": {"reference": ref},
                        "extension": [{"url": "prototype/severity", "valueString": f["severity"]},
                                      {"url": "prototype/action", "valueString": f["action"]}]})
    return {"resourceType": "Bundle", "type": "collection", "timestamp": when,
            "meta": {"tag": [{"code": "prototype", "display": "Not ABDM-certified"}]},
            "entry": [{"fullUrl": f"urn:uuid:{e['resourceType'].lower()}-{e['id']}", "resource": e} for e in entries]}
