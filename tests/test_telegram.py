"""Runs the real Telegram loop against a pretend Telegram, to check reading, typing, sending and ignoring strangers."""
import asyncio, sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace as NS
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from telethon import events, types
import tara.app as app
import tara.telegram as tg
from tara.config import Settings, clock
from test_tara import FakeLLM


class FakeClient:
    def __init__(self): self.h, self.sent, self.read, self.calls = [], [], [], []; self.me, self.name, self.box = 5, "tara", []
    async def connect(self): pass
    async def is_user_authorized(self): return True
    async def get_peer_id(self, u): return 77
    async def get_me(self): return types.User(self.me, username=self.name)
    async def get_messages(self, p, limit): return self.box
    async def disconnect(self): pass
    async def get_input_entity(self, u): return types.InputPeerUser(77, 5)
    def on(self, ev):
        def d(f): self.h.append((ev, f)); return f
        return d
    async def catch_up(self): pass
    def is_connected(self): return True
    async def __call__(self, req): self.calls.append(type(req).__name__)
    async def send_read_acknowledge(self, p, max_id): self.read.append(max_id)
    async def send_message(self, p, t, **k): self.sent.append(t)
    def action(self, p, a):
        class A:
            async def __aenter__(s): self.calls.append(a)
            async def __aexit__(s, *x): pass
        return A()


def test_live_loop(tmp_path, monkeypatch):
    c = FakeClient(); clock.frozen = None
    monkeypatch.setattr(tg, "make_client", lambda: c)
    monkeypatch.setattr(app, "LLM", lambda on_cost=None: FakeLLM())
    monkeypatch.setattr(Settings, "data", tmp_path); monkeypatch.setattr(Settings, "owner", "me"); monkeypatch.setattr(Settings, "sarvam_key", "")
    monkeypatch.setattr(Settings, "tg_api_id", "1"); monkeypatch.setattr(Settings, "tg_api_hash", "x")
    async def no_web(*a): pass
    monkeypatch.setattr(app, "serve", no_web)
    real = asyncio.sleep
    monkeypatch.setattr(tg.asyncio, "sleep", lambda s: real(0.001))

    async def f():
        task = asyncio.create_task(app.run()); await real(0.3)
        ev, fn = c.h[0]
        assert isinstance(ev, events.NewMessage) and ev.from_users == [77]      # only the owner gets through
        e = NS(id=9, raw_text="marna chahta hoon", photo=None, voice=None, audio=None, sticker=None, media=None, date=datetime.now(timezone.utc))
        async def chat(): return types.InputPeerUser(77, 5)
        e.get_input_chat = chat
        await fn(e); await real(0.5)
        e2 = NS(**{**vars(e), "id": 10, "raw_text": "/status"}); await fn(e2)
        task.cancel()
    asyncio.run(f())
    assert c.read == [9] and "typing" in c.calls and any("14416" in t for t in c.sent) and any("Running" in t for t in c.sent)
    assert "UpdateStatusRequest" in c.calls and c.calls.count("UpdateStatusRequest") < 6


def setup(tmp_path, monkeypatch, c):
    clock.frozen = None
    monkeypatch.setattr(tg, "make_client", lambda: c)
    for k, v in dict(data=tmp_path, owner="Me", tg_api_id="1").items(): monkeypatch.setattr(Settings, k, v)
    from tara.engine import Engine; from tara.hub import Hub; from tara.store import Store
    st = Store(tmp_path / "t.db"); h = Hub(st); return Engine(st, FakeLLM(), h, seed=1), h


def msg(i, text, out=False):
    async def chat(): return types.InputPeerUser(77, 5)
    return NS(id=i, out=out, raw_text=text, photo=None, voice=None, audio=None, sticker=None, media=None, date=datetime.now(timezone.utc), get_input_chat=chat)


def test_missed_messages_are_found_once(tmp_path, monkeypatch):
    c = FakeClient(); eng, hub = setup(tmp_path, monkeypatch, c)
    async def f():
        b = await tg.connect(eng, None, None); c.box = [msg(5, "sun rahi ho?"), msg(4, "hey"), msg(3, "old, answered", out=True), msg(2, "older")]
        await b.check(); await b.check(); await c.h[0][1](c.box[0])
    asyncio.run(f()); assert [m["text"] for m in eng.store.recent()] == ["hey", "sun rahi ho?"]


def test_signed_in_as_himself_is_explained(tmp_path, monkeypatch):
    c = FakeClient(); c.me, c.name = 77, "me"; eng, hub = setup(tmp_path, monkeypatch, c)
    asyncio.run(app.join_telegram(eng, hub, None, None))
    assert hub.telegram is None and "YOUR account" in hub.telegram_status()


def test_a_refused_message_is_not_lost(tmp_path, monkeypatch):
    c = FakeClient(); eng, hub = setup(tmp_path, monkeypatch, c)
    async def no(*a, **k): raise ValueError("PEER_FLOOD")
    async def f():
        hub.telegram = await tg.connect(eng, None, None); eng.store.add_message(clock.now(), "him", "hey", via="telegram"); c.send_message = no
        monkeypatch.setattr(tg.asyncio, "sleep", lambda s, r=asyncio.sleep: r(0)); await eng.send(["haan bolo"])
    asyncio.run(f()); assert eng.store.recent()[-1]["text"] == "haan bolo" and "PEER_FLOOD" in hub.telegram_status()


def test_photo_reaches_telegram(tmp_path, monkeypatch):
    c = FakeClient(); eng, hub = setup(tmp_path, monkeypatch, c); files = []
    async def send_file(p, f, **k): files.append((f.name, f.read()))
    c.send_file = send_file
    async def f():
        hub.telegram = await tg.connect(eng, None, None); eng.store.add_message(clock.now(), "him", "hey", via="telegram")
        monkeypatch.setattr(tg.asyncio, "sleep", lambda s, r=asyncio.sleep: r(0)); await eng.send(["dekho"], pic={"data": b"jpg", "ext": "jpg", "shot": "chai"})
    asyncio.run(f()); assert files == [("photo.jpg", b"jpg")] and c.sent[-1] == "dekho" and "photo" in c.calls
