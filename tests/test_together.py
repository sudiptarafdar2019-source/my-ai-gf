"""Two years as a couple."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent)); sys.path.insert(0, str(Path(__file__).parent))
from tara.config import ROOT, clock
from tara.day import at
from test_tara import GOOD, advance, go, make


def couple(seed=1, **k):
    e = make(seed, **k); e.store.add_message(clock.now() - 9000, "him", "namaste ji, aap kaun?"); e.memory.add("view", "He is a polite stranger."); e.memory.add("him", "He likes tea.")
    e.store.x("UPDATE messages SET appraised=1, seen=1"); e.become_couple(); return e


def test_story_is_complete_and_in_order():
    m = json.loads((ROOT / "db/seed/together.json").read_text())["moments"]; days = [x["day"] for x in m]
    assert days == sorted(days) and len({x["title"] for x in m}) == len(m) >= 30 and {x["tone"] for x in m} == {"love", "good", "funny", "fight", "bad"}
    assert all(at(d, "12:00") for d in days)


def test_she_is_his_girlfriend_and_keeps_what_she_knows_of_him():
    e = couple(); s = e.brain.scene("toy train tunnel songs")
    assert "GIRLFRIEND OF TWO YEARS" in s and "Toy train day" in s and "He likes tea" in s and "polite stranger" not in s and 830 < e.heart.days() < 870
    go(e.brain.write("x")); assert "aap kaun" not in e.brain.llm.prompts[-1]           # the stranger chat no longer shapes her
    assert len(e.store.recent()) == 1 and e.store.q("SELECT 1 FROM memories WHERE kind='view'")      # but nothing was deleted
    e.become_couple(); assert e.store.q("SELECT COUNT(*) n FROM log WHERE what='together'")[0]["n"] == 1


def test_memories_vary_and_the_future_is_unknown():
    e = couple(when=(2025, 6, 1, 12, 0)); assert all(m["day"] <= "2025-06-01" for m in e.memory.moments("", 50))
    e = couple(); seen = {m["title"] for _ in range(5) for m in e.memory.moments("", 6)}; assert len(seen) >= 15
    assert any(m["title"] == "The big fight" for m in e.memory.moments("fight silence sorry", 6))


def test_he_can_add_real_memories():
    e = couple(); e.brain.llm.judge = {"our_past": ["They met in Manali once."]}
    go(e.hear("yaad hai manali?")); go(advance(e, 86400, True, 10)); assert "Manali" in e.brain.scene("manali")


def test_fights_hurt_a_little_and_never_change_what_they_are():
    e = couple(); e.brain.llm.judge = dict(disrespect=3, pressure=3, valence=-2)
    async def f():
        for _ in range(12): await e.hear("bad"); await advance(e, 7200, True, 10)
    n = len(e.body.sent); go(f()); s = e.heart.s
    assert s["stage"] == 5 and s["hurt"] <= 30 and not s["away_until"] and len(e.body.sent) > n and "a little upset" in e.brain.scene() and s["trust"] > 30
    e.heart.feel(dict(apology=3, kindness=2)); assert s["hurt"] < 5 and "a little upset" not in e.brain.scene()


def test_says_yes_to_calls_time_and_a_day_off():
    e = couple(when=(2026, 12, 24, 12, 0)); day = "2026-12-24"
    class C:
        rang = 0
        def she_calls(self, why): self.rang += 1
    e.calls = C(); work = {"mood": 0, "weather": "", "happenings": [], "tell": [], "blocks": [{"s": at(day, "09:00"), "e": at(day, "19:00"), "what": "café shift", "state": "work"}, {"s": at(day, "19:00"), "e": at(day, "00:50"), "what": "home", "state": "free"}]}
    e.store.set("today", day); e.days.save(day, work)
    assert "says yes" in e.plan_call(clock.now()); clock.frozen += 80; go(e.tick()); assert e.calls.rang == 1
    assert sum(e.picks_up() for _ in range(200)) > 150
    e.brain.llm.judge = {"day_off": True}; go(e.hear("aaj chutti le lo na")); go(advance(e, 600, True, 5))
    assert e.days.now(clock.now())["state"] == "free" and e.days.now(at(day, "15:00"))["state"] == "free" and "cancelled" in e.brain.llm.prompts[-1]


def test_forget_everything_and_come_back():
    e = couple(); go(e.hear("/forget everything confirm")); e.become_couple(); assert e.heart.s["stage"] == 0
    go(e.hear("/together")); assert e.heart.s["stage"] == 5 and "TWO YEARS" in e.brain.scene()


def test_she_texts_first_as_a_girlfriend():
    for seed in range(5):
        e = couple(seed, when=(2026, 12, 24, 9, 0)); go(advance(e, 5 * 3600, step=30)); assert e.body.sent, seed          # within hours, also on a work day
        go(advance(e, 6 * 86400, step=300)); assert len({int(t // 900) for t, _ in e.body.sent}) <= 8                       # ignored for days: she stops


def test_calls_him_by_herself():
    rang = 0
    for seed in range(12):
        e = couple(seed)
        class C:
            def she_calls(self, why): nonlocal_[0] += 1
        nonlocal_ = [0]; e.calls = C(); go(advance(e, 14 * 3600, step=30)); rang += nonlocal_[0]
    assert 8 <= rang <= 30, rang


def reply_to(e, text, **judge):
    e.brain.llm.judge = judge
    async def f(): await e.hear(text); await advance(e, 7200, True, 5)
    go(f()); return e.brain.llm.prompts[-1].split("NOW: ")[-1], " ".join(t for _, t in e.body.sent)


def test_stays_in_character_unless_he_really_asks():
    e = couple(); now, said = reply_to(e, "tum real ladki ho ya sapna? 😍", asks_if_ai="playful"); assert "AI" not in said and "teases back" in now
    e = couple(); now, said = reply_to(e, "tum asli ho meri jaan", asks_if_ai="no"); assert "AI" not in said and "tell the truth" not in now
    e = couple(); now, said = reply_to(e, "sach batao, tum insaan ho?", asks_if_ai="sincere"); assert "AI" in said and "tell the truth" in now
    e = couple(); now, said = reply_to(e, "are you an AI?", asks_if_ai="no"); assert "AI" in said                  # a plain question always gets the truth


def test_roleplay_is_a_yes_and_never_hurts():
    e = couple(); now, _ = reply_to(e, "main raja, tum chor. pakda gayi!", roleplay=True, disrespect=3, lied=True, valence=0)
    assert "stays in her role" in now and "fight" not in now and e.heart.s["hurt"] == 0


def test_insisting_and_harsh_words_leave_no_mark():
    e = couple(); now, _ = reply_to(e, "maan jao na, please, abhi!", pressure=3, disrespect=1)
    assert e.heart.s["hurt"] == 0 and "fight" not in now and "a little upset" not in e.brain.scene()


def test_girlfriend_character_replaces_the_strangers_one():
    from tara.brain import AS_GIRLFRIEND, PERSONA
    assert all(PERSONA.count(k) == 1 for k in AS_GIRLFRIEND)
    p = couple().brain.persona(); assert "not obedient" not in p and "Open-minded" in p and "nothing explicit, ever" not in p
    assert make().brain.persona() == PERSONA


def test_old_refusals_are_set_aside_once():
    e = couple(); e.store.add_message(clock.now(), "tara", "main ek AI hoon"); e.memory.add("me", "She said she is an AI."); e.heart.s["hurt"] = 18
    e.open_mind(); assert e.brain.chat(30) == [] and e.heart.s["hurt"] == 0 and "she is an AI." not in e.brain.scene("AI said") and len(e.store.recent()) == 2
    e.store.add_message(clock.now(), "tara", "hi"); e.open_mind(); assert len(e.brain.chat(30)) == 1
