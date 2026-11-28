// Runs app/static/app.js against a tiny fake DOM + fake server. Usage: node tests/dom_test.js
const fs = require("fs");
const vm = require("vm");
const path = require("path");

class FNode {}
class FText extends FNode { constructor(t) { super(); this.data = String(t); } }
class FEl extends FNode {
  constructor(tag) { super(); this.tag = tag; this.children = []; this.attrs = {}; this.listeners = {};
    this.className = ""; this.hidden = false; this.value = ""; this.disabled = false; this.dataset = {}; this._t = ""; }
  append(...k) { this.children.push(...k); }
  replaceChildren(...k) { this.children = k; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  addEventListener(t, f) { this.listeners[t] = f; }
  scrollIntoView() {}
  click() { return this.listeners.click && this.listeners.click(); }
  remove() {}
  set textContent(v) { this._t = String(v); this.children = []; }
  get textContent() { return this._t + this.children.map((c) => (typeof c === "string" ? c : c instanceof FText ? c.data : c.textContent)).join(""); }
}

const els = {};
const samples = ["en", "hi", "te", "nb"].map((s) => Object.assign(new FEl("button"), { dataset: { sample: s } }));
const doc = {
  getElementById: (id) => (els[id] = els[id] || new FEl("x")),
  createElement: (t) => new FEl(t), createTextNode: (t) => new FText(t),
  querySelectorAll: () => samples, body: new FEl("body"),
};

const calls = [];
const REC = { patient_name: "Lakshmi", age_years: 24, age_days: null, sex: "female", category: "pregnant", pregnancy_weeks: 34,
  vitals: { bp_systolic: 150, bp_diastolic: 100, hb: 9.5 }, symptoms: ["headache"], symptom_labels: ["Headache"],
  red_flags: [{ code: "pre_eclampsia", severity: "urgent", title: "High BP in pregnancy (150/100)", action: "Inform the PHC doctor today." }],
  risk_level: "urgent", summary_en: "Lakshmi is 24-year-old.", follow_up_questions: ["What is the temperature reading?"] };
let history = [];
async function fakeFetch(url, opts = {}) {
  calls.push({ url, method: opts.method || "GET", cid: (opts.headers || {})["X-Client-Id"] });
  const ok = (body) => ({ ok: true, status: 200, json: async () => body });
  if (url === "/api/status") return ok({ mode: "Offline rules (LLM key not set)" });
  if (url.startsWith("/api/records?")) return ok(history);
  if (url === "/api/parse") {
    const t = JSON.parse(opts.body).transcript;
    if (t.length > 4000) return { ok: false, status: 422, json: async () => ({ detail: [{ msg: "x" }] }) };
    history = [{ id: 7, created_at: "2026-11-27T10:00:00", risk_level: "urgent", record: REC }];
    return ok({ id: 7, source: "rules", warnings: ["LLM key not set. Using offline rules."], record: REC });
  }
  if (url === "/api/records/7" && opts.method === "DELETE") { history = []; return ok({ deleted: 7 }); }
  if (url === "/api/records/7/abdm") return ok({ resourceType: "Bundle" });
  return { ok: false, status: 404, json: async () => ({ detail: "Record not found" }) };
}

const ctx = { document: doc, window: {}, Node: FNode, fetch: fakeFetch, console,
  localStorage: { _d: {}, getItem(k) { return this._d[k] || null; }, setItem(k, v) { this._d[k] = v; } },
  crypto: { randomUUID: () => "123e4567-e89b-12d3-a456-426614174000" },
  Blob: class {}, URL: { createObjectURL: () => "blob:x", revokeObjectURL() {} }, setTimeout };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(path.join(__dirname, "../app/static/app.js"), "utf8"), ctx);

let failed = 0;
const check = (name, cond) => { console.log((cond ? "PASS " : "FAIL ") + name); if (!cond) failed++; };
const tick = () => new Promise((r) => setImmediate(r));

(async () => {
  await tick();
  check("status chip shows mode", els.mode.textContent.includes("Offline rules"));
  check("mic disabled with hint when browser has no speech API", els.mic.disabled && els["mic-msg"].textContent.includes("Chrome"));
  samples[2].click();
  check("telugu sample fills box + language", els.text.value.includes("సీత") && els.lang.value === "te-IN");
  els.text.value = "ab"; await els.go.click(); await tick();
  check("short note gives a clear message (no request sent)", els["mic-msg"].textContent.includes("Add a visit note") && !calls.some((c) => c.url === "/api/parse"));
  els.text.value = "Patient Lakshmi pregnant BP 150/100"; await els.go.click(); await tick();
  check("urgent banner shown with action", els.banner.className === "banner urgent" && els.banner.textContent.includes("Inform the PHC doctor"));
  check("record fields rendered", els.fields.textContent.includes("Lakshmi") && els.fields.textContent.includes("150/100"));
  check("follow-up question shown", els.followups.textContent.includes("temperature"));
  check("warning shown", els.warnings.textContent.includes("LLM key not set"));
  check("button re-enabled after request", els.go.disabled === false && els.go.textContent === "Make record");
  check("history lists the saved visit with delete button", els.history.textContent.includes("Lakshmi, 24") && els.history.textContent.includes("Delete"));
  check("every request carries the browser id", calls.every((c) => c.cid === "123e4567-e89b-12d3-a456-426614174000"));
  els.text.value = "x".repeat(4001); await els.go.click(); await tick();
  check("server validation error shown in plain words", els["mic-msg"].textContent.includes("3 to 4000"));
  await els.export.click(); await tick();
  check("export calls the ABDM endpoint", calls.some((c) => c.url === "/api/records/7/abdm"));
  const delBtn = els.history.children[0].children[1].children[1];
  await delBtn.click(); await tick();
  check("delete removes record, hides result, shows empty state", calls.some((c) => c.method === "DELETE") && els.result.hidden === true && els.history.textContent.includes("No visits saved yet"));
  console.log(failed ? `\n${failed} FAILED` : "\nAll UI checks passed.");
  process.exit(failed ? 1 : 0);
})();
