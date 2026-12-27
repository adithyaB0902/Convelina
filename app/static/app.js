"use strict";
let token = sessionStorage.getItem("t");
const main = document.getElementById("main"), msg = document.getElementById("msg");
// All text is added with textContent, so document content can never run as markup.
function el(tag, props = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) k.startsWith("on") ? n.addEventListener(k.slice(2), v) : k === "class" ? n.className = v : n.setAttribute(k, v);
  n.append(...kids.flat(Infinity).filter(x => x !== null && x !== undefined && x !== false));
  return n;
}
function say(t) { msg.textContent = t; clearTimeout(say.h); say.h = setTimeout(() => msg.textContent = "", 6000); }
async function api(path, opts = {}) {
  const headers = token ? { Authorization: "Bearer " + token } : {};
  if (opts.json) { headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(opts.json); opts.method ||= "POST"; }
  const r = await fetch(path, { ...opts, headers });
  if (opts.blob && r.ok) return r.blob();
  const d = await r.json().catch(() => ({ error: "Server error" }));
  if (r.status === 401 && token) { forget(); }
  if (!r.ok) throw Object.assign(new Error(d.error), { second: d.second_step, enabled: d.enabled });
  return d;
}
const act = fn => async e => {
  e?.preventDefault();
  const b = e?.submitter || (e?.currentTarget?.tagName === "BUTTON" ? e.currentTarget : null);
  if (b) { b.disabled = true; b.setAttribute("aria-busy", "true"); }
  try { await fn(e); } catch (x) { say(tr(x.message)); }
  finally { if (b) { b.disabled = false; b.removeAttribute("aria-busy"); } }
};
// Text that stays in English (rules, guide, drafts) is marked so screen readers pronounce it correctly.
const en = (tag, props, ...kids) => el(tag, { lang: "en", ...props }, ...kids);
function forget() { token = null; sessionStorage.removeItem("t"); report = null; uploadErrors = []; editing = null; goal = "check"; picked = {}; talk = []; start(); }
async function logout() { try { await api("/api/auth/logout", { method: "POST" }); } catch { /* token already invalid */ } forget(); }
const NAMES = { full_name: "Name", father_name: "Father's name", dob: "Date of birth", gender: "Gender", aadhaar: "Aadhaar", pan: "PAN", passport: "Passport", marksheet: "Class 10 mark sheet", epfo: "EPFO", voter: "Voter ID", dl: "Driving licence", birth: "Birth certificate", bank: "Bank passbook", community: "Community certificate", mother_name: "Mother's name", spouse_name: "Husband or wife", place_of_birth: "Place of birth", address: "Address", mobile: "Mobile", email: "Email", blood_group: "Blood group", one_and_same: "One and the same person", name_declaration: "Declaration of correct value", epfo_joint: "EPFO joint declaration worksheet" };
const nice = s => tr(NAMES[s] || String(s).replaceAll("_", " ").toLowerCase().replace(/^./, c => c.toUpperCase()));
const field = (label, input) => [el("label", { for: input.id }, label), input];

// Letters that differ between two strings are marked (longest common subsequence).
function marked(a, b) {
  const x = [...a.toUpperCase()], y = [...b.toUpperCase()];
  const L = Array.from({ length: x.length + 1 }, () => Array(y.length + 1).fill(0));
  for (let i = x.length - 1; i >= 0; i--) for (let j = y.length - 1; j >= 0; j--) L[i][j] = x[i] === y[j] ? L[i + 1][j + 1] + 1 : Math.max(L[i + 1][j], L[i][j + 1]);
  const pa = [], pb = [], A = [...a], B = [...b];
  let i = 0, j = 0;
  while (i < x.length || j < y.length) {
    if (i < x.length && j < y.length && x[i] === y[j]) { pa.push(A[i++]); pb.push(B[j++]); }
    else if (j >= y.length || (i < x.length && L[i + 1][j] >= L[i][j + 1])) pa.push(el("mark", {}, A[i++]));
    else pb.push(el("mark", {}, B[j++]));
  }
  return [pa, pb];
}
function slip(labelA, a, labelB, b) {
  const [pa, pb] = marked(String(a), String(b));
  return el("div", { class: "slip" }, el("div", {}, el("span", {}, labelA), el("strong", {}, pa)), el("div", {}, el("span", {}, labelB), el("strong", {}, pb)));
}
function speak(text) {
  if (!window.speechSynthesis) return say(tr("Reading aloud is not available in this browser"));
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text); u.lang = /[\u0B80-\u0BFF]/.test(text) ? "ta-IN" : /[\u0900-\u097F]/.test(text) ? "hi-IN" : "en-IN";
  speechSynthesis.speak(u);
}
const listenButton = node => el("button", { class: "alt listen", onclick: () => speak(node().innerText) }, t("listen"));

// Authenticator setup and code entry.
async function twoStepSetup(box, done) {
  const r = await api("/api/auth/totp/setup", { method: "POST" });
  box.replaceChildren(el("p", {}, tr("In an authenticator app, choose to enter a setup key and type this key:")),
    el("p", {}, el("code", { id: "totpkey" }, r.secret.match(/.{1,4}/g).join(" "))),
    el("p", {}, el("a", { href: r.uri }, tr("Or open the authenticator app on this device"))), codeForm(done));
}
function codeForm(done, path = "/api/auth/totp/verify") {
  const code = el("input", { id: "totp", inputmode: "numeric", maxlength: "7", autocomplete: "one-time-code", required: "" });
  return el("form", { onsubmit: act(async () => { await done(await api(path, { json: { code: code.value } })); }) },
    field(tr("6-digit code from the app"), code), el("button", { id: "totpgo" }, tr("Confirm")));
}
const useToken = async r => { token = r.token; sessionStorage.setItem("t", token); await start(); };
async function secondStep(enabled) {
  const box = el("div", {});
  document.getElementById("tools").append(el("button", { id: "out", onclick: logout }, t("signout")));
  main.replaceChildren(el("section", { class: "sheet" }, el("h2", {}, tr("Two-step sign-in")), box));
  if (enabled) box.append(codeForm(useToken)); else await twoStepSetup(box, useToken);
}
function twoStepPanel(on) {
  const box = el("div", {});
  box.append(on ? el("div", {}, el("p", {}, tr("Two-step sign-in is on.")), el("p", { class: "muted" }, tr("To turn it off, enter a new code from the app.")),
      codeForm(async () => { say(tr("Two-step sign-in is off")); await start(); }, "/api/auth/totp/off"))
    : el("button", { class: "alt", id: "totpstart", onclick: act(() => twoStepSetup(box, useToken)) }, tr("Turn on two-step sign-in")));
  return el("div", {}, el("h3", {}, tr("Two-step sign-in")), box);
}
// Sign out after 15 minutes without use, for shared and help-centre computers.
let idle;
function restartIdle() { clearTimeout(idle); if (token) idle = setTimeout(async () => { await logout(); say(tr("Signed out after 15 minutes without use")); }, 15 * 60 * 1000); }
["pointerdown", "keydown", "scroll"].forEach(e => addEventListener(e, restartIdle, { passive: true }));

const RESULT = { same: "Matches", format: "Written differently", differs: "Differs", one: "Only on one" };
const TONE = { same: "SAME", format: "LOW", differs: "HIGH", one: "" };
function quickCheck() {
  const ids = { full_name: ["na", "nb"], dob: ["da", "db"] }, inputs = {};
  const row = k => {
    const pair = [0, 1].map(i => {
      const id = ids[k]?.[i] || `q${i}_${k}`, label = nice(k) + ", " + (i ? t("second") : t("first"));
      const x = k === "gender" ? el("select", { id, "aria-label": label }, ["", "MALE", "FEMALE", "TRANSGENDER"].map(v => el("option", { value: v }, v || "-")))
        : el("input", { id, "aria-label": label, type: k === "dob" ? "date" : "text", autocomplete: "off", maxlength: k === "address" ? "250" : "120" });
      return x;
    });
    inputs[k] = pair;
    return el("div", { class: "qrow" }, el("span", {}, nice(k)), pair);
  };
  const head = () => el("div", { class: "qrow qhead", "aria-hidden": "true" }, el("span", {}, tr("Detail")), el("b", {}, t("first")), el("b", {}, t("second")));
  const out = el("div", { id: "qout", "aria-live": "polite" });
  const run = act(async () => {
    const side = i => Object.fromEntries(Object.entries(inputs).map(([k, p]) => [k, p[i].value]));
    const r = await api("/api/v1/quick-check", { json: { a: side(0), b: side(1) } });
    const count = s => r.rows.filter(x => x.status === s).length;
    out.replaceChildren(el("p", { class: "verdict " + (count("differs") ? "HIGH" : "SAME") },
      tr("{0} match, {1} written differently, {2} differ, {3} only on one", count("same"), count("format"), count("differs"), count("one"))),
      ...r.rows.map(x => el("div", { class: "result " + x.status }, el("h3", {}, nice(x.field)),
        x.status === "one" ? el("p", {}, x.a || x.b) : slip(t("first"), x.a, t("second"), x.b),
        el("p", { class: "verdict " + (x.status === "one" ? "" : x.severity || TONE[x.status]) }, tr(RESULT[x.status])))),
      listenButton(() => out.querySelector(".verdict")));
  });
  return el("section", { class: "sheet" }, el("h2", {}, tr("Compare two documents, detail by detail")),
    el("p", {}, tr("Type what each document says. Leave blank what is not on it.")),
    el("form", { onsubmit: run }, head(), ["full_name", "dob", "father_name", "mother_name", "address"].map(row),
      el("details", { class: "more" }, el("summary", {}, tr("More details")), ["gender", "place_of_birth", "spouse_name", "mobile", "email", "blood_group"].map(row)),
      el("button", { id: "quick" }, t("check"))), out);
}

// The opening picture: two records scanned and matched. No person or made-up details are shown.
function scene() {
  const card = cls => el("div", { class: "idcard " + cls, "aria-hidden": "true" }, el("span", { class: "photo" }),
    el("span", { class: "bars" }, el("i"), el("i"), el("i")), el("span", { class: "beam" }));
  return el("figure", { class: "scene" }, card("one"), el("span", { class: "match", "aria-hidden": "true" }, "\u2713"), card("two"),
    el("figcaption", {}, tr("One you. Every document should agree.")));
}
function howItWorks() {
  const steps = [["Add your documents", "Drop in several at once: PDF, photo or DigiLocker XML."],
    ["The AI reads each one", "It works out what each document is and picks out the details."],
    ["See what differs", "Every detail is compared across all of them, side by side."],
    ["Fix it in the right order", "Steps, papers to carry and the official website for each change."]];
  return el("section", { class: "how" }, el("h2", {}, tr("How it works")),
    el("ol", {}, steps.map(([h, d]) => el("li", {}, el("h3", {}, tr(h)), el("p", {}, tr(d))))));
}
function login() {
  const email = el("input", { id: "email", type: "email", required: "", autocomplete: "email" });
  const name = el("input", { id: "name", autocomplete: "name" });
  const code = el("input", { id: "code", inputmode: "numeric", maxlength: "6", autocomplete: "one-time-code" });
  const step2 = el("div", { hidden: "" }, field(t("code"), code), el("button", { id: "verify", type: "button", onclick: act(async () => {
    token = (await api("/api/auth/verify", { json: { email: email.value, code: code.value, full_name: name.value } })).token;
    sessionStorage.setItem("t", token); start();
  }) }, t("doSignin")));
  const views = { Check: () => [el("div", { class: "hero immerse" }, el("div", { class: "herotext" }, el("h1", {}, t("hero")), el("p", { class: "lead" }, t("intro")),
          el("button", { id: "start", class: "cta", onclick: act(() => show("Sign")) }, tr("Check my documents"))), scene()),
      howItWorks(), quickCheck(),
      el("p", { class: "muted" }, tr("DigiLocker fetches a document only when its name matches your Aadhaar. This tool shows what differs and how to fix it."))],
    Guide: guideView, Sign: () => [el("section", { class: "sheet" }, el("h2", {}, t("signin")), el("form", { onsubmit: act(async () => {
      const r = await api("/api/auth/request", { json: { email: email.value } });
      step2.hidden = false; if (r.dev_otp) code.value = r.dev_otp; say(tr("Code sent"));
    }) }, el("div", { class: "pair" }, el("div", {}, field(t("email"), email)), el("div", {}, field(t("yourName"), name))),
      el("button", { id: "send" }, t("sendCode"))), step2)], Seal: () => [sealChecker()] };
  const show = async k => {
    pub = k;
    main.replaceChildren(el("nav", { class: "tabs", "aria-label": tr("Sections") }, Object.keys(views).map(n => el("button", { id: "pub" + n,
      ...(n === k ? { "aria-current": "page" } : {}), onclick: act(() => show(n)) }, t("pub" + n)))), ...[await views[k]()].flat());
  };
  return show(pub);
}
let pub = "Check", guideData = null;
async function guideView() {
  guideData ||= await api("/api/v1/guide");
  const list = el("div", { id: "guidelist" });
  const search = el("input", { id: "gsearch", type: "search", placeholder: t("search"), "aria-label": t("search") });
  const part = (title, node) => [el("h3", {}, title), node];
  const entry = g => {
    const body = el("div", {},
      el("p", { class: "muted" }, t(g.sourced ? "sourced" : "general")),
      part(t("law"), en("p", {}, g.law)), part(t("steps"), en("ol", {}, g.steps.map(x => el("li", {}, x)))),
      part(t("carry"), en("ul", { class: "ticks" }, g.carry.map(x => el("li", {}, el("label", {}, el("input", { type: "checkbox" }), x))))),
      el("div", { class: "pair" }, el("div", { class: "verdict SAME" }, el("h3", {}, t("do")), g.do.map(x => en("p", {}, x))),
        el("div", { class: "verdict HIGH" }, el("h3", {}, t("dont")), g.dont.map(x => en("p", {}, x)))),
      part(t("links"), en("ul", {}, g.links.map(l => el("li", {}, el("a", { href: l.url, target: "_blank", rel: "noopener" }, l.title), ` (${l.kind})`)))));
    return el("details", { class: "sheet", id: "g_" + g.id }, en("summary", {}, g.name, el("span", { class: "muted" }, g.group)), body, listenButton(() => body));
  };
  const draw = () => {
    const q = search.value.trim().toLowerCase();
    const found = guideData.entries.filter(g => !q || new RegExp(g.match, "i").test(q) || (g.name + " " + g.group + " " + g.steps.join(" ")).toLowerCase().includes(q));
    list.replaceChildren(...(found.length ? found.map(entry) : [el("p", {}, tr("Nothing found. Try a document name."))]));
  };
  search.addEventListener("input", draw); draw();
  return el("div", {}, el("h2", {}, t("pubGuide")), el("p", { class: "muted" }, t("english") + " " + tr("Written {0}.", guideData.checked)), search, list);
}

function sealChecker() {
  const box = el("textarea", { id: "qr", rows: "3" }), out = el("p", {});
  return el("section", { class: "sheet" }, el("h2", {}, tr("Check a seal")), field(tr("Paste the text scanned from a draft's QR code"), box),
    el("button", { class: "alt", onclick: act(async () => {
      const r = await api("/api/v1/verify", { json: { qr: box.value } });
      out.textContent = r.valid ? tr("Valid seal. Draft {0}", r.payload.affidavit_id) : tr("INVALID seal");
    }) }, tr("Check seal")), out);
}

function conflictCard(c, actions) {
  return el("div", { class: "sheet card" },
    el("h3", {}, nice(c.field) + ": " + nice(c.category)),
    slip(nice(c.type_a), c.val_a, nice(c.type_b), c.val_b),
    el("p", { class: "verdict " + c.severity }, t(c.severity)),
    el("p", {}, tr("Reference: {0}", ""), en("span", {}, c.precedence.basis)), en("p", { class: "muted" }, c.precedence.note),
    c.scores && el("details", { class: "scores" }, el("summary", {}, tr("Matching scores")),
      en("p", { class: "muted" }, `Jaro-Winkler ${c.scores.jaro_winkler}, Levenshtein ${c.scores.levenshtein}, Token sort ${c.scores.token_sort}, Combined ${c.scores.composite}`)),
    actions);
}

function docTable(docs, onDelete, onEdit) {
  const cell = (label, ...kids) => el("td", { "data-label": tr(label) }, ...kids);
  return el("table", { class: "docs" }, el("tr", {}, ["Document", "Name", "Father", "Born", "Status"].map(h => el("th", {}, tr(h))), el("th", {})),
    docs.map(d => el("tr", {}, cell("Document", el("strong", {}, nice(d.type))), cell("Name", d.fields.full_name || "-"), cell("Father", d.fields.father_name || "-"),
      cell("Born", d.fields.dob || String(d.fields.yob || "-")),
      cell("Status", d.needs_review ? tr("Needs manual review (unclear scan)") : d.is_verified ? tr("Officer verified") : tr("Read ({0}%)", d.ocr_confidence),
        d.fields.warnings.map(w => el("div", { class: "muted" }, tr(w))),
        d.fields.edited?.length ? el("div", { class: "muted" }, tr("Typed by you: {0}", d.fields.edited.map(k => k === "expiry" ? tr("Valid till") : nice(k)).join(", "))) : null),
      el("td", {}, onEdit && el("button", { class: "alt edit", onclick: act(() => onEdit(d)) }, tr("Check details")), onDelete && el("button", { class: "alt", onclick: act(() => onDelete(d)) }, tr("Delete"))))));
}

function draftForm(c) {
  const box = el("div", {});
  const open = () => {
    const tpl = el("select", { id: "tpl" + c.id }, el("option", { value: "one_and_same" }, tr("One and the same person")), el("option", { value: "name_declaration" }, tr("Declaration of correct value")), el("option", { value: "epfo_joint" }, tr("EPFO joint declaration worksheet")));
    const right = el("select", { id: "right" + c.id }, el("option", { value: "" }, tr("Choose...")), [c.val_a, c.val_b].map(v => el("option", { value: v }, v)));
    const inputs = Object.fromEntries(["declarant_name", "parent_name", "address", "place"].map(k => [k, el("input", { id: k + c.id, name: k })]));
    box.replaceChildren(...field(tr("Draft type"), tpl), ...field(tr("Which value is correct?"), right),
      ...Object.entries(inputs).flatMap(([k, i]) => field(nice(k), i)), el("p", { class: "muted" }, tr("The draft itself is in English.")),
      el("button", { class: "create", onclick: act(async () => {
        const answers = Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value])); answers.correct_value = right.value;
        const d = await api("/api/v1/drafts", { json: { conflict_id: c.id, template: tpl.value, answers } });
        box.replaceChildren(el("p", {}, tr("Draft created and sealed.")), el("button", { onclick: act(() => download(d.id)) }, tr("Download PDF")));
      }) }, tr("Create draft")));
  };
  box.append(el("button", { class: "alt prepare", onclick: open }, tr("Prepare correction draft")));
  return box;
}
async function download(id) {
  const url = URL.createObjectURL(await api(`/api/v1/drafts/${id}/pdf`, { blob: true }));
  el("a", { href: url, download: "convelina-draft.pdf" }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
}

let tab = "Docs";
const sheet = (...kids) => el("section", { class: "sheet" }, ...kids);
async function citizen() {
  const [docs, conflicts, cases] = await Promise.all(["documents", "conflicts", "cases"].map(p => api("/api/v1/" + p)));
  const views = { Docs: () => docsView(docs), Diff: () => diffView(conflicts), Plan: () => planView(docs),
    Guide: guideView, Ask: askView, AI: aiView, Review: () => reviewView(cases), Data: dataView };
  const body = await views[tab]();
  const go = k => act(async () => { tab = k; await citizen(); });
  const steps = [["Docs", "Add documents", docs.length >= 2], ["Diff", "Compare", conflicts.length > 0], ["Plan", "Fix", cases.length > 0]];
  main.replaceChildren(el("div", { class: "app" },
    el("nav", { class: "tabs side", "aria-label": tr("Sections") }, Object.keys(views).map(k => el("button", { id: "tab" + k,
      ...(k === tab ? { "aria-current": "page" } : {}), onclick: act(async () => { tab = k; await citizen(); }) }, t("tab" + k)))),
    el("div", { class: "work" }, el("ol", { class: "steps", "aria-label": tr("Your progress") }, steps.map(([k, label, done], i) =>
      el("li", { class: done ? "done" : "" }, el("button", { class: "step", onclick: go(k) }, el("span", { class: "n" }, done ? "✓" : String(i + 1)), tr(label))))), body)));
  main.querySelector('.side [aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "center" });
}
let report = null, uploadErrors = [], goal = "check", editing = null;
const EDITABLE = ["full_name", "father_name", "mother_name", "spouse_name", "dob", "gender", "place_of_birth", "address", "mobile", "email", "blood_group", "expiry"];
const HELD = { have: "Have", attention: "Needs attention", missing: "Missing" };
let picked = {};     // only the values the person chose themselves; the rest stay suggestions
const analyze = () => api("/api/v1/analyze", { json: { goal, correct: picked } });
function editView(d) {
  const inputs = EDITABLE.map(k => {
    const old = d.fields[k] || "", id = "edit_" + k;
    const input = k === "gender" ? el("select", { id }, el("option", { value: "" }, tr("Not on this document")), ["MALE", "FEMALE", "TRANSGENDER"].map(v => el("option", { value: v }, v)))
      : el("input", { id, maxlength: k === "address" ? "250" : "120", ...(k === "dob" || k === "expiry" ? { type: "date" } : { placeholder: tr("Not read. Fill in if it is on the document") }) });
    input.value = old;
    return [k, input];
  });
  return el("form", { id: "editform", onsubmit: act(async () => {
    await api(`/api/v1/documents/${d.id}/fields`, { json: { fields: Object.fromEntries(inputs.map(([k, i]) => [k, i.value])) } });
    editing = null; report = null; picked = {}; await citizen(); say(tr("Saved"));
  }) }, el("h2", {}, tr("Check what was read: {0}", nice(d.type))),
    el("p", {}, tr("Compare with your document and correct anything wrong. Leave blank what is not on it.")),
    el("div", { class: "pair" }, inputs.map(([k, i]) => el("div", {}, field(k === "expiry" ? tr("Valid till") : nice(k), i)))),
    el("button", { id: "savefields" }, tr("Save")), el("button", { class: "alt", type: "button", onclick: act(async () => { editing = null; await citizen(); }) }, tr("Cancel")));
}
const STATUS = { change: "Needs a change", renew: "Expired: renew", check: "Check this", ok: "No change needed" };
const CELL = { same: "Matches", format: "Written differently", differs: "Differs", undecided: "You decide" };
function reportView(r) {
  const redo = async e => { const s = e.target; if (s.value) picked[s.dataset.field] = s.value; else delete picked[s.dataset.field]; report = await analyze(); await citizen(); };
  const list = r.checklist.length ? [el("h2", {}, tr("Passport checklist")),
    el("table", {}, r.checklist.map(i => el("tr", { class: i.status === "have" ? "" : "differs" }, el("th", {}, en("span", {}, i.item)), el("td", {}, tr(HELD[i.status])),
      el("td", {}, en("span", {}, i.note), i.documents.length ? " " + i.documents.map(nice).join(", ") : "")))),
    el("p", {}, tr("Also take:")), el("ul", {}, r.take.map(x => en("li", {}, x))),
    r.sources.map(s => el("p", {}, el("a", { href: s.url, target: "_blank", rel: "noopener" }, s.title)))] : null;
  const compared = r.fields.map(f => {
    const pick = el("select", { class: "right", id: "right_" + f.field, "data-field": f.field, onchange: act(redo) },
      !f.suggested && el("option", { value: "" }, tr("Choose...")), f.choices.map(v => el("option", { value: v }, v)));
    pick.value = f.suggested || "";
    return el("div", { class: "compared" }, el("h3", {}, nice(f.field) + (f.agree ? " ✓" : "")),
      el("table", {}, f.values.map(c => el("tr", { class: c.status }, el("th", {}, nice(c.type)), el("td", {}, c.value), el("td", {}, tr(CELL[c.status]))))),
      !f.agree && [el("label", { for: pick.id }, tr("Treat this as correct")), pick,
        el("p", { class: "muted" }, tr("Why:") + " ", en("span", {}, f.why))],
      f.warning && el("p", { class: "verdict MEDIUM" }, en("span", {}, f.warning)));
  });
  const cards = r.documents.map(d => el("details", { class: "doc " + d.status, ...(d.status === "change" || d.status === "renew" ? { open: "" } : {}) },
    el("summary", {}, nice(d.type), el("span", {}, tr(STATUS[d.status]))),
    d.issues.map(i => slip(tr("{0} now", nice(i.field)), i.from, tr("Should be"), i.to)),
    d.expired && el("p", { class: "verdict HIGH" }, tr("Validity ended on {0}", d.expiry)),
    d.proof.length ? el("p", {}, tr("Take as proof:") + " " + d.proof.map(nice).join(", ")) : null,
    d.steps.length ? [el("h4", {}, tr("What to do")), el("ol", {}, d.steps.map(x => en("li", {}, x))),
      el("h4", {}, tr("What to carry")), el("ul", {}, d.carry.map(x => en("li", {}, x))),
      el("h4", {}, tr("Do not")), el("ul", {}, d.dont.map(x => en("li", {}, x)))] : null,
    d.rules.map(x => el("p", { class: "muted" }, en("span", {}, x.text + " "), el("a", { href: x.source, target: "_blank", rel: "noopener" }, tr("Source")))),
    d.issues.length ? el("button", { type: "button", class: "chip askthis", onclick: act(async () => {
      pending = `How do I correct my ${d.issues[0].field.replaceAll("_", " ").replace("dob", "date of birth")} in ${NAMES[d.type]}?`; tab = "Ask"; await citizen(); }) }, tr("Ask the AI how to fix this")) : null,
    d.status !== "ok" && d.portal && el("p", {}, el("a", { href: d.portal.url, target: "_blank", rel: "noopener" }, tr("Official website") + ": " + d.portal.title))));
  return el("div", { id: "report" }, el("h2", {}, tr("Report on {0} documents", r.compared)),
    el("p", { class: "verdict " + (r.to_change.length ? "HIGH" : "SAME") }, r.to_change.length ? tr("Change needed in: {0}", r.to_change.map(nice).join(", ")) : r.compared > 1 ? tr("No document needs a change") : tr("Add at least one more document to compare.")),
    el("div", { class: "tiles" }, [[r.compared, "Documents compared", ""], [r.to_change.length, "Need a change", "bad"],
      [r.documents.filter(d => d.status === "ok").length, "No change needed", "good"], [r.fields.filter(f => !f.agree).length, "Details that differ", ""]]
      .map(([n, label, cls]) => el("div", { class: "tile " + (n ? cls : "") }, el("strong", {}, String(n)), el("span", {}, tr(label))))),
    el("button", { class: "alt", id: "reportpdf", onclick: act(async () => {
      const url = URL.createObjectURL(await api("/api/v1/report", { json: { goal, correct: picked }, blob: true }));
      el("a", { href: url, download: "convelina-report.pdf" }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
    }) }, tr("Download this report (PDF)")), list,
    r.unread.length ? el("p", {}, tr("Not compared (unclear scan): {0}", r.unread.map(nice).join(", "))) : null,
    el("h2", {}, tr("Every detail, side by side")), matrixTable(r),
    compared, el("h2", {}, tr("Document by document")), cards,
    el("p", { class: "muted" }, tr("These are suggestions from the documents you gave. The issuing office decides.")));
}
function matrixTable(r) {
  const STATE = { same: "Matches", format: "Written differently", differs: "Differs", single: "Only on one", none: "Not found" };
  return el("div", { class: "matrix", tabindex: "0", role: "region", "aria-label": tr("Every detail, side by side") }, el("table", {},
    el("thead", {}, el("tr", {}, el("th", {}, tr("Detail")), r.documents_read.map(d => el("th", {}, nice(d.type))), el("th", {}, tr("Result")))),
    el("tbody", {}, r.matrix.map(m => el("tr", { class: m.state }, el("th", {}, nice(m.field)),
      r.documents_read.map(d => el("td", {}, m.cells[d.id] || "-")), el("td", {}, tr(STATE[m.state])))))));
}
function goalPicker(docs) {
  const select = el("select", { id: "goal", onchange: act(async () => { goal = select.value; report = null; await citizen(); }) },
    el("option", { value: "check" }, tr("Check that my documents agree")), el("option", { value: "passport" }, tr("Get ready for a passport application")));
  select.value = goal;
  const enough = docs.filter(d => !d.needs_review).length >= (goal === "check" ? 2 : 1);
  return el("div", {}, field(tr("What do you want to do?"), select),
    enough ? el("button", { class: "alt", id: "checkall", onclick: act(async () => { report = await analyze(); await citizen(); }) }, tr("Check all documents together"))
      : el("p", { class: "muted" }, tr("Add at least one more document to compare.")));
}
function docsView(docs) {
  const type = el("select", { id: "type" }, el("option", { value: "" }, t("auto")), ["aadhaar", "pan", "passport", "marksheet", "epfo", "voter", "dl", "birth", "bank", "community"].map(v => el("option", { value: v }, nice(v))));
  const file = el("input", { id: "file", type: "file", accept: ".pdf,.png,.jpg,.jpeg,.xml", multiple: "" });
  const locker = el("div", {}, el("p", { class: "muted" }, t("dlFile")));
  api("/api/v1/digilocker/status").then(s => { if (s.enabled) locker.append(el("button", { class: "alt", id: "dlgo", onclick: act(async () => {
    location.assign((await api("/api/v1/digilocker/start", { method: "POST" })).url); }) }, t("dlImport"))); }).catch(() => {});
  const chosen = el("span", { class: "chosen", "aria-live": "polite" }, tr("No file chosen"));
  const showName = () => { chosen.textContent = [...file.files].map(f => f.name).join(", ") || tr("No file chosen"); };
  file.className = "vh"; file.addEventListener("change", showName);
  const drop = el("div", { class: "drop" }, el("p", {}, tr("Drop your files here, or choose them")), field(t("scan"), file),
    el("label", { for: "file", class: "pick" }, tr("Choose file")), chosen);
  drop.addEventListener("dragover", e => { e.preventDefault(); drop.classList.add("over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("over"));
  drop.addEventListener("drop", e => { e.preventDefault(); drop.classList.remove("over"); if (e.dataTransfer.files.length) { file.files = e.dataTransfer.files; showName(); } });
  const main_ = sheet(el("h2", {}, t("tabDocs")), el("p", {}, t("notKept")),
    el("div", { class: "pair" }, el("div", {}, field(t("docType"), type)), drop),
    el("button", { id: "upload", onclick: act(async () => {
      const files = [...file.files];
      if (!files.length) return say(tr("Choose a file"));
      say(tr("Reading..."));
      const rows = files.map(f => el("li", { class: "waiting" }, el("span", {}, f.name), el("em", {}, tr("Waiting"))));
      document.getElementById("progress").replaceChildren(...rows);
      const mark = (f, cls, text) => { const li = rows[files.indexOf(f)]; li.className = cls; li.lastChild.textContent = text; };
      const failed = [], queue = [...files];
      const worker = async () => { for (let f; (f = queue.shift());) {
        const body = new FormData(); body.append("file", f); body.append("doc_type", files.length === 1 ? type.value : "");
        mark(f, "reading", tr("Reading..."));
        try { await api("/api/v1/documents", { method: "POST", body }); mark(f, "read", tr("Done")); }
        catch (x) { failed.push(`${f.name}: ${tr(x.message)}`); mark(f, "failed", tr("Failed")); }
      } };
      await Promise.all([worker(), worker(), worker()]);      // three files at a time
      uploadErrors = failed; report = null; picked = {};
      const now = await api("/api/v1/documents");
      if (files.length > 1 && now.filter(d => !d.needs_review).length > 1) report = await analyze();
      await citizen(); say(failed.length ? failed[0] : t("notKept"));
    }) }, t("upload")),
    el("ul", { id: "progress", class: "progress", "aria-live": "polite" }),
    uploadErrors.map(e => el("p", { class: "verdict HIGH" }, e)),
    docs.length ? goalPicker(docs) : null,
    locker, docs.length ? docTable(docs, async d => { await api("/api/v1/documents/" + d.id, { method: "DELETE" }); report = null; picked = {}; await citizen();  }, async d => { editing = d.id; await citizen(); document.getElementById("editform").scrollIntoView(); }) : el("p", { class: "empty" }, tr("No documents yet. Add at least two to compare them.")));
  const edit = docs.find(d => d.id === editing);
  return el("div", {}, main_, edit && sheet(editView(edit)), report && sheet(reportView(report)));
}
function diffView(conflicts) {
  return el("div", {}, sheet(el("h2", {}, t("tabDiff")), el("button", { id: "compare", onclick: act(async () => {
    const r = await api("/api/v1/compare", { method: "POST" }); await citizen(); say(tr("{0} mismatch(es) found", r.conflicts.length));
  }) }, t("compare")), conflicts.length ? null : el("p", { class: "empty" }, tr("No mismatches shown yet. Add two documents, then compare."))), conflicts.map(c => conflictCard(c, draftForm(c))));
}
function planView(docs) {
  const usable = docs.filter(d => !d.needs_review), out = el("div", { id: "planout" });
  const pick = Object.fromEntries(["full_name", "father_name", "dob"].map(k => {
    const values = [...new Set(usable.map(d => d.fields[k]).filter(Boolean))];
    const sel = el("select", { id: "want_" + k }, values.map(v => el("option", { value: v }, v)));
    const ref = usable.find(d => d.type === "marksheet")?.fields[k]; if (ref) sel.value = ref;
    return [k, sel];
  }));
  return sheet(el("h2", {}, t("tabPlan")), el("p", {}, t("planHelp")),
    el("div", { class: "pair" }, Object.entries(pick).map(([k, s]) => el("div", {}, field(t(k), s)))),
    el("button", { id: "makeplan", onclick: act(async () => {
      const r = await api("/api/v1/plan", { json: Object.fromEntries(Object.entries(pick).map(([k, s]) => [k, s.value])) });
      if (!r.steps.length) return out.replaceChildren(el("p", { class: "verdict SAME" }, t("nothing")));
      const list = el("ol", { class: "plan" }, r.steps.map(step => el("li", {}, el("h3", {}, nice(step.document)),
        step.changes.map(c => slip(tr("{0} now", t(c.field)), c.from, tr("Should be"), c.to)),
        el("h3", {}, t("steps")), en("ol", {}, step.todo.map(x => el("li", {}, x))), el("p", {}, t("carry") + ": ", en("span", {}, step.carry.join("; "))),
        el("h3", {}, t("fill")), el("table", { class: "fill" }, Object.entries(step.values).map(([k, v]) => el("tr", {}, el("th", {}, t(k)), el("td", {}, v),
          el("td", {}, el("button", { class: "alt", onclick: act(async () => { await navigator.clipboard.writeText(v); say(t("copy") + ": " + v); }) }, t("copy")))))),
        el("p", {}, el("a", { href: step.portal.url, target: "_blank", rel: "noopener" }, step.portal.title)), el("p", { class: "muted" }, t("fillNote")),
        step.rules.map(x => [en("p", {}, x.text), en("p", { class: "muted" }, x.source ? el("a", { href: x.source, target: "_blank", rel: "noopener" }, x.title) : x.title, ` (${x.source_type})`)]))));
      out.replaceChildren(list, el("button", { onclick: () => window.print() }, t("print")), listenButton(() => list));
    }) }, t("makePlan")), out);
}
let pending = null;     // a question sent from the report
let talk = [];     // this visit's questions and answers; not stored anywhere
function askView() {
  const q = el("input", { id: "q", maxlength: "500", placeholder: tr("How do I expand initials in my Aadhaar name?"), "aria-label": t("question"), autocomplete: "off" });
  const log = el("div", { id: "chat", "aria-live": "polite" }, talk);
  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  const vlang = el("select", { id: "vlang", "aria-label": tr("Speech language") }, [["en-IN", "English"], ["ta-IN", "தமிழ்"], ["hi-IN", "हिन्दी"], ["te-IN", "తెలుగు"], ["kn-IN", "ಕನ್ನಡ"], ["bn-IN", "বাংলা"]].map(([v, n]) => el("option", { value: v }, n)));
  vlang.value = ["en-IN", "ta-IN", "hi-IN"][LANG];
  const voice = Speech ? el("div", { class: "voice" }, vlang, el("button", { class: "alt", id: "mic", type: "button", onclick: () => {
    const rec = new Speech(); rec.lang = vlang.value;
    rec.onresult = e => { q.value = e.results[0][0].transcript; document.getElementById("ask").click(); };
    rec.onerror = () => say(tr("Could not hear you. Allow the microphone, or type instead"));
    rec.start();
  } }, t("speak")), el("p", { class: "muted" }, t("micNote"))) : null;
  const run = act(async () => {
    const question = q.value.trim();
    if (!question) return say(tr("Type a question"));
    const [a, law] = await Promise.all([api("/api/v1/assistant", { json: { question } }), api("/api/v1/law", { json: { question } })]);
    const text = en("p", {}, a.guidance);
    const reply = el("div", { class: "bubble bot" }, text,
      a.citations.map(c => el("p", { class: "muted" }, tr("Source:") + " ", en("span", {}, c.source ? el("a", { href: c.source, target: "_blank", rel: "noopener" }, c.title) : c.title, ` (${c.source_type}) `), tr("checked {0}", c.checked))),
      listenButton(() => text), law.answered ? lawAnswer(law) : null);
    talk = [...talk, el("div", { class: "bubble me" }, question), reply].slice(-12);
    log.replaceChildren(...talk); q.value = ""; reply.scrollIntoView({ block: "start" });
  });
  const ideas = ["How do I correct my name in PAN?", "Which proof is accepted for date of birth in a passport?", "How do I register a marriage under the Special Marriage Act?"];
  if (pending) { q.value = pending; pending = null; setTimeout(() => document.getElementById("ask")?.click()); }
  return sheet(el("h2", {}, t("tabAsk")), el("div", { class: "ideas" }, ideas.map(x => el("button", { type: "button", class: "chip", onclick: () => { q.value = x; document.getElementById("ask").click(); } }, en("span", {}, x)))),
    log, el("form", { class: "composer", onsubmit: run }, q, el("button", { id: "ask" }, t("ask"))), voice);
}
function lawAnswer(r) {
  return el("div", { class: "law" }, el("h3", {}, tr("From the Acts")),
    r.answer ? [el("p", { class: "muted" }, tr("Written by an AI model on this computer from the sections below. Check them.")), en("p", {}, r.answer)]
      : [el("p", { class: "muted" }, tr("Closest sentences, picked by the AI and copied from the Acts. Check that they fit your case.")),
        r.key.map(k => en("blockquote", {}, k.sentence, el("cite", {}, `${k.act}, section ${k.section}`)))],
    r.sections.map(s => el("details", {}, el("summary", {}, en("span", {}, `${s.act}, section ${s.section}: ${s.title}`)),
      en("p", {}, s.text), el("p", { class: "muted" }, tr("Source:") + " ", el("a", { href: s.source, target: "_blank", rel: "noopener" }, tr(s.added_by_user ? "added by the administrator" : "third-party copy of the Act"))))),
    el("p", { class: "muted" }, tr("These copies are not checked line by line against India Code. This is not legal advice.")));
}
async function aiView() {
  const m = await api("/api/v1/models"), pc = x => Math.round(x * 100) + "%";
  const meter = (label, value) => { const bar = el("meter", { min: "0", max: "1", value: String(value), "aria-label": label });
    return el("div", { class: "meter" }, el("span", {}, label), bar, el("b", {}, pc(value))); };
  const part = (title, how, ...kids) => el("article", {}, el("h3", {}, tr(title)), en("p", {}, how), ...kids);
  const d = m.documents, l = m.law;
  return sheet(el("h2", {}, t("tabAI")), el("p", {}, tr("What runs in this app, and how well each part did when measured.")),
    el("div", { class: "models" },
      part("Reading the image", "Tesseract OCR turns the scan into text. It is an existing open-source engine, not trained by this project."),
      d && part("Knowing the document", "Letter-pattern features and logistic regression, trained on generated pages.",
        meter(tr("Trained model"), d.type_accuracy.used), meter(tr("Fixed rules only"), d.type_accuracy.rules)),
      d && part("Picking out details", "A classifier labels each line: name, parent, date of birth, address. It fills only what the rules miss, and says so.",
        ...Object.entries(d.fields).flatMap(([f, v]) => [meter(nice(f) + ": " + tr("with AI"), v.rules_and_model.correct), meter(nice(f) + ": " + tr("rules only"), v.rules.correct)])),
      l && part("Searching the Acts", `A neural encoder trained for ${l.sections} sections, combined with keyword search. Right section in the top three:`,
        meter(tr("Trained model"), l.test.combined.top3), meter(tr("Keyword search only"), l.test.bm25.top3)),
      part("Understanding the words", "Natural language processing: word stemming and letter patterns for search, name matching across spellings and scripts, and line labelling in documents."),
      part("Vector database", m.vectors === "qdrant" ? "The section vectors are stored and searched in Qdrant."
        : "Qdrant is not connected, so the same vectors are searched in memory. Set QDRANT_URL to use Qdrant."),
      part("Writing the answer", m.writer ? `A local language model (${m.writer}) words the answer. Answers not supported by the sections are dropped.`
        : "No language model is set up, so the closest sentences are quoted from the Acts. An Ollama model can be switched on."),
      part("Comparing names", "A trained model and spelling rules tell initials, word order and Indian spelling variants apart from different names.")),
    el("p", { class: "verdict MEDIUM" }, tr("These results come from generated documents and AI-written questions, not real ones. Expect lower results in real use.")));
}
function reviewView(cases) {
  return sheet(el("h2", {}, t("tabReview")), cases.map(c => el("p", {}, `${nice(c.status)}: ${c.resolution_notes || tr("Awaiting decision")}`)),
    el("button", { id: "submit", onclick: act(async () => { await api("/api/v1/cases", { method: "POST" }); await citizen(); say(tr("Submitted")); }) }, t("submit")));
}
async function dataView() {
  const [rows, me] = await Promise.all([api("/api/v1/me/activity"), api("/api/me")]);
  const confirm = el("input", { id: "confirm", type: "email", autocomplete: "off" });
  return el("div", {}, sheet(el("h2", {}, t("activity")), el("table", {}, rows.map(r => el("tr", {},
      el("td", {}, new Date(r.at).toLocaleString()), el("td", {}, nice(r.action)), el("td", {}, r.by_you ? tr("You") : tr("Officer"))))),
      el("button", { class: "alt", id: "export", onclick: act(async () => {
        const url = URL.createObjectURL(await api("/api/v1/me/export", { blob: true }));
        el("a", { href: url, download: "convelina-my-data.json" }).click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
      }) }, t("download")), twoStepPanel(me.two_step)),
    sheet(el("h2", {}, t("erase")), el("p", {}, t("eraseHelp")), field(`${t("email")}: ${me.email}`, confirm),
      el("button", { class: "danger", id: "erase", onclick: act(async () => {
        await api("/api/v1/me/erase", { json: { confirm: confirm.value } }); forget(); say(tr("Deleted"));
      }) }, t("erase"))));
}

async function officer(user) {
  const cases = await api("/api/v1/cases"), detail = el("div", {});
  async function open(id) {
    const d = await api("/api/v1/cases/" + id), notes = el("textarea", { id: "notes", rows: "3" });
    detail.replaceChildren(el("section", { class: "sheet" }, el("h2", {}, tr("Case {0}", id.slice(0, 8))), d.documents.length ? docTable(d.documents) : el("p", {}, tr("The owner has since deleted these documents.")), d.conflicts.map(c => conflictCard(c)),
      d.drafts.map(x => el("button", { class: "alt", onclick: act(() => download(x.id)) }, tr("Draft: {0}", nice(x.template_type)))),
      d.case.status === "in_review" ? [field(tr("Decision note"), notes), ["approved", "needs_info", "rejected"].map(s => el("button", { class: s, onclick: act(async () => {
        await api(`/api/v1/cases/${id}/decide`, { json: { status: s, notes: notes.value } }); await officer(user); say(tr("Decision recorded"));
      }) }, tr({ approved: "Approve", rejected: "Reject", needs_info: "Ask for more information" }[s])))] : el("p", {}, tr("Decision: {0}", nice(d.case.status)))));
  }
  main.replaceChildren(el("section", { class: "sheet" }, el("h2", {}, tr("Review queue")), cases.length ? cases.map(c => el("p", { class: "case" }, `${c.id.slice(0, 8)} - ${nice(c.status)} - ${tr("{0} priority", nice(c.priority))} `,
    c.assigned_officer ? el("button", { class: "alt open", onclick: act(() => open(c.id)) }, tr("View")) : c.status === "open" && el("button", { class: "claim", onclick: act(async () => { await api(`/api/v1/cases/${c.id}/claim`, { method: "POST" }); await officer(user); }) }, tr("Claim")))) : el("p", {}, tr("No cases."))),
    detail, auditPanel(), sheet(twoStepPanel(user.two_step)), sealChecker());
}
function auditPanel() {
  const out = el("p", {});
  return el("section", { class: "sheet" }, el("h2", {}, tr("Audit ledger")), el("button", { class: "alt", id: "audit", onclick: act(async () => {
    const r = await api("/api/v1/audit/verify");
    out.textContent = r.broken_at ? tr("TAMPERING detected at entry {0}", r.broken_at) : tr("Chain intact: {0} entries. Head {1}", r.entries, r.head);
  }) }, tr("Verify chain")),
    el("button", { class: "alt", id: "cp", onclick: act(async () => {
      const r = await api("/api/v1/audit/checkpoint", { method: "POST" });
      out.textContent = r.length ? r.map(w => tr(w.stored ? "{0}: checkpoint stored" : "{0}: not reachable", w.witness)).join("; ") : tr("No witness is set up");
    }) }, tr("Send checkpoint")),
    el("button", { class: "alt", id: "cw", onclick: act(async () => {
      const r = await api("/api/v1/audit/witnesses");
      out.textContent = r.length ? r.map(w => !w.reachable ? tr("{0}: not reachable", w.witness) : w.mismatches.length ? tr("TAMPERING: {0} disagrees at entry {1}", w.witness, w.mismatches.join(", ")) : tr("{0}: {1} checkpoint(s) match", w.witness, w.checked)).join("; ") : tr("No witness is set up");
    }) }, tr("Compare with witnesses")), out);
}
function admin(user) {
  const email = el("input", { id: "uemail", type: "email" }), role = el("select", { id: "urole" }, ["officer", "citizen", "admin"].map(r => el("option", { value: r }, tr(r))));
  main.replaceChildren(el("section", { class: "sheet" }, el("h2", {}, tr("Roles")), field(tr("User email"), email), field(tr("Role"), role),
    el("button", { onclick: act(async () => { await api("/api/v1/admin/role", { json: { email: email.value, role: role.value } }); say(tr("Role updated")); }) }, tr("Save")),
    el("button", { class: "alt", onclick: act(async () => say(tr("New signing key {0}", (await api("/api/v1/admin/rotate-key", { method: "POST" })).key_id))) }, tr("Rotate signing key"))), auditPanel(), sheet(twoStepPanel(user.two_step)));
}
let installPrompt = null;
function installHelp() {
  if (matchMedia("(display-mode: standalone)").matches || navigator.standalone) return "";
  if (installPrompt) return el("p", {}, el("button", { id: "install", class: "alt", onclick: () => { installPrompt.prompt(); installPrompt = null; document.getElementById("install").remove(); } }, tr("Install app on this device")));
  return el("p", { class: "muted" }, tr("To install on a phone, open the browser menu and choose Add to Home screen."));
}
addEventListener("beforeinstallprompt", e => { e.preventDefault(); installPrompt = e; document.getElementById("foot").lastElementChild?.replaceWith(installHelp()); });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => { /* needs HTTPS or localhost */ });
function chrome(user) {
  document.documentElement.lang = ["en", "ta", "hi"][LANG];
  const lang = el("select", { id: "lang", "aria-label": tr("Language") }, ["English", "தமிழ்", "हिन्दी"].map((n, i) => el("option", { value: String(i) }, n)));
  lang.value = String(LANG);
  lang.addEventListener("change", () => { LANG = UILANG = Number(lang.value); try { localStorage.setItem("lang", lang.value); } catch { /* storage blocked */ } start(); });
  document.getElementById("tools").replaceChildren(lang,
    el("button", { id: "big", onclick: () => document.documentElement.classList.toggle("big") }, t("large")),
    ...(user ? [el("span", { class: "who" }, user.email), el("button", { id: "out", onclick: logout }, t("signout"))] : []));
  document.getElementById("foot").replaceChildren(el("p", { class: "muted" }, t("foot")), el("p", {}, el("a", { href: "/static/verify.html" }, t("field"))), installHelp());
}
const start = act(async () => {
  const back = location.hash.match(/^#digilocker-(ok-(\d+)|failed)$/);
  if (back) { history.replaceState(null, "", "/"); say(back[2] ? tr("{0} document(s) imported from DigiLocker", back[2]) : tr("DigiLocker import did not finish")); }
  if (!token) { tab = "Docs"; chrome(); return login(); }
  restartIdle();
  let u;
  try { u = await api("/api/me"); }
  catch (x) { if (!x.second) throw x; chrome(); return secondStep(x.enabled); }
  chrome(u);
  await ({ citizen, officer, admin }[u.role])(u);
});
start();
