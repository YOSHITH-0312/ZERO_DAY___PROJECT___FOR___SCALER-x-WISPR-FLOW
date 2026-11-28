"""Optional LLM extraction via any OpenAI-compatible chat API. Disabled unless LLM_API_KEY is set."""
import json
import os

import httpx

PROMPT = """You extract structured data from a health worker's spoken visit note (English, Hindi, Telugu or a mix).
Return ONLY a JSON object with these keys (use null when not stated, never guess):
patient_name (string), age_years (int), age_days (int, newborns only), sex ("female"|"male"),
category ("pregnant"|"newborn"|"child"|"adult"), pregnancy_weeks (int),
vitals {bp_systolic, bp_diastolic, temp_c, hb, weight_kg, spo2} (numbers; convert Fahrenheit to Celsius),
symptoms (list, only from: %s). Do not list a symptom the note says is absent."""


def enabled():
    return bool(os.getenv("LLM_API_KEY"))


def extract(transcript, symptom_codes):
    url = os.getenv("LLM_API_URL", "https://api.openai.com/v1/chat/completions")
    body = {"model": os.getenv("LLM_MODEL", "gpt-4o-mini"), "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [{"role": "system", "content": PROMPT % ", ".join(symptom_codes)},
                         {"role": "user", "content": transcript}]}
    r = httpx.post(url, json=body, timeout=20,
                   headers={"Authorization": "Bearer " + os.environ["LLM_API_KEY"]})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"])
