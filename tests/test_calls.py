"""Real calls: two copies of the calling library talk through a stand-in Telegram server, with real encryption and sound."""
import array, asyncio, hashlib, math, os, sys, time
from datetime import datetime
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
pytest.importorskip("pytgcalls")
from pytgcalls import PyTgCalls
from pytgcalls.types import CallConfig, ChatUpdate, Device, ExternalMedia, MediaStream, RecordStream, StreamFrames
from pytgcalls.types.raw import AudioParameters
from telethon import TelegramClient, types
from telethon.sessions import MemorySession
from telethon.tl.functions import messages, phone
from tara.calls import EAR, MOUTH, Call, Calls, Ear
from tara.config import TZ, clock
from test_tara import advance, go, make

TARA, HIM = 1001, 2002
P = int("C71CAEB9C6B1C9048E6C522F70F13F73980D40238E3E21C14934D037563D930F48198A0AA7C14058229493D22530F4DBFA336F6E0AC925139543AED44CCE7C3720FD51F69458705AC68CD4FE6B6B13ABDC9746512969328454F18FAF8C595F642477FE96BB2A941D5BCD1D4AC8CC49880708FA9B378E3C4F3A9060BEE67CF9A4A4A695811051907E162753B56B0F6B410DBA74D8A84B2A14B3144E0EF1284754FD17ED950D5965B4B9DD46582DB1178D169C6BC465B0D6FF9CA3928FEF5B9AE4E418FC15E83EBEA0F87FA9FF5EED70050DED2849F47BF959D956850CE929851F0D8115F635B105EE2E4E15D04B2454BF6F4FADF034B10403119CD8E3B92FCC5B", 16).to_bytes(256, "big")


def tone(seconds, rate, hz=440, loud=9000):
    return array.array("h", [int(loud * math.sin(6.2832 * hz * i / rate)) for i in range(int(seconds * rate))]).tobytes()


def rms(pcm):
    a = array.array("h", pcm); return math.sqrt(sum(x * x for x in a) / max(1, len(a)))


class Server:
    """The part of Telegram that sets up a call between two people."""
    def __init__(self): self.people, self.call = {}, None

    async def ask(self, me, r):
        other = HIM if me == TARA else TARA
        common = dict(id=7, access_hash=1, date=datetime.now())
        if isinstance(r, messages.GetDhConfigRequest): return types.messages.DhConfig(3, P, 1, os.urandom(256))
        if isinstance(r, phone.RequestCallRequest):
            self.call = {"admin": me, "with": other, "protocol": r.protocol}
            self.tell(other, types.PhoneCallRequested(admin_id=me, participant_id=other, g_a_hash=r.g_a_hash, protocol=r.protocol, **common))
            return types.phone.PhoneCall(types.PhoneCallWaiting(admin_id=me, participant_id=other, protocol=r.protocol, **common), [])
        if isinstance(r, phone.AcceptCallRequest):
            self.tell(other, types.PhoneCallAccepted(admin_id=other, participant_id=me, g_b=r.g_b, protocol=r.protocol, **common))
            return
        if isinstance(r, phone.ConfirmCallRequest):
            c = types.PhoneCall(admin_id=me, participant_id=other, g_a_or_b=r.g_a, key_fingerprint=r.key_fingerprint, protocol=r.protocol, connections=[], start_date=datetime.now(), p2p_allowed=True, **common)
            self.tell(other, c)
            return types.phone.PhoneCall(c, [])
        if isinstance(r, phone.SendSignalingDataRequest):
            self.people[other].got(types.UpdatePhoneCallSignalingData(7, r.data)); return True
        if isinstance(r, phone.DiscardCallRequest):
            self.tell(other, types.PhoneCallDiscarded(7, reason=r.reason)); return
        raise NotImplementedError(type(r).__name__)

    def tell(self, who, call): self.people[who].got(types.UpdatePhoneCall(call))


class Phone(TelegramClient):
    def __init__(self, server, me):
        super().__init__(MemorySession(), 1, "x"); self.server, self.me = server, me; server.people[me] = self; self.jobs = set()
    def is_connected(self): return True
    async def get_me(self, input_peer=False): return types.User(self.me, access_hash=1)
    async def get_input_entity(self, x): return types.InputPeerUser(x, 1)
    async def _call(self, sender, r, **k): return await self.server.ask(self.me, r)
    def got(self, update):
        async def g():
            for f, _ in self.list_event_handlers(): await f(update)
        t = asyncio.get_running_loop().create_task(g()); self.jobs.add(t); t.add_done_callback(self.jobs.discard)


Phone.__module__ = "telethon"          # the library checks where the client class comes from


class FakeVoice:
    """Her voice is a tone; his words are a script."""
    def __init__(self, his): self.his, self.spoken, self.heard = list(his), [], []
    async def stream(self, text, rate):
        self.spoken.append(text)
        for _ in range(4): yield tone(0.2, rate)
    async def listen_pcm(self, pcm, rate): self.heard.append(pcm); return self.his.pop(0) if self.his else ""


class Him:
    """His side of the phone."""
    def __init__(self, server, pick_up=True):
        self.tg, self.sound, self.pick_up, self.over, self.ringing = PyTgCalls(Phone(server, HIM)), bytearray(), pick_up, asyncio.Event(), asyncio.Event()
        self.tg.add_handler(self.update)
    async def update(self, _, u):
        if isinstance(u, StreamFrames): [self.sound.extend(f.frame) for f in u.frames]
        elif isinstance(u, ChatUpdate) and u.status & ChatUpdate.Status.INCOMING_CALL:
            self.ringing.set()
            if self.pick_up: asyncio.create_task(self.connect())
            else: await self.tg.leave_call(TARA)
        elif isinstance(u, ChatUpdate) and u.status & ChatUpdate.Status.LEFT_CALL: self.over.set()
    async def connect(self):
        await self.tg.play(TARA, MediaStream(ExternalMedia.AUDIO, AudioParameters(48000, 1)), CallConfig(timeout=20))
        await self.tg.record(TARA, RecordStream(True, AudioParameters(16000, 1)))
    async def speak(self, pcm):
        for i in range(0, len(pcm), 960):
            await self.tg.send_frame(TARA, Device.MICROPHONE, pcm[i:i + 960].ljust(960, b"\0")); await asyncio.sleep(0.0095)


async def ready(his=(), pick_up=True, answers=None):
    clock.frozen = None
    e = make(); clock.frozen = None
    e.days.now = lambda ts: {"state": "free", "what": "at home", "e": ts + 7200}
    e.heart.s["stage"] = 3
    script = list(answers or [])
    async def speak(lines, heard, note=""): return script.pop(0) if script else ("हाँ बोलो", False)
    e.brain.speak = speak
    s = Server(); v = FakeVoice(his); him = Him(s, pick_up); her = Calls(Phone(s, TARA), e, v, HIM); e.calls = her
    await her.start(); await him.tg.start()
    return e, v, him, her


async def until(f, seconds=20):
    end = time.monotonic() + seconds
    while not f():
        assert time.monotonic() < end, "took too long"; await asyncio.sleep(0.05)


def test_he_calls_they_talk_and_she_says_goodbye():
    async def f():
        e, v, him, her = await ready(["kaisi ho", "chalo bye"], answers=[("हेलो?", False), ("मैं ठीक हूँ", False), ("बाय", True)])
        e.picks_up = lambda: True; e.rng.uniform = lambda a, b: a
        await him.connect()
        await until(lambda: rms(him.sound[-6400:]) > 1500)                 # he hears her
        await until(lambda: not her.call.out)
        await him.speak(tone(0.8, 48000) + bytes(96000))
        await until(lambda: "मैं ठीक हूँ" in v.spoken); await until(lambda: not her.call.out); await asyncio.sleep(0.5)
        await him.speak(tone(0.8, 48000) + bytes(96000))
        await asyncio.wait_for(him.over.wait(), 15); await until(lambda: not her.busy)
        assert rms(v.heard[0]) > 1500 and v.spoken == ["हेलो?", "मैं ठीक हूँ", "बाय"]
        said = [(m["who"], m["text"]) for m in e.store.recent() if m["kind"] == "call"]
        assert ("him", "[on the phone] kaisi ho") in said and len(said) == 5 and not e.last_error and not e.in_call
    go(f())


def test_she_calls_and_he_hangs_up():
    async def f():
        e, v, him, her = await ready()
        her.she_calls("why"); await until(lambda: len(him.sound) > 16000)
        await him.tg.leave_call(TARA); await until(lambda: not her.busy)
        assert not e.last_error and e.store.recent()[-1]["text"] == "[on the phone] हाँ बोलो"
    go(f())


def test_he_declines():
    async def f():
        e, v, him, her = await ready(pick_up=False)
        her.she_calls("why"); await until(him.ringing.is_set); await until(lambda: not her.busy)
        assert not e.last_error and "didn't pick up" in e.store.recent()[-1]["text"]
    go(f())


def test_he_gives_up_before_she_answers_and_is_not_rung_back():
    async def f():
        e, v, him, her = await ready()
        e.picks_up = lambda: True; e.rng.uniform = lambda a, b: 1.5
        t = asyncio.create_task(him.connect()); await asyncio.sleep(0.5); await him.tg.leave_call(TARA)
        await until(lambda: not her.busy); t.cancel()
        assert not him.ringing.is_set() and not e.last_error
    go(f())


def test_strangers_get_nothing():
    async def f():
        e, v, him, her = await ready(); her.him = 555
        t = asyncio.create_task(him.connect()); await asyncio.sleep(1)
        assert not her.busy and not v.spoken and not e.store.recent(); t.cancel()
    go(f())


def test_ear_cuts_sentences_and_ignores_noise():
    async def f():
        ear = Ear(); frame = lambda loud: tone(0.01, EAR, 500, loud)
        for loud in [60] * 100 + [6000] * 8 + [60] * 100: ear.feed(frame(loud))
        assert ear.said.empty()                                          # a click
        for loud in [6000] * 60 + [60] * 30 + [6000] * 40 + [60] * 100: ear.feed(frame(loud))
        assert ear.said.qsize() == 1 and len(ear.said.get_nowait()) > EAR * 2 * 1.3
    go(f())


def test_danger_and_honesty_on_the_phone():
    async def f():
        e = make(); c = Call(None, HIM, e, FakeVoice([]))
        async def speak(*a): return "अच्छा", True
        e.brain.speak = speak
        say, end = await c.answer("kya tum AI ho sach batao"); assert "AI" in say
        say, end = await c.answer("main marna chahta hoon"); assert "one four four one six" in say and not end
        c.lines.append(("tara", say)); say, end = await c.answer("haan"); assert not end and say == "अच्छा"      # given once, still careful
    go(f())


def test_when_she_agrees_to_a_call():
    e = make(); s = e.heart.s; now = clock.now(); called = []
    class C:
        def she_calls(self, why): called.append(why)
    e.days.now = lambda ts: {"state": "free", "what": "at home", "e": ts + 7200}
    assert "can't talk" in e.plan_call(now)                                # calls not set up
    e.calls = C(); s["stage"] = 1; assert "isn't comfortable" in e.plan_call(now) and not e.t.get("call_at") and not e.picks_up()
    s["stage"] = 3; assert "minute" in e.plan_call(now)
    clock.frozen += 200; go(e.tick()); assert len(called) == 1
    e.days.now = lambda ts: {"state": "sleep", "what": "asleep", "e": ts + 7200}
    assert "Not now" in e.plan_call(now) and not e.picks_up()


def test_danger_on_a_call_is_followed_up_in_writing():
    e = make(); e.heart.s["stage"] = 3
    e.store.add_message(clock.now(), "him", "[on the phone] main marna chahta hoon", "call")
    go(e.after_call(0, True, False, 60)); go(e.tick())
    assert "14416" in e.store.recent()[-1]["text"]


def test_sarvam_sound_arrives_whole():
    import httpx
    from tara.voice import Voice
    sound = tone(0.5, MOUTH); seen = []
    class Pieces(httpx.AsyncByteStream):
        def __init__(self, b): self.b = b
        async def __aiter__(self):
            for i in range(0, len(self.b), 333): yield self.b[i:i + 333]
    def answer(r): seen.append(r); return httpx.Response(200, stream=Pieces(seen_body[0]))
    async def f():
        v = Voice(); v.http = httpx.AsyncClient(transport=httpx.MockTransport(answer))
        for body in (sound, b"RIFF" + bytes(40) + sound):
            seen_body[:] = [body]
            got = [x async for x in v.stream("हाँ", MOUTH)]
            assert b"".join(got) == sound and all(len(x) % 2 == 0 for x in got)
        assert "24000" in seen[0].content.decode()
        v.http = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(402)))
        assert [x async for x in v.stream("हाँ", MOUTH)] == []
    seen_body = []; go(f())
