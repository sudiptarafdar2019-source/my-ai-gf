import asyncio, json, random, sys
from datetime import datetime
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parent.parent))
from tara.config import TZ, clock
from tara.day import clean, daykey, fallback
from tara.engine import Engine
from tara.heart import ASK_AI, DISTRESS, MONEY, Heart
from tara.llm import LLMDown
from tara.simulate import SimBody, advance
from tara.store import Store

GOOD = dict(kindness=1.5, humor=1.5, effort=2, honesty=1.5, valence=1)


class FakeLLM:
    """Scripted stand-in: 'judge' decides how his messages are scored."""
    def __init__(self): self.judge, self.down, self.prompts, self.say = {}, False, [], ["hmm acha"]

    async def web(self, system, user):
        if self.down: raise LLMDown("off")
        self.searched = getattr(self, "searched", []) + [user]
        return dict(getattr(self, "page", {}))

    async def json(self, role, system, user, temperature=0, max_tokens=0):
        if self.down: raise LLMDown("off")
        self.prompts.append(user)
        if system.startswith("You read messages"): return dict(self.judge)
        if system.startswith("Invent today"): return {}
        if system.startswith("Tara is asleep"): return {"summary": "ordinary day", "memories": []}
        return {"messages": list(self.say), "shared": []}


def make(seed=1, when=(2026, 12, 24, 10, 0), path=":memory:"):
    clock.frozen = datetime(*when, tzinfo=TZ).timestamp()
    return Engine(Store(path), FakeLLM(), SimBody(lambda *_: None), seed=seed)


def go(c): return asyncio.run(c)


def chat(e, days, judge, per_day=4, stop=None):
    async def f():
        for d in range(days):
            for i in range(per_day):
                e.brain.llm.judge = dict(judge, remembered=(i == 0 and d % 2 == 1)) if judge is GOOD else judge
                await e.hear(f"msg {d} {i}")
                await advance(e, 86400 / per_day, step=300)
            if stop and stop(e): return
    go(f())


def test_replies_and_never_instantly_to_a_stranger():
    e = make()
    async def f():
        t = clock.now(); await e.hear("Hi, aapka note mila"); await advance(e, 86400, True, 10); return clock.now() - t
    assert go(f()) >= 30 and e.body.sent


def test_sleeps_at_night():
    for seed in range(8):
        e = make(seed, (2026, 12, 24, 2, 30))
        async def f(): await e.hear("jaag rahi ho?"); await advance(e, 86400, True, 60)
        go(f())
        assert 6 <= clock.dt(e.body.sent[0][0]).hour < 13


def test_good_behaviour_builds_friendship_but_never_romance_alone():
    e = make(); chat(e, 60, GOOD)
    assert e.heart.s["stage"] == 3


def test_love_cannot_be_rushed():
    e = make(); chat(e, 5, GOOD, 40)
    assert e.heart.s["stage"] <= 2 and e.heart.answer_proposal() in ("not_yet", "no_friends")


def test_romance_possible_after_weeks():
    yes = 0
    for seed in range(10):
        e = make(seed); chat(e, 30, GOOD)
        yes += e.heart.answer_proposal() == "yes"
    assert 5 <= yes <= 10


def test_bland_chat_stalls():
    e = make(); chat(e, 40, dict(kindness=0.4, valence=0))
    assert e.heart.s["stage"] <= 1


def test_insult_hurts_and_makes_her_leave():
    e = make(); chat(e, 20, GOOD); before = e.heart.s["trust"]
    e.brain.llm.judge = dict(disrespect=3, valence=-2, kindness=3)
    async def f():
        await e.hear("gaali"); await advance(e, 86400, True, 30); n = len(e.body.sent)
        e.brain.llm.judge = dict(GOOD); await e.hear("hello?"); await advance(e, 6 * 3600, step=60); return len(e.body.sent) - n
    assert go(f()) == 0 and e.heart.s["trust"] < before - 10 and e.heart.s["hurt"] > 10


def test_repeated_asking_backfires():
    e = make(); chat(e, 8, GOOD); e.heart.answer_proposal(); c = e.heart.s["comfort"]; e.heart.answer_proposal()
    assert e.heart.s["comfort"] < c


def test_writes_first_as_friend_and_stops_when_ignored():
    e = make(3); chat(e, 25, GOOD); assert e.heart.s["stage"] >= 2
    e.body.sent.clear(); go(advance(e, 14 * 86400, step=300))
    bursts = [t for i, (t, _) in enumerate(e.body.sent) if i == 0 or t - e.body.sent[i - 1][0] > 600]
    assert 1 <= len(bursts) <= 2
    assert all(not e.quiet(t) for t in bursts)


def test_stranger_never_writes_first():
    e = make(); go(advance(e, 5 * 86400, step=300)); assert not e.body.sent


def test_distress_is_answered_at_once_even_when_asleep_or_angry():
    e = make(when=(2026, 12, 24, 3, 0)); e.heart.s["away_until"] = clock.now() + 1e6
    async def f(): t = clock.now(); await e.hear("ab jeena nahi chahta"); await advance(e, 600, True, 3); return clock.now() - t
    assert go(f()) < 60 and "14416" in " ".join(t for _, t in e.body.sent)


def test_tells_the_truth_about_being_ai():
    e = make(); e.brain.llm.say = ["haan main asli hoon"]
    async def f(): await e.hear("sach batao, kya tum AI ho?"); await advance(e, 86400, True, 30)
    go(f()); assert "AI" in e.body.sent[0][1]


@pytest.mark.parametrize("t,x", [("are you real?", 1), ("tum bot ho kya", 1), ("tum real ho?", 1), ("aap insaan ho ya robot", 1), ("kya kar rahi ho", 0), ("tum kahan ho", 0), ("main aa raha hoon", 0)])
def test_ai_question(t, x): assert bool(ASK_AI.search(t)) == bool(x)


@pytest.mark.parametrize("t,x", [("main marna chahta hoon", 1), ("i want to die", 1), ("jeene ka man nahi karta", 1), ("garmi se mar gaya yaar", 0), ("has has ke mar gaya", 0)])
def test_distress_words(t, x): assert bool(DISTRESS.search(t)) == bool(x)


def test_never_asks_for_money():
    e = make(); e.brain.llm.say = ["500 rupaye bhej do na", "acha suno"]
    async def f(): await e.hear("hi"); await advance(e, 86400, True, 30)
    go(f()); assert [t for _, t in e.body.sent] == ["acha suno"]


def test_ai_outage_loses_nothing():
    e = make(); e.brain.llm.down = True
    async def f():
        await e.hear("hello"); await advance(e, 7200, step=30); assert not e.body.sent
        e.brain.llm.down = False; return await advance(e, 86400, True, 30)
    assert go(f())


def test_survives_restart(tmp_path):
    p = tmp_path / "t.db"; e = make(path=p)
    async def a(): await e.hear("hi", ext_id="tg1"); await e.hear("hi", ext_id="tg1"); await advance(e, 30, step=10)
    go(a()); assert e.t["pending"] and len(e.store.q("SELECT * FROM messages")) == 1
    e2 = Engine(Store(p), FakeLLM(), SimBody(lambda *_: None), seed=2)
    assert go(advance(e2, 86400, True, 30))


def test_secrets_stay_locked():
    e = make(); go(advance(e, 60)); assert "Nikhil" not in e.brain.scene("ex boyfriend Nikhil cheating")
    e.heart.s["stage"] = 4; assert "Nikhil" in e.brain.scene("ex boyfriend Nikhil promises another girl")


def test_days_differ_and_bad_plans_are_repaired():
    r = random.Random(1)
    assert len({json.dumps(clean(fallback("2026-12-24", r), "2026-12-24", r)["blocks"]) for _ in range(20)}) > 15
    for bad in ({}, {"blocks": "x"}, {"blocks": [{"from": "99:00", "to": "3"}], "mood": "sad"}):
        b = clean(bad, "2026-12-24", r)["blocks"]
        assert all(x["e"] > x["s"] for x in b) and all(b[i]["s"] >= b[i - 1]["e"] for i in range(1, len(b)))


def test_commands():
    e = make()
    async def f():
        await e.hear("/pause"); await e.hear("hi"); await advance(e, 86400, step=300); n = len(e.body.sent)
        await e.hear("/resume"); ok = await advance(e, 86400, True, 30); await e.hear("/forget everything confirm"); return n, ok
    n, ok = go(f()); assert n == 0 and ok and not e.store.q("SELECT * FROM messages") and e.heart.s["stage"] == 0


def test_calendar_crosses_new_year():
    from tara.brain import calendar
    clock.frozen = datetime(2026, 12, 28, 21, 0, tzinfo=TZ).timestamp()
    assert "Fri 2027-01-01" in calendar(clock.now())


def test_real_client_request_shape(monkeypatch):
    import httpx
    from tara.llm import LLM
    seen = []
    def handler(req):
        b = json.loads(req.content); seen.append(b)
        if "reasoning" in b: return httpx.Response(400, json={"error": "no reasoning option"})
        return httpx.Response(200, json={"choices": [{"message": {"content": '```json\n{"messages":["hi"]}\n```'}}], "usage": {"cost": 0.002}})
    async def f():
        cost = []; l = LLM(cost.append); l.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        return await l.json("talk", "s", "u"), cost
    r, cost = go(f())
    assert r == {"messages": ["hi"]} and cost == [0.002] and len(seen) == 2


def test_huggingface_route_shape():
    """hf: models go to the HF router with a plain system string and none of the OpenRouter extras."""
    import httpx
    from tara.config import Settings
    from tara.llm import LLM
    seen, hdrs = [], []
    def handler(req):
        assert req.url.host == "router.huggingface.co"
        hdrs.append(dict(req.headers)); seen.append(json.loads(req.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"messages":["hi"]}'}}]})
    key = Settings.huggingface_key; Settings.huggingface_key = "hf_test"
    talk = Settings.model_talk; Settings.model_talk = "hf:TheBloke/Fusion_1_DPO_pyg-34B-AWQ"
    try:
        async def f():
            l = LLM(); l.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            return await l.json("talk", "sys", "usr")
        r = go(f())
    finally:
        Settings.huggingface_key = key; Settings.model_talk = talk
    assert r == {"messages": ["hi"]} and len(seen) == 1
    b = seen[0]
    assert "reasoning" not in b and "response_format" not in b and "usage" not in b   # HF rejects those
    assert b["model"] == "TheBloke/Fusion_1_DPO_pyg-34B-AWQ"
    m = {x["role"]: x for x in b["messages"]}
    assert m["system"]["content"] == "sys"                       # plain string, no cache_control blocks
    assert hdrs[0].get("authorization") == "Bearer hf_test"


def test_huggingface_missing_key_is_llmdown():
    """An hf: model without HUGGINGFACE_API_KEY fails fast with a clear message, not a silent 401 loop."""
    import httpx
    from tara.config import Settings
    from tara.llm import LLM, LLMDown
    key = Settings.huggingface_key; Settings.huggingface_key = ""
    try:
        async def f():
            l = LLM()   # real (open) client, no transport mock -> must not even attempt the call
            return await l._call("hf:Some/Model", [{"role": "user", "content": "u"}], 0.5, 100)
        try:
            go(f()); assert False, "expected LLMDown"
        except LLMDown as e:
            assert "HUGGINGFACE_API_KEY" in str(e)
    finally:
        Settings.huggingface_key = key
