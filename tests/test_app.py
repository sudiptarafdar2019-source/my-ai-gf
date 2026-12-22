"""The database upgrade, the web app, notifications and the n8n connection."""
import asyncio, base64, json, sqlite3, sys, time
from pathlib import Path
import pytest
from aiohttp.test_utils import TestClient, TestServer
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from tara.config import ROOT, Settings, clock
from tara.engine import Engine
from tara.hub import Hub
from tara.store import Store
from tara.web import Web
from test_tara import GOOD, FakeLLM, advance, chat, go, make

TOKEN = {"X-Tara-Token": "tok"}


@pytest.fixture
def site(tmp_path, monkeypatch):
    clock.frozen = None
    for k, v in dict(data=tmp_path, app_password="correct-horse", api_token="tok", n8n_webhook="", public_url="https://t.example").items():
        monkeypatch.setattr(Settings, k, v)
    async def no_weather(): return ""
    monkeypatch.setattr("tara.engine.weather", no_weather)
    store = Store(tmp_path / "tara.db"); hub = Hub(store); eng = Engine(store, FakeLLM(), hub, seed=1)
    return eng, hub, Web(eng, hub)


def use(site, f):
    async def g():
        async with TestClient(TestServer(site[2].app)) as c: return await f(c)
    return asyncio.run(g())


async def sign_in(c):
    r = await c.post("/login", json={"password": "correct-horse"}); assert r.status == 200
    return {"Cookie": "tara=" + r.cookies["tara"].value}


def test_everything_private_needs_a_password(site):
    async def f(c):
        for p in ("/api/chat", "/api/feelings", "/api/push", "/api/voice/1.ogg", "/n8n/status"): assert (await c.get(p)).status == 401
        assert (await c.post("/api/send", json={"text": "x"})).status == 401
        assert (await c.post("/n8n/event", json={"text": "x"}, headers={"X-Tara-Token": "no"})).status == 401
        assert (await c.get("/api/chat", headers={"Cookie": "tara=99999999999.é"})).status == 401
        assert (await c.get("/health")).status == 200 and (await c.get("/")).status == 200
        for _ in range(6): assert (await c.post("/login", json={"password": "guess"})).status == 403
        assert (await c.post("/login", json={"password": "correct-horse"})).status == 429
    use(site, f)


def test_no_password_set_means_nobody_gets_in(site, monkeypatch):
    monkeypatch.setattr(Settings, "app_password", ""); monkeypatch.setattr(Settings, "api_token", "")
    async def f(c):
        assert (await c.post("/login", json={"password": ""})).status == 403
        assert (await c.get("/n8n/status", headers={"X-Tara-Token": ""})).status == 401
    use(site, f)


def test_new_password_signs_devices_out(site, monkeypatch):
    async def f(c):
        h = await sign_in(c); assert (await c.get("/api/chat", headers=h)).status == 200
        monkeypatch.setattr(Settings, "app_password", "another-one"); assert (await c.get("/api/chat", headers=h)).status == 401
    use(site, f)


def test_chat_through_the_web(site):
    eng, hub, _ = site
    async def f(c):
        h = await sign_in(c)
        assert (await c.post("/api/send", data="text=x", headers=h)).status == 400        # a form from another site
        await c.post("/api/send", json={"text": "main marna chahta hoon"}, headers=h)     # distress is answered at once
        eng.store.x("UPDATE messages SET ts=ts-60")
        async def quick(*a): pass
        hub.wait = hub.typing = quick
        await eng.tick()
        d = await (await c.get("/api/chat?after=0", headers=h)).json()
        assert [m["who"] for m in d["messages"]][:2] == ["him", "tara"] and d["seen"] == 1 and "14416" in json.dumps(d["messages"])
        await c.post("/api/send", json={"text": "/status"}, headers=h)
        d = await (await c.get(f"/api/chat?after={d['last']}", headers=h)).json()
        assert not d["messages"] and "Running" in d["notices"][0]
        await c.post("/api/send", json={"text": "/forget everything confirm"}, headers=h)
        assert (await (await c.get("/api/chat", headers=h)).json())["messages"] == []     # still signed in, chat empty
    use(site, f)


def test_news_from_n8n_reaches_her(site):
    async def f(c):
        assert (await c.post("/n8n/event", json={"text": "He won\nthe match"}, headers=TOKEN)).status == 200
        assert (await c.post("/n8n/event", json={"text": " "}, headers=TOKEN)).status == 400
        assert (await (await c.get("/n8n/status", headers=TOKEN)).json())["stage"] == "stranger"
    use(site, f)
    assert "He won the match" in site[0].brain.scene()


def test_she_writes_about_news_once_they_know_each_other():
    e = make(3); chat(e, 25, GOOD)
    e.store.x("INSERT INTO events(ts,text) VALUES(?,?)", clock.now(), "He won the match")
    go(advance(e, 30 * 3600, step=120))
    assert e.store.q("SELECT used FROM events")[0]["used"] == 1 and any("SHE writes first" in p and "He won the match" in p for p in e.brain.llm.prompts)


def test_people_unlock_with_closeness():
    e = make(); assert "Mahesh" in e.brain.scene("tumhare papa kya karte hain") and "Simran" not in e.brain.scene("simran kaun hai")
    e.heart.s["stage"] = 3; assert "Simran" in e.brain.scene("simran kaun hai")


def test_notification_is_encrypted_and_dead_phones_are_removed(site, monkeypatch):
    import requests
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    b = lambda x: base64.urlsafe_b64encode(x).rstrip(b"=").decode()
    phone = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    sent, code = [], [201]
    def post(self_or_url, *a, **k):
        sent.append(k); r = requests.Response(); r.status_code = code[0]; r._content = b""; return r
    monkeypatch.setattr(requests, "post", post)
    eng, hub, _ = site
    async def f(c):
        h = await sign_in(c)
        assert len(base64.urlsafe_b64decode((await (await c.get("/api/push", headers=h)).json())["key"] + "==")) == 65
        assert (await c.post("/api/push", json={"endpoint": "http://10.0.0.1/", "keys": {}}, headers=h)).status == 400
        assert (await c.post("/api/push", json={"endpoint": "https://push.example/x", "keys": {"p256dh": b(phone), "auth": b(b"0" * 16)}}, headers=h)).status == 200
        await hub.text("sunn na"); await asyncio.gather(*hub.jobs)
        assert len(sent) == 1 and b"sunn na" not in sent[0]["data"]
        hub.watched_at = time.time(); await hub.text("x"); await asyncio.gather(*hub.jobs); assert len(sent) == 1    # app is open: no alert
        code[0], hub.watched_at = 410, 0; await hub.text("x"); await asyncio.gather(*hub.jobs)
        assert not eng.store.q("SELECT * FROM devices")
    use(site, f)


OLD = """CREATE TABLE kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE messages(id INTEGER PRIMARY KEY, ts REAL, who TEXT, text TEXT, kind TEXT DEFAULT 'text', ext_id TEXT UNIQUE, appraised INTEGER DEFAULT 0, seen INTEGER DEFAULT 0);
CREATE TABLE memories(id INTEGER PRIMARY KEY, ts REAL, kind TEXT, text TEXT, feeling TEXT DEFAULT '', importance REAL DEFAULT 3, stage INTEGER DEFAULT 0, told INTEGER DEFAULT 0, last_used REAL DEFAULT 0);
CREATE TABLE days(day TEXT PRIMARY KEY, plan TEXT, summary TEXT);
CREATE TABLE followups(id INTEGER PRIMARY KEY, day TEXT, what TEXT, done INTEGER DEFAULT 0);
CREATE TABLE log(ts REAL, what TEXT, detail TEXT);
INSERT INTO messages(ts,who,text) VALUES(1,'him','hi'); INSERT INTO kv VALUES('life_loaded','true');
INSERT INTO memories(ts,kind,text,importance) VALUES(1,'him','He is a teacher',4);"""


def test_first_version_database_is_upgraded_without_losing_anything(tmp_path):
    p = tmp_path / "t.db"; d = sqlite3.connect(p); d.executescript(OLD)
    life = json.loads((ROOT / "db/seed/life.json").read_text())
    d.execute("INSERT INTO memories(ts,kind,text,told) VALUES(0,'life',?,1)", (life[0]["text"],)); d.commit(); d.close()
    s = Store(p); s.seed(); s.seed()
    assert s.version() == 2 and s.q("SELECT via FROM messages")[0]["via"] == "telegram"
    assert s.q("SELECT 1 FROM memories WHERE text='He is a teacher'") and len(s.q("SELECT * FROM people")) == 11
    assert len(s.q("SELECT * FROM memories WHERE kind='life'")) == len(life) and s.q("SELECT told FROM memories WHERE text=?", life[0]["text"])[0]["told"] == 1


def test_failed_migration_changes_nothing(tmp_path):
    s = Store(tmp_path / "t.db"); m = tmp_path / "m"; m.mkdir()
    (m / "003_bad.sql").write_text("CREATE TABLE extra(a); INSERT INTO nowhere VALUES(1);")
    with pytest.raises(sqlite3.Error): s.migrate(m)
    assert s.version() == 2 and not s.q("SELECT 1 FROM sqlite_master WHERE name='extra'")


def test_n8n_workflows_are_valid():
    for f in (ROOT / "n8n").glob("*.json"):
        w = json.loads(f.read_text()); names = {n["name"] for n in w["nodes"]}
        assert set(w["connections"]) <= names and all(t["node"] in names for c in w["connections"].values() for o in c["main"] for t in o)


def test_voice_note_encoding():
    import io, wave
    from tara.voice import ffmpeg
    f = io.BytesIO(); w = wave.open(f, "wb"); w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(b"\0\1" * 12000); w.close()
    ogg = asyncio.run(ffmpeg(f.getvalue(), "-c:a", "libopus", "-b:a", "32k", "-ac", "1", "-f", "ogg"))
    assert ogg[:4] == b"OggS" and b"OpusHead" in ogg[:100]
