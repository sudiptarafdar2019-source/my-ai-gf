"""The web app and the small API for n8n."""
import hashlib, hmac, re, secrets, ssl, time
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
from aiohttp import web
from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from cryptography.x509.oid import NameOID
from .config import ROOT, Settings, clock
from .heart import STAGES

DAY = 86400
PUBLIC = {"/": "index.html", "/app.js": "app.js", "/style.css": "style.css", "/sw.js": "sw.js", "/manifest.json": "manifest.json", "/icon.png": "icon.png"}
SAFE = {"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache",
        "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'"}


class Web:
    def __init__(self, engine, hub):
        self.e, self.hub, self.store = engine, hub, engine.store
        self.fails, self.started = {}, time.time()
        if not self.store.get("app_secret"):
            self.store.set("app_secret", secrets.token_hex(32))
        app = self.app = web.Application(middlewares=[self.guard], client_max_size=64 * 1024)
        for path in PUBLIC:
            app.router.add_get(path, self.page)
        app.router.add_get("/health", self.health)
        app.router.add_post("/login", self.login)
        app.router.add_post("/api/logout", self.logout)
        app.router.add_get("/api/chat", self.chat)
        app.router.add_post("/api/send", self.send)
        app.router.add_get("/api/feelings", self.feelings)
        app.router.add_get("/api/push", self.push_key)
        app.router.add_post("/api/push", self.push_add)
        app.router.add_get(r"/api/voice/{name:\d+\.ogg}", self.voice)
        app.router.add_get("/n8n/status", self.status)
        app.router.add_post("/n8n/event", self.event)

    # ---- who may come in
    def sign(self, until):
        key = (self.store.get("app_secret") + Settings.app_password).encode()     # a new password signs every device out
        return hmac.new(key, str(until).encode(), hashlib.sha256).hexdigest()

    def signed_in(self, r):
        until, _, sig = r.cookies.get("tara", "").partition(".")
        return bool(Settings.app_password) and until.isdigit() and int(until) > time.time() and hmac.compare_digest(sig.encode(), self.sign(until).encode())

    @web.middleware
    async def guard(self, r, handler):
        if r.path.startswith("/api/") and not self.signed_in(r):
            return web.json_response({"error": "sign in"}, status=401)
        if r.path.startswith("/n8n/") and not (Settings.api_token and hmac.compare_digest(r.headers.get("X-Tara-Token", "").encode(), Settings.api_token.encode())):
            return web.json_response({"error": "wrong or missing X-Tara-Token"}, status=401)
        res = await handler(r)
        res.headers.update(SAFE)
        return res

    async def body(self, r):
        """JSON only, so another website can't post here with a plain form."""
        try:
            d = await r.json() if r.content_type == "application/json" else None
        except ValueError:
            d = None
        if not isinstance(d, dict):
            raise web.HTTPBadRequest(text="send JSON")
        return d

    async def login(self, r):
        now, ip = time.time(), (r.headers.get("X-Forwarded-For", "").split(",")[-1].strip() if not r.secure else "") or r.remote
        recent = [t for t in self.fails.get(ip, []) if now - t < 600]
        if len(recent) >= 6:
            return web.json_response({"error": "Too many tries. Wait ten minutes."}, status=429)
        given = str((await self.body(r)).get("password", ""))
        if not Settings.app_password or not hmac.compare_digest(given.encode(), Settings.app_password.encode()):
            if len(self.fails) > 5000:
                self.fails.clear()
            self.fails[ip] = recent + [now]
            return web.json_response({"error": "That password isn't right."}, status=403)
        self.fails.pop(ip, None)
        until = int(now + 90 * DAY)
        res = web.json_response({"ok": True})
        res.set_cookie("tara", f"{until}.{self.sign(until)}", max_age=90 * DAY, httponly=True, secure=True, samesite="Strict")
        return res

    async def logout(self, r):
        res = web.json_response({"ok": True})
        res.del_cookie("tara")
        return res

    # ---- the app
    async def page(self, r):
        return web.FileResponse(ROOT / "web" / PUBLIC[r.path])

    async def health(self, r):
        stuck = not self.e.heart.s["paused"] and time.time() - max(self.started, self.e.t["last_tick"]) > 900
        return web.json_response({"ok": not stuck, "version": Settings.version, "database": self.store.version()}, status=503 if stuck else 200)

    async def chat(self, r):
        try:
            after = int(r.query.get("after", 0))
        except ValueError:
            after = 0
        if r.query.get("watching") == "1":
            self.hub.watched_at = time.time()
        rows = self.store.q("SELECT id,ts,who,text,kind,media FROM messages WHERE id>? ORDER BY id DESC LIMIT 300", after)[::-1]
        for m in rows:
            if m["who"] == "him" and m["kind"] == "photo":
                m["text"] = "📷 " + re.sub(r"^\[he sent a photo:.*?\]\s*", "", m["text"])
        seen = self.store.q("SELECT MAX(id) i FROM messages WHERE who='him' AND seen=1")[0]["i"] or 0
        notices, self.hub.notices = self.hub.notices, []
        return web.json_response({"messages": rows, "seen": seen, "last": self.store.q("SELECT MAX(id) i FROM messages")[0]["i"] or 0,
                                  "state": self.hub.state, "last_seen": self.store.get("last_seen"), "paused": self.e.heart.s["paused"], "notices": notices})

    async def send(self, r):
        text = str((await self.body(r)).get("text", "")).strip()[:4000]
        if not text:
            raise web.HTTPBadRequest(text="empty")
        self.hub.asked_on_web = True
        try:
            await self.e.hear(text)
        finally:
            self.hub.asked_on_web = False
        return web.json_response({"ok": True})

    async def feelings(self, r):
        s = self.e.heart.s
        return web.json_response({"stage": STAGES[s["stage"]], "days": int(self.e.heart.days()),
                                  "now": {k: round(s[k]) for k in ("trust", "comfort", "attraction", "respect", "hurt")}})

    async def push_key(self, r):
        return web.json_response({"key": self.hub.push.public()})

    async def push_add(self, r):
        sub = await self.body(r)
        keys = sub.get("keys")
        if not str(sub.get("endpoint", "")).startswith("https://") or not isinstance(keys, dict) or not {"p256dh", "auth"} <= set(keys):
            raise web.HTTPBadRequest(text="not a subscription")
        self.hub.push.add({"endpoint": sub["endpoint"], "keys": {k: str(keys[k]) for k in ("p256dh", "auth")}})
        return web.json_response({"ok": True})

    async def voice(self, r):
        f = Settings.data / "voice" / r.match_info["name"]
        if not f.is_file():
            raise web.HTTPNotFound()
        return web.FileResponse(f, headers={"Content-Type": "audio/ogg"})

    # ---- n8n
    async def status(self, r):
        s = self.e.heart.s
        last = self.store.q("SELECT who,ts FROM messages ORDER BY id DESC LIMIT 1")
        return web.json_response({"stage": STAGES[s["stage"]], "paused": s["paused"], "ai_cost_usd": round(self.store.get("cost", 0), 3),
                                  "problem": self.e.last_error or None, "last_message_by": last[0]["who"] if last else None,
                                  "last_message_at": clock.dt(last[0]["ts"]).isoformat() if last else None})

    async def event(self, r):
        text = " ".join(str((await self.body(r)).get("text", "")).split())[:300]
        if not text:
            raise web.HTTPBadRequest(text="text is empty")
        self.store.x("INSERT INTO events(ts,text) VALUES(?,?)", clock.now(), text)
        return web.json_response({"ok": True})


def make_cert():
    """A private certificate for https://IP:8443, used when there is no public https address."""
    crt, key = Settings.data / "https.crt", Settings.data / "https.key"
    if not (crt.exists() and key.exists()):
        host = re.sub(r"^https?://|[:/].*$", "", Settings.public_url) or "localhost"
        name = x509.IPAddress(ip_address(host)) if re.fullmatch(r"[\d.]+", host) else x509.DNSName(host)
        k, me, now = ec.generate_private_key(ec.SECP256R1()), x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Tara")]), datetime.now(timezone.utc)
        c = (x509.CertificateBuilder().subject_name(me).issuer_name(me).public_key(k.public_key()).serial_number(x509.random_serial_number())
             .not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=820))
             .add_extension(x509.SubjectAlternativeName([name]), False).sign(k, hashes.SHA256()))
        key.touch(0o600)
        key.write_bytes(k.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
        crt.write_bytes(c.public_bytes(Encoding.PEM))
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(crt, key)
    return ctx


async def serve(engine, hub, port=8080, tls_port=8443):
    runner = web.AppRunner(Web(engine, hub).app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", port).start()
    await web.TCPSite(runner, "0.0.0.0", tls_port, ssl_context=make_cert()).start()
    return runner
