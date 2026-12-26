"use strict";
const $ = id => document.getElementById(id);
let keys = [];
const canon = v => Array.isArray(v) ? "[" + v.map(canon).join(",") + "]" : v && typeof v === "object"
  ? "{" + Object.keys(v).sort().map(k => JSON.stringify(k) + ":" + canon(v[k])).join(",") + "}" : JSON.stringify(v);
const bytes = b64 => Uint8Array.from(atob(b64), c => c.charCodeAt(0));

async function loadKeys() {
  let fresh = false;
  try { const r = await fetch("/api/v1/keys"); if (r.ok) { keys = await r.json(); fresh = true; localStorage.setItem("keys", JSON.stringify(keys)); } } catch { /* offline */ }
  if (!fresh) { try { keys = JSON.parse(localStorage.getItem("keys")) || []; } catch { keys = []; } }
  $("state").textContent = keys.length ? tr(fresh ? "Online: {0} signing key(s) ready" : "Offline: {0} signing key(s) ready", keys.length) : tr("No keys yet. Open this page once while online.");
}
async function check() {
  const out = $("result"); out.className = "verdict HIGH";
  try {
    const o = JSON.parse($("qrt").value);
    const key = keys.find(k => k.key_id === o.p.key_id);
    if (!key) { out.textContent = tr("Unknown signing key. Go online to refresh the keys."); return; }
    const pub = await crypto.subtle.importKey("spki", bytes(key.public_key_pem.replace(/-----[^-]+-----|\s/g, "")), { name: "Ed25519" }, false, ["verify"]);
    if (!await crypto.subtle.verify({ name: "Ed25519" }, pub, bytes(o.s), new TextEncoder().encode(canon(o.p)))) { out.textContent = tr("Seal is NOT valid. The details were changed or forged."); return; }
    out.className = "verdict SAME";
    out.replaceChildren(...[[tr("Seal is valid"), ""], ...Object.entries(o.p)].map(([k, v]) => { const p = document.createElement("p"); p.textContent = v === "" ? k : `${k.replace(/_/g, " ")}: ${v}`; return p; }));
  } catch (e) {
    out.textContent = e.name === "NotSupportedError" ? tr("This browser cannot check Ed25519 seals. Update it.") : tr("That is not a CONVELINA QR text.");
  }
}
async function scan() {
  const video = $("cam"), detector = new BarcodeDetector({ formats: ["qr_code"] });
  const stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } });
  video.srcObject = stream; video.hidden = false; await video.play();
  const look = async () => {
    const found = await detector.detect(video).catch(() => []);
    if (found.length) { $("qrt").value = found[0].rawValue; stream.getTracks().forEach(t => t.stop()); video.hidden = true; return check(); }
    requestAnimationFrame(look);
  };
  look();
}
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/static/sw.js");
if ("BarcodeDetector" in window) $("scan").hidden = false;
$("scan").addEventListener("click", () => scan().catch(() => { $("state").textContent = tr("The camera could not be opened. Paste the text instead."); }));
$("check").addEventListener("click", check);
loadKeys();
// show the page in the language chosen on the main page
document.documentElement.lang = ["en", "ta", "hi"][UILANG] || "en";
for (const n of document.querySelectorAll("title, .brand, main p, main label, main button")) {
  const key = n.textContent.trim();
  if (key && PHRASES[key]) n.textContent = tr(key);
}
