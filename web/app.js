"use strict";
const $ = id => document.getElementById(id);
let last = 0, seen = 0, lastDay = "", lastWho = "", timer, paused = false, busy = false;

async function api(path, data) {
  const r = await fetch(path, data ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) } : {});
  if (r.status === 401) { show(false); throw new Error("signed out"); }
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.error || "Something went wrong.");
  return d;
}

function show(signedIn) {
  $("login").hidden = signedIn;
  $("chat").hidden = !signedIn;
  clearTimeout(timer);
  if (signedIn) { reset(); poll(); offerAlerts(); }
}

function reset() { last = seen = 0; lastDay = lastWho = ""; $("list").replaceChildren(); }

const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text) e.textContent = text; return e; };
const clock = ts => new Date(ts * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
function dayName(ts) {
  const d = new Date(ts * 1000), days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 864e5);
  return days === 0 ? "Today" : days === 1 ? "Yesterday" : d.toLocaleDateString([], { weekday: "short", day: "numeric", month: "short" });
}

function add(m) {
  const day = dayName(m.ts);
  if (day !== lastDay) { $("list").append(el("div", "day", day)); lastDay = day; lastWho = ""; }
  const b = el("div", `msg ${m.who}${m.who !== lastWho ? " turn" : ""}`);
  lastWho = m.who;
  if (m.media && m.kind === "photo") {
    const p = el("img"), list = $("list"); p.alt = "Photo from Tara (AI-made)"; p.src = "/api/photo/" + m.media;
    p.onload = () => { if (list.scrollHeight - list.scrollTop - list.clientHeight < p.height + 150) list.scrollTop = list.scrollHeight; };
    b.append(p);
  }
  else if (m.media) { const a = el("audio"); a.controls = true; a.preload = "none"; a.src = "/api/voice/" + m.media; b.append(a); }
  else m.text.split(/(https?:\/\/[^\s<>"')\]]+)/).forEach((part, i) => {
    if (i % 2 === 0) return b.append(part);
    const a = el("a", "", part.replace(/^https?:\/\/(www\.)?/, "").slice(0, 45)); a.href = part; a.target = "_blank"; a.rel = "noopener noreferrer"; b.append(a);
  });
  const t = el("time", "", clock(m.ts));
  if (m.who === "him") { const tick = el("i", "", "✓✓"); tick.dataset.id = m.id; t.append(tick); }
  b.append(t);
  $("list").append(b);
}

function ticks() {
  for (const t of document.querySelectorAll("i[data-id]:not(.seen)")) if (+t.dataset.id <= seen) { t.className = "seen"; t.title = "Seen"; }
}

async function poll() {
  clearTimeout(timer);
  if (busy) return;
  busy = true;
  try {
    const open = document.visibilityState === "visible";
    const d = await api(`/api/chat?after=${last}&watching=${open ? 1 : 0}`);
    if (d.last < last) { reset(); busy = false; return poll(); }          // something was forgotten
    const list = $("list"), atEnd = list.scrollHeight - list.scrollTop - list.clientHeight < 120;
    if (d.messages.length) {
      document.querySelector(".note")?.remove();
      d.messages.forEach(add);
      last = d.messages.at(-1).id;
    } else if (!last && !document.querySelector(".note")) {
      const n = el("div", "note", "“Agar ye kitaab achhi lagi toh batana. Buri lagi toh bhi. – T”");
      n.append(el("small", "", "You found this note inside a second-hand book. Write to her."));
      list.append(n);
    }
    d.notices.forEach(t => list.append(el("div", "notice", t)));
    seen = d.seen; ticks();
    paused = d.paused; $("pause").textContent = paused ? "Wake Tara up again" : "Pause Tara";
    $("state").textContent = paused ? "paused" : { typing: "typing…", recording: "recording…", online: "online" }[d.state]
      || [d.doing, d.last_seen && `last seen ${dayName(d.last_seen).toLowerCase()} ${clock(d.last_seen)}`].filter(Boolean).join(" · ");
    $("problem").hidden = !d.problem; $("problem").textContent = d.problem ? "Tara can't answer right now. " + d.problem : "";
    if (atEnd || d.notices.length) list.scrollTop = list.scrollHeight;
  } catch (e) {
    if (e.message !== "signed out") $("state").textContent = "no connection";
  }
  busy = false;
  if (!$("chat").hidden && document.visibilityState === "visible") timer = setTimeout(poll, 2000);
}
document.addEventListener("visibilitychange", () => { if (!$("chat").hidden && document.visibilityState === "visible") poll(); });

$("login").firstElementChild.onsubmit = async e => {
  e.preventDefault();
  $("login-error").textContent = "";
  try { await api("/login", { password: $("password").value }); $("password").value = ""; show(true); }
  catch (err) { $("login-error").textContent = err.message; }
};

async function send(text) {
  try { await api("/api/send", { text }); return true; }
  catch (e) { $("list").append(el("div", "notice", "Not sent. Check your connection and try again.")); return false; }
  finally { $("list").scrollTop = $("list").scrollHeight; poll(); }
}
$("compose").onsubmit = async e => {
  e.preventDefault();
  const box = $("text"), text = box.value.trim();
  if (!text) return;
  box.value = ""; grow(); box.focus();
  if (!await send(text)) { box.value = text; grow(); }
};
const grow = () => { const t = $("text"); t.style.height = "auto"; t.style.height = t.scrollHeight + 2 + "px"; };
$("text").oninput = grow;
$("text").onkeydown = e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && matchMedia("(hover: hover)").matches) { e.preventDefault(); $("compose").requestSubmit(); } };

$("who").onclick = () => { $("feelings").hidden = true; $("show-feelings").hidden = false; $("about").showModal(); };
$("close").onclick = () => $("about").close();
$("pause").onclick = async () => { $("about").close(); await send(paused ? "/resume" : "/pause"); };
$("logout").onclick = async () => { await api("/api/logout", {}); $("about").close(); show(false); };
$("show-feelings").onclick = async () => {
  const f = await api("/api/feelings"), dl = $("feelings");
  dl.replaceChildren(...[["you are", f.stage], ["days", f.days], ...Object.entries(f.now)].flatMap(([k, v]) => [el("dt", "", k), el("dd", "", String(v))]));
  dl.hidden = false; $("show-feelings").hidden = true;
};

// Notifications need a real https address; on iPhone the app must first be on the Home Screen.
async function offerAlerts() {
  if (!("serviceWorker" in navigator) || !("PushManager" in window)) return;
  try {
    const sw = await navigator.serviceWorker.register("/sw.js"), sub = await sw.pushManager.getSubscription();
    if (sub) return void await api("/api/push", sub.toJSON());
    $("alerts").hidden = Notification.permission === "denied";
    $("alerts").onclick = async () => {
      const ask = Notification.requestPermission();
      const { key } = await api("/api/push");
      if (await ask !== "granted") return;
      const raw = Uint8Array.from(atob(key.replace(/-/g, "+").replace(/_/g, "/")), c => c.charCodeAt(0));
      const ready = await navigator.serviceWorker.ready;
      await api("/api/push", (await ready.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: raw })).toJSON());
      $("alerts").hidden = true;
    };
  } catch { /* no alerts on this address */ }
}

fetch("/api/feelings").then(r => show(r.ok), () => show(true));
