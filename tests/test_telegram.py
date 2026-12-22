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
    def __init__(self): self.h, self.sent, self.read, self.calls = [], [], [], []
    async def connect(self): pass
    async def is_user_authorized(self): return True
    async def get_peer_id(self, u): return 77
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
        e.id, e.raw_text = 10, "/status"; await fn(e)
        task.cancel()
    asyncio.run(f())
    assert c.read == [9] and "typing" in c.calls and any("14416" in t for t in c.sent) and any("Running" in t for t in c.sent)
    assert "UpdateStatusRequest" in c.calls and c.calls.count("UpdateStatusRequest") < 6
