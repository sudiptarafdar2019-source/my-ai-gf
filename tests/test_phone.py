"""Her phone, and plans she changes for him."""
import json, random, sys
from pathlib import Path
import httpx
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from tara.config import Settings, clock
from tara.day import Days, at, clean, fallback
from tara.llm import LLM
from test_tara import GOOD, advance, go, make

PAGE = {"found": "India won by 5 wickets.", "url": "https://sport.example/1"}


def test_looks_things_up_and_sends_only_real_links():
    e = make(); e.heart.s["first"] = 1
    e.brain.llm.judge = {"look_up": "india match result"}; e.brain.llm.page = PAGE
    e.brain.llm.say = ["google kiya maine", "https://sport.example/1", "ye bhi https://fake.example/x"]
    go(e.hear("match kaun jeeta?")); go(advance(e, 86400, True, 10))
    said = [m for _, m in e.body.sent]
    assert "https://sport.example/1" in said and not any("fake" in m for m in said)
    assert "India won by 5 wickets" in e.brain.llm.prompts[-1]


def test_says_so_when_the_search_finds_nothing_and_respects_the_limit(monkeypatch):
    monkeypatch.setattr(Settings, "web_searches", 1)
    e = make(); assert go(e.phone.look_up("x")) is None
    e.brain.llm.page = PAGE; assert go(e.phone.look_up("x")) is None and len(e.brain.llm.searched) == 1
    clock.frozen += 86400; assert go(e.phone.look_up("x"))["url"]


def test_scrolling_is_remembered_shared_once_and_forgotten():
    e = make(); e.brain.llm.page = {"what": "A dog steals a samosa, a short by X.", "url": "https://yt.example/s"}
    go(e.phone.scroll()); assert "steals a samosa" in e.brain.scene()
    e.brain.llm.say = ["dekho https://yt.example/s"]; go(e.brain.write("x")); assert e.phone.feed()[0]["shared"]
    clock.frozen += 4 * 86400; assert not e.phone.feed()


def test_good_words_change_her_plans_but_not_for_ever():
    e = make(); s = e.heart.s; day = "2026-12-24"
    e.days.save(day, clean({"blocks": [{"from": "08:00", "to": "09:00", "what": "chai", "state": "free"}, {"from": "09:00", "to": "17:00", "what": "café shift", "state": "work"},
                                       {"from": "17:00", "to": "21:00", "what": "walk", "state": "free"}, {"from": "21:00", "to": "00:50", "what": "in bed", "state": "free"}]}, day, random.Random(1)))
    e.days.rng = random.Random(3)
    assert "break" in e.days.bend(at(day, "10:00")) and e.days.now(at(day, "10:05"))["state"] == "free" and e.days.now(at(day, "11:00"))["state"] == "work"
    assert "stays up" in e.days.bend(at(day, "00:10")) and e.days.now(at(day, "01:10"))["state"] == "free"
    end = e.days.ensure(at(day, "22:00"))["blocks"][-1]["e"]
    assert "already in bed" in e.days.bend(end + 60) and e.days.bend(end + 7200) == ""
    b = e.days.ensure(at(day, "22:00"))["blocks"]; assert all(x["e"] > x["s"] and (i == 0 or x["s"] >= b[i - 1]["e"]) for i, x in enumerate(b))


def test_plans_stay_valid_whenever_she_bends_them():
    for seed in range(300):
        e = make(seed); rng = random.Random(seed); day = "2026-12-24"
        e.days.save(day, clean(fallback(day, rng), day, rng))
        for _ in range(4): e.days.bend(at(day, "07:00") + rng.uniform(0, 18 * 3600))
        b = e.days.ensure(at(day, "12:00"))["blocks"]
        assert all(x["e"] > x["s"] and (i == 0 or x["s"] >= b[i - 1]["e"] - 1e-3) for i, x in enumerate(b)) and at(day, "00:45") <= b[-1]["e"] <= at(day, "02:15")


def test_only_real_warmth_moves_her():
    h = make().heart
    assert h.delighted(GOOD) and not h.delighted({"kindness": 1}) and not h.delighted({**GOOD, "pressure": 2}) and not h.delighted({**GOOD, "disrespect": 1})
    h.s["hurt"] = 30; assert not h.delighted(GOOD)


def test_after_danger_she_stays():
    e = make(when=(2026, 12, 24, 3, 0)); go(e.hear("main marna chahta hoon")); go(advance(e, 300, True, 5)); n = len(e.body.sent)
    assert n; go(e.hear("haan")); go(advance(e, 120, True, 5)); assert len(e.body.sent) > n


def test_search_request_and_link_check(monkeypatch):
    seen = []
    def answer(r):
        seen.append(json.loads(r.content))
        return httpx.Response(200, json={"usage": {"cost": 0.01}, "choices": [{"message": {"content": json.dumps({"found": "x", "url": url[0]}), "annotations": [
            {"type": "url_citation", "url_citation": {"url": "https://real.example/", "title": "t"}}]}}]})
    async def f():
        l = LLM(); l.http = httpx.AsyncClient(transport=httpx.MockTransport(answer)); return (await l.web("JSON", "q"))["url"]
    url = ["https://real.example"]; assert go(f()) == url[0]
    url[0] = "https://made.up/"; assert go(f()) == ""
    assert seen[0]["tools"][0]["type"] == "openrouter:web_search"


def test_update_gives_later_nights_and_fast_replies():
    e = make(when=(2026, 12, 24, 23, 30)); day = "2026-12-24"; s = e.heart.s; s["quiet"], s["first"] = [23, 8], 1
    e.days.save(day, {"mood": 0, "weather": "", "happenings": [], "tell": [], "blocks": [{"s": at(day, "08:00"), "e": at(day, "22:30"), "what": "x", "state": "free"}]})
    assert e.days.now(clock.now())["state"] == "sleep"
    e.late_nights(); assert e.days.now(clock.now())["state"] == "free" and s["quiet"] == [1, 8] and e.delay({}, clock.now()) <= 15
    assert e.days.now(at(day, "01:05"))["state"] == "sleep"
    go(e.hear("/normal")); assert not e.store.get("fast"); e.late_nights(); assert not e.store.get("fast")      # only once


def chatting(e, now):
    for i, w in enumerate(("him", "tara", "him")): e.store.add_message(now - 60 + i, w, "x")


def test_fast_in_conversation_slower_when_dull_low_or_new():
    from statistics import mean, median
    e = make(); s = e.heart.s; s["first"] = 1; now = clock.now()
    e.days.now = lambda ts: {"state": state[0], "what": "x", "e": now + 5 * 3600}
    e.days.ensure = lambda ts: {"mood": mood[0], "blocks": [{"s": now - 3600, "e": now + 40000}]}
    typical = lambda a, how=median: how(e.delay(a, now) for _ in range(400))
    good, dull, state, mood = {"interest": 3, "needs_reply": 3}, {"interest": 0, "needs_reply": 0}, ["free"], [0.2]
    apart = typical(good); assert typical(dull) > 1.5 * apart
    s["stage"] = 4; assert typical(good) < apart; s["stage"] = 0
    mood[0] = -1; assert typical(good) > apart; mood[0] = 0.2
    chatting(e, now)
    assert typical(good) < 10 and typical(dull) < 20 and typical(dull) > typical(good)
    waits = [e.delay(good, now) for _ in range(400)]; assert 0.02 < mean(w > 30 for w in waits) < 0.3       # not always
    state[0] = "work"; assert typical(good) < 25


def test_writes_first_after_a_first_real_talk_and_stops_when_ignored():
    n = []
    for seed in range(6):
        e = make(seed); e.brain.llm.judge = {"valence": 0.5}
        async def f():
            for i in range(7): await e.hear(f"baat {i}"); await advance(e, 1800, True, 10)
            before = len(e.body.sent); await advance(e, 6 * 86400, step=120)
            return e.store.q("SELECT COUNT(DISTINCT CAST(ts/600 AS INT)) n FROM messages WHERE who='tara' AND ts>?", e.store.q("SELECT MAX(ts) t FROM messages WHERE who='him'")[0]["t"] + 5400)[0]["n"]
        n.append(go(f()))
    assert sum(n) >= 5 and max(n) <= 3, n
