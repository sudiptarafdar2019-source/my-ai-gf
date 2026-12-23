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


def test_love_survives_normal_days_but_cruelty_makes_a_rough_patch():
    e = couple(); e.brain.llm.judge = dict(valence=0.5, kindness=1)
    async def days(n, text):
        for _ in range(n): await e.hear(text); await advance(e, 86400, step=300)
    go(days(5, "hi")); assert e.heart.s["stage"] == 5
    e.brain.llm.judge = dict(disrespect=3, valence=-2); go(days(12, "bad")); assert e.heart.s["stage"] < 5 and "ROUGH PATCH" in e.brain.scene()
    go(e.hear("/together")); assert e.heart.s["stage"] == 5 and e.heart.s["hurt"] == 0


def test_forget_everything_and_come_back():
    e = couple(); go(e.hear("/forget everything confirm")); e.become_couple(); assert e.heart.s["stage"] == 0
    go(e.hear("/together")); assert e.heart.s["stage"] == 5 and "TWO YEARS" in e.brain.scene()


def test_she_texts_first_as_a_girlfriend():
    e = couple(); go(advance(e, 86400, step=60)); assert e.body.sent and len({int(t // 600) for t, _ in e.body.sent}) <= 3
