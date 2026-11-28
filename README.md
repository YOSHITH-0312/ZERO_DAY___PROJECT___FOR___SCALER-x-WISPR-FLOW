![ZeroDay](zeroday-social-preview.png.jpeg)
# ZeroDay

A voice-first prototype for ASHA workers and PHC doctors. The worker speaks a visit note in
Telugu, Hindi, Hinglish or English. The app turns it into a structured record, flags danger
signs, writes an English summary, and exports an ABDM-style FHIR bundle.

## Run it (one command, no keys needed)

```bash
docker compose up --build
```

Open http://localhost:8000 in Chrome or Edge. Use **Sample notes** if you have no microphone.

Without an `LLM_API_KEY` the app uses offline rules and the header shows "Offline rules (LLM key not set)".
To add AI extraction, copy `.env.example` to `.env`, set `LLM_API_KEY`, and run again.

Without Docker:

```bash
pip install -r requirements.txt
uvicorn app.main:app --reload
```

## How it works

| Step | What happens | Needs internet or a key? |
|------|--------------|--------------------------|
| Speak | Browser speech recognition fills the text box (te-IN, hi-IN, en-IN) | Chrome sends audio to its speech service. Typing and samples work offline. |
| Extract | `app/extractor.py` finds name, age, pregnancy weeks, BP, temperature, Hb, weight, SpO2 and symptoms. It handles negation ("no bleeding") and Telugu/Hindi digits. | No |
| Optional AI | `app/llm.py` improves extraction when `LLM_API_KEY` is set. Failures fall back to rules. | Yes (optional) |
| Red flags | Rules in `red_flags()` always run on the final record, even with AI on. | No |
| Save + export | SQLite storage, and an ABDM-style FHIR R4 bundle at `/api/records/{id}/abdm` | No |

## API

- `GET /api/status`: shows whether AI is enabled
- `POST /api/parse`: body `{ "transcript": "...", "language": "en-IN", "save": true }`
- `GET /api/records`, `GET /api/records/{id}`, `GET /api/records/{id}/abdm`, `DELETE /api/records/{id}` (all need the `X-Client-Id` header, which the UI sends automatically)

## Failure handling

- No microphone or an unsupported browser: type the note or use a sample.
- Speech service offline: type the note.
- LLM key missing, quota exceeded or API down: offline rules run and a notice is shown.
- Missing details: the app lists follow-up questions to ask the patient.

## Tests

```bash
pip install -r requirements.txt -r requirements-dev.txt
python -m pytest -q                      # logic + API tests
node tests/dom_test.js                   # browser UI logic against a fake server
docker compose up --build -d && python scripts/smoke_test.py   # end-to-end on the running app
```

## Safety, privacy and security choices

- **Never falsely reassuring:** if the note has no symptoms or readings, the result is "Not enough detail understood", not green. A green result still says to refer if the patient looks unwell.
- **Safety does not depend on AI:** red-flag rules are plain code and run on the final record. LLM output is treated as untrusted: validated, range-checked, symptoms limited to a fixed list, and it can never overwrite numbers found by the rules.
- **Privacy:** each browser gets an anonymous id. Visits are visible only to that browser, can be deleted from the UI, and are purged from the server after `RETENTION_DAYS` (default 7). Cache is disabled for API responses. Do not enter real patient details in the demo.
- **Abuse limits:** note length is capped at 4000 characters and `/api/parse` is rate-limited per IP (`RATE_LIMIT_PER_MIN`, default 30) to protect a public link and any LLM key.
- **Web security:** no HTML is built from user text (the UI uses `textContent`), SQL is parameterised, CSP and other security headers are set, and the container runs as a non-root user.
- **Not included (needed before real use):** user login, encryption at rest, audit logs, consent capture, and clinical validation. The anonymous browser id keeps casual users apart but is not real authentication.

## Limits (honest list)

- Red-flag rules are simplified examples based on common maternal and newborn danger signs. A clinician must review them before any real use.
- The FHIR export is ABDM-style and not certified. It does not use ABHA IDs.
- Keyword rules cover common phrases, not all dialects. The AI path widens coverage.
