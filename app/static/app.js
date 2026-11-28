// ZeroDay: browser UI. Speech uses the browser's built-in recogniser (no API key).
const $ = (id) => document.getElementById(id);

const SAMPLES = {
  en: "Patient name is Lakshmi, 24 years old, pregnant 34 weeks. BP 150/100, headache and blurry vision since morning. Hb 9.5. Weight 58 kg. No bleeding.",
  hi: "Patient Sunita, 28 saal, garbhavati 30 hafte. BP 130/80. Bukhar hai 101 degree, khansi 2 din se. Hb 10.",
  te: "పేరు సీత, 26 సంవత్సరాలు, గర్భిణి 8 వారాలు. జ్వరం ఉంది, వాంతులు. బీపీ 110/70",
  nb: "Newborn 3 days old, baby not feeding well, fever 100.4, weight 2.4 kg.",
};
const SAMPLE_LANG = { en: "en-IN", hi: "hi-IN", te: "te-IN", nb: "en-IN" };
const LABELS = [
  ["patient_name", "Name"], ["age_years", "Age (years)"], ["age_days", "Age (days)"], ["sex", "Sex"],
  ["category", "Category"], ["pregnancy_weeks", "Weeks pregnant"],
];
const VITALS = [
  ["bp", "Blood pressure"], ["temp_c", "Temperature (°C)"], ["hb", "Hb (g/dL)"],
  ["weight_kg", "Weight (kg)"], ["spo2", "SpO2 (%)"],
];

function makeClientId() {
  let id = null;
  try { id = localStorage.getItem("zeroday_client"); } catch (_) { /* storage blocked */ }
  if (!id) {
    id = crypto.randomUUID ? crypto.randomUUID() : Date.now() + "-" + Math.random().toString(16).slice(2, 12);
    try { localStorage.setItem("zeroday_client", id); } catch (_) { /* keep in memory only */ }
  }
  return id.replace(/[^A-Za-z0-9-]/g, "").slice(0, 64);
}
const CLIENT_ID = makeClientId(); // anonymous, per-browser: keeps one user's visits private from others

let lastId = null;
let recognition = null;
let listening = false;

function h(tag, props = {}, ...kids) {
  const node = document.createElement(tag);
  Object.entries(props).forEach(([k, v]) => (k === "class" ? (node.className = v) : node.setAttribute(k, v)));
  kids.flat().forEach((k) => node.append(k instanceof Node ? k : document.createTextNode(k)));
  return node;
}

async function api(path, options = {}) {
  const res = await fetch(path, { ...options, headers: { ...(options.headers || {}), "X-Client-Id": CLIENT_ID } });
  if (!res.ok) {
    let detail = "";
    try { detail = (await res.json()).detail; } catch (_) { /* ignore */ }
    if (Array.isArray(detail)) detail = "The note must be 3 to 4000 characters.";
    throw new Error(typeof detail === "string" && detail ? detail : `Request failed (${res.status})`);
  }
  return res.json();
}

/* ---------- speech ---------- */
function setupSpeech() {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!SR) {
    $("mic").disabled = true;
    $("mic-msg").textContent = "Voice input needs Chrome or Edge. You can still type the note or use a sample.";
    return;
  }
  recognition = new SR();
  recognition.continuous = true;
  recognition.interimResults = true;
  let base = "";
  recognition.onstart = () => { base = $("text").value ? $("text").value.trim() + " " : ""; };
  recognition.onresult = (e) => {
    let spoken = "";
    for (let i = 0; i < e.results.length; i++) spoken += e.results[i][0].transcript;
    $("text").value = base + spoken;
  };
  recognition.onerror = (e) => {
    const msg = {
      "not-allowed": "Microphone is blocked. Allow microphone access in the browser, then try again.",
      "no-speech": "No speech heard. Move closer to the phone and try again.",
      "network": "Speech recognition needs an internet connection in this browser. Type the note instead.",
      "language-not-supported": "This browser does not support that language. Choose another or type the note.",
    }[e.error];
    $("mic-msg").textContent = msg || `Voice input stopped (${e.error}). You can type the note instead.`;
  };
  recognition.onend = () => setListening(false);
}

function setListening(on) {
  listening = on;
  $("mic").setAttribute("aria-pressed", String(on));
  $("mic").textContent = on ? "Stop" : "Start speaking";
}

function toggleMic() {
  if (!recognition) return;
  if (listening) { recognition.stop(); return; }
  $("mic-msg").textContent = "";
  recognition.lang = $("lang").value;
  try { recognition.start(); setListening(true); } catch (_) { $("mic-msg").textContent = "Could not start the microphone. Try again."; }
}

/* ---------- analyse + render ---------- */
async function analyse() {
  const transcript = $("text").value.trim();
  if (transcript.length < 3) { $("mic-msg").textContent = "Add a visit note first: speak, type, or choose a sample."; return; }
  $("go").disabled = true;
  $("go").textContent = "Working…";
  try {
    const data = await api("/api/parse", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ transcript, language: $("lang").value, save: true }),
    });
    lastId = data.id;
    render(data);
    loadHistory();
  } catch (err) {
    $("mic-msg").textContent = "Could not make the record: " + err.message;
  } finally {
    $("go").disabled = false;
    $("go").textContent = "Make record";
  }
}

function render(data) {
  const r = data.record;
  $("result").hidden = false;

  const banner = $("banner");
  banner.className = "banner " + r.risk_level;
  banner.replaceChildren();
  if (r.risk_level === "routine") {
    banner.append("No red flags detected in this note. Refer anyway if the patient looks unwell.");
  } else if (r.risk_level === "unclear") {
    banner.append("Not enough detail understood. Please speak again with symptoms and readings (BP, temperature, Hb).");
  } else {
    banner.append(r.risk_level === "urgent" ? "Refer now: danger signs found" : "Watch closely");
    banner.append(h("ul", {}, r.red_flags.map((f) =>
      h("li", {}, h("b", {}, (f.severity === "urgent" ? "Urgent: " : "Watch: ") + f.title), f.action))));
  }

  $("warnings").replaceChildren(...data.warnings.map((w) => h("div", {}, w)));

  const fields = $("fields");
  fields.replaceChildren();
  const add = (k, v) => { if (v !== null && v !== undefined && v !== "") fields.append(h("dt", {}, k), h("dd", {}, String(v))); };
  LABELS.forEach(([key, label]) => add(label, r[key]));
  const v = r.vitals;
  VITALS.forEach(([key, label]) => add(label, key === "bp" ? (v.bp_systolic ? `${v.bp_systolic}/${v.bp_diastolic}` : null) : v[key]));
  add("Symptoms", r.symptom_labels.join(", "));

  $("summary").textContent = r.summary_en;
  $("followups").replaceChildren(...(r.follow_up_questions.length
    ? [h("b", {}, "Ask the patient: "), r.follow_up_questions.join(" ")] : []));
  $("result").scrollIntoView({ behavior: "smooth", block: "start" });
}

/* ---------- history + export ---------- */
async function loadHistory() {
  try {
    const rows = await api("/api/records?limit=10");
    const list = $("history");
    if (!rows.length) {
      list.replaceChildren(h("li", { class: "hint" }, "No visits saved yet. Make a record and it will appear here."));
      return;
    }
    list.replaceChildren(...rows.map((row) => {
      const rec = row.record;
      const title = (rec.patient_name || "Unknown patient") + (rec.age_years ? `, ${rec.age_years}` : "");
      const btn = h("button", { class: "ghost", type: "button" }, "ABDM JSON");
      btn.addEventListener("click", () => download(row.id));
      const del = h("button", { class: "ghost", type: "button", "aria-label": "Delete visit " + title }, "Delete");
      del.addEventListener("click", () => remove(row.id));
      return h("li", {}, h("span", {}, h("span", { class: "dot " + row.risk_level }), title + " · " + row.created_at.slice(0, 16).replace("T", " ")),
        h("span", { class: "btns" }, btn, del));
    }));
  } catch (_) { /* history is optional */ }
}

async function download(id) {
  if (!id) return;
  try {
    const bundle = await api(`/api/records/${id}/abdm`);
    const url = URL.createObjectURL(new Blob([JSON.stringify(bundle, null, 2)], { type: "application/json" }));
    const a = h("a", { href: url, download: `visit-${id}-abdm.json` });
    document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(url);
  } catch (err) {
    $("mic-msg").textContent = "Could not export: " + err.message;
  }
}

async function remove(id) {
  try {
    await api(`/api/records/${id}`, { method: "DELETE" });
    if (id === lastId) { $("result").hidden = true; lastId = null; }
    loadHistory();
  } catch (err) {
    $("mic-msg").textContent = "Could not delete: " + err.message;
  }
}

async function showMode() {
  try { $("mode").textContent = (await api("/api/status")).mode; }
  catch (_) { $("mode").textContent = "Server not reachable"; }
}

/* ---------- wire up ---------- */
document.querySelectorAll("[data-sample]").forEach((b) =>
  b.addEventListener("click", () => {
    $("text").value = SAMPLES[b.dataset.sample];
    $("lang").value = SAMPLE_LANG[b.dataset.sample];
  }));
$("mic").addEventListener("click", toggleMic);
$("go").addEventListener("click", analyse);
$("export").addEventListener("click", () => download(lastId));
setupSpeech();
showMode();
loadHistory();
