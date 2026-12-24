"""Decides when she reads, when she replies, and when she writes first. Works with any 'body' (Telegram or the simulator)."""
import json, random, re
from .brain import ANSWERS, Brain, ago
from .config import ROOT, Settings, clock
from .day import Days, at, clean, daykey, weather
from .phone import Phone
from .photos import NO, Photos
from .nudes import Nudes
from .heart import AI_WORD, ASK_AI, DAY, DISTRESS, STAGES, Heart
from .llm import LLMDown
from .memory import Memory

M, H = 60, 3600
#            stranger       acquaintance   friend        close         romantic      partner
DELAY = {
    "free":   [(40, 6*M),    (30, 5*M),    (20, 4*M),    (12, 3*M),   (8, 2*M),     (5, 90)],
    "travel": [(2*M, 15*M),  (2*M, 12*M),  (1*M, 10*M),  (45, 8*M),   (30, 6*M),    (20, 5*M)],
    "work":   [(4*M, 40*M),  (4*M, 35*M),  (3*M, 30*M),  (2*M, 25*M), (90, 20*M),   (1*M, 15*M)],
    "busy":   [(4*M, 40*M),  (4*M, 35*M),  (3*M, 30*M),  (2*M, 25*M), (90, 20*M),   (1*M, 15*M)],
    "family": [(8*M, 60*M),  (6*M, 50*M),  (5*M, 45*M),  (4*M, 35*M), (3*M, 30*M),  (2*M, 20*M)],
}
FIRST_PER_DAY = [0.8, 1.2, 2.2, 3, 4, 5]      # how often she writes first, on average, if he answers her
AI_LINE = "sach bolun? main AI hoon. Tara ek character hai, insaan nahi"
HELP = ("Commands (she never sees these):\n/pause and /resume\n/fast (she answers within seconds) and /normal (lifelike waiting)\n/quiet 1 8 (hours when she won't write first)\n/status\n/forget last (removes the last exchange)\n"
        "/forget everything confirm (erases all of it)\n/scores (spoils the mystery)\n/together (your two years as a couple, with no open fight)\n/testcall (she calls you now, to test calls)\n/newface (makes a new face for her photos and shows it to you)")


class Engine:
    def __init__(self, store, llm, body, voice=None, seed=None):
        self.rng = random.Random(seed)
        self.store, self.body, self.voice = store, body, voice
        self.heart, self.days, self.memory = Heart(store, self.rng), Days(store, self.rng), Memory(store, self.rng)
        self.phone = Phone(llm, store, self.rng)
        self.photos = Photos(llm, store, self.rng)
        self.nudes = Nudes(llm, store, self.rng)
        self.brain = Brain(llm, store, self.heart, self.memory, self.days, self.phone)
        self.t = {"open_at": 0, "live_until": 0, "pending": [], "last_tick": 0, "retry_at": 0, **(store.get("timing") or {})}
        self.last_error = ""
        self.ready = None                          # a photo that is made but not sent yet, so a failed reply never pays twice
        self.calls, self.in_call = None, False     # set when Telegram calls are on

    def save(self):
        self.store.set("timing", self.t)

    # ---- his side
    async def hear(self, text, kind="text", ext_id=None, ts=None, via="web"):
        if kind == "text" and text.strip().startswith("/"):
            return await self.command(text.strip())
        self.t["heard_at"] = clock.now()
        if self.store.add_message(ts or clock.now(), "him", text, kind, ext_id, via) and DISTRESS.search(text):
            self.t["open_at"] = clock.now()
            self.save()

    # ---- the heartbeat, called every few seconds
    async def tick(self):
        now, s = clock.now(), self.heart.s
        if self.in_call:
            self.t["last_tick"] = now
            return
        if s["paused"] or now < self.t["retry_at"]:
            return
        if self.t.get("call_at") and now >= self.t["call_at"]:
            late, self.t["call_at"] = now - self.t["call_at"] > H, 0      # she was offline when the time came
            self.save()
            if self.calls and not late and now >= s["away_until"]:
                self.calls.she_calls("She calls him, as she said she would. Her first words when he picks up.")
                return
        try:
            await self.routine(now)
            await self.read_and_reply()
            await self.small_things()
            await self.maybe_first()
            self.last_error = ""
        except LLMDown as e:        # AI service down: she's just "away" and tries again later
            self.last_error = str(e)
            self.store.log(now, "llm_down", str(e))
            self.t["retry_at"] = now + 5 * M
        self.t["last_tick"] = now
        self.save()

    async def routine(self, now):
        day = daykey(now)
        if self.store.get("today") == day:
            return
        old = self.store.get("today")
        self.store.set("today", day)              # set first: one failure must not repeat all night
        try:
            if old:
                await self.brain.sleep_on_it(old, at(old, "05:00") - H, at(day, "05:00") - H)
        except LLMDown as e:
            self.store.log(now, "night_failed", str(e))
        self.memory.fade(now)
        try:
            plan = await self.brain.plan_day(day, "" if clock.frozen else await weather())
        except LLMDown:
            plan = {}
        self.days.save(day, clean(plan, day, self.rng))
        self.heart.step(now)
        self.store.backup()

    def late_nights(self):
        """Once, for a Tara from before this change: a later bedtime, later quiet hours, and fast replies for now."""
        if self.store.get("late_nights"):
            return
        self.store.set("late_nights", True)
        self.store.set("fast", True)
        if self.heart.s["quiet"] == [23, 8]:
            self.heart.s["quiet"] = [1, 8]
        self.heart.save()
        self.days.stay_up(clock.now())

    def become_couple(self, again=False):
        """Two years together, from db/seed/together.json. Notes from when he was a stranger are set aside, not deleted."""
        if not again and self.store.get("together") is not None:
            return
        us = json.loads((ROOT / "db/seed/together.json").read_text(encoding="utf-8"))
        ts = lambda d: at(d, "18:00")
        if not self.store.get("together"):
            self.store.x("UPDATE memories SET stage=99 WHERE kind IN ('us','me','view') AND stage=0")
            self.store.set("together", {"since": us["since"], "day": daykey(clock.now()), "after": self.store.q("SELECT IFNULL(MAX(id),0) i FROM messages")[0]["i"]})
        self.heart.together(ts(us["met"]), ts(us["since"]))

    def soft_heart(self):
        """Once: she lets go of every old hurt, now that fights weigh less."""
        if self.couple() and not self.store.get("soft_heart"):
            self.store.set("soft_heart", True)
            self.become_couple(again=True)

    def open_mind(self):
        """Once: old refusals and 'I am an AI' lines no longer colour how she talks. Nothing is deleted."""
        us = self.store.get("together")
        if us and not self.store.get("open_mind"):
            self.store.set("open_mind", True)
            self.store.set("together", {**us, "after": self.store.q("SELECT IFNULL(MAX(id),0) i FROM messages WHERE seen=1")[0]["i"]})
            for m in self.store.q("SELECT id, text FROM memories WHERE kind IN ('me','us','view') AND stage<99"):
                if re.search(r"\bAI\b", m["text"]):
                    self.store.x("UPDATE memories SET stage=99 WHERE id=?", m["id"])
            self.heart.s["hurt"] = 0.0
            self.heart.save()

    def own_pace(self):
        """Once: her own rhythm replaces the fast mode that was on for testing."""
        if not self.store.get("own_pace"):
            self.store.set("own_pace", True)
            self.store.set("fast", False)

    def couple(self):
        return bool(self.store.get("together"))

    def talking(self, now):
        """Are both of them in the middle of a conversation?"""
        r = [m for m in self.store.recent(8) if now - m["ts"] < 12 * M]
        hers = [m["ts"] for m in r if m["who"] == "tara"]
        return bool(hers) and now - hers[-1] < 6 * M and len(r) >= 3

    def pull(self, a, now):
        """How much she wants to answer this, 0 to 1: the topic, how much it needs an answer, how close he is, and her mood."""
        g = lambda k, d: min(3, max(0, float(a[k] if a.get(k) is not None else d)))
        mood = self.heart.mood(self.days.ensure(now)["mood"])
        return min(1, max(0, 0.3 * g("interest", 1) / 3 + 0.22 * g("needs_reply", 1) / 3 + 0.2 * self.heart.s["stage"] / 5 + 0.2 * (mood + 1) / 2
                          + 0.08 * max(g("humor", 0), g("effort", 0)) / 3))

    def delay(self, a, now):
        s, act = self.heart.s, self.days.now(now)
        if a.get("distress"):
            self.t["careful_until"] = now + 3 * H        # she stays with him after that
            return 0
        if now < self.t.get("careful_until", 0):
            return self.rng.uniform(4, 15)
        if now < s["away_until"]:
            return s["away_until"] - now + self.rng.uniform(5, 90) * M
        if not s["first"] and 7 <= clock.dt(now).hour < 24:          # his very first message: she is curious
            return self.rng.uniform(30, 120)
        if act["state"] == "sleep":
            if now - self.days.ensure(now)["blocks"][-1]["e"] < H and self.rng.random() < 0.5:     # not quite asleep yet
                return self.rng.uniform(1, 8) * M
            if a.get("urgent") and s["stage"] >= 3 and self.rng.random() < 0.6:
                return self.rng.uniform(2, 12) * M
            return act["e"] - now + self.rng.uniform(4, 60) * M
        if self.store.get("fast"):                                   # /fast: she keeps her phone in her hand
            return self.rng.uniform(3, 15) if act["state"] in ("free", "travel") else self.rng.uniform(10, 45)
        pull, easy = self.pull(a, now), act["state"] in ("free", "travel")
        if self.talking(now) and s["hurt"] <= 40:                    # in a conversation she answers fast, but now and then life gets in the way
            if self.rng.random() < (0.16 if easy else 0.3) * (1.4 - pull):
                return self.rng.uniform(40, 150) if easy else self.rng.uniform(60, 360)
            return self.rng.uniform(0, 4) + (1 - pull) * (10 if easy else 25)
        lo, hi = DELAY[act["state"]][s["stage"]]
        d = lo * (hi / lo) ** self.rng.random()   # short waits are more common than long ones
        d *= 1.9 - 1.7 * pull                     # a good topic, a good mood or a close friend: sooner
        if now < self.t["live_until"]:
            d *= 0.35
        if clock.dt(now).hour >= 21 or clock.dt(now).hour < 4:       # nights are for talking
            d *= 0.35
        if self.couple():
            d *= 0.5
        elif s["hurt"] > 25:
            d *= 1.5 + s["hurt"] / 40
        if a.get("urgent"):
            d *= 0.3
        if d > act["e"] - now + 25 * M and act["state"] != "free":   # she checks her phone once she's done
            d = act["e"] - now + self.rng.uniform(1, 25) * M
        return d

    async def read_and_reply(self):
        now = clock.now()
        new = self.store.q("SELECT * FROM messages WHERE who='him' AND appraised=0 ORDER BY id")
        if new and (now - new[-1]["ts"] >= (3 if self.talking(now) else 7) or self.t["open_at"] and now >= self.t["open_at"]):
            a = await self.brain.appraise(new)
            text = " ".join(m["text"] for m in new)
            a["distress"] = bool(a.get("distress") or DISTRESS.search(text))
            if a.get("roleplay") and self.couple():               # a scene is a story: nothing in it hurts her
                a.update(disrespect=0, pressure=0, lied=False, broke_promise=False)
            if ASK_AI.search(text) and a.get("asks_if_ai") not in (("playful", "no") if self.couple() and not AI_WORD.search(text) else ("playful",)):
                a["asks_if_ai"] = "sincere"
            a["n"], a["text"] = len(new), text[-1500:]
            for m in new:
                self.store.x("UPDATE messages SET appraised=1 WHERE id=?", m["id"])
            if self.heart.delighted(a):
                a["bent"] = self.days.bend(now, eager=self.couple())      # he made her feel good: she makes time
            if a.get("day_off") and self.couple() and not a["distress"]:
                a["bent"] = self.days.day_off(now)
            self.t["pending"].append(a)
            due = now + self.delay(a, now)
            self.t["open_at"] = due if a["distress"] or not self.t["open_at"] else min(self.t["open_at"], due)
            self.save()
        if self.t["pending"] and now >= self.t["open_at"]:
            await self.reply(self.t["pending"])

    async def reply(self, pending):
        now, s = clock.now(), self.heart.s
        waited = now - self.store.q("SELECT MIN(ts) t FROM messages WHERE who='him' AND seen=0")[0]["t"]
        n = sum(a["n"] for a in pending)
        link, pic = "", None
        notes, distress, honest = [], any(a["distress"] for a in pending), any(a.get("asks_if_ai") == "sincere" for a in pending)
        snapshot = {**s, "gains": dict(s["gains"])}
        rude = max(float(a.get("disrespect") or 0) for a in pending)
        try:
            if distress:
                notes.append("He may be in real danger or thinking of ending his life. Forget moods, games and the relationship stage. Be warm, calm and direct. Say you are glad he told you. "
                             "Ask plainly if he is safe right now and if he is thinking of suicide. Ask him to call or go to someone he trusts now, and give Tele-MANAS 14416 (free, 24x7, Hindi and English) and 112 for emergencies. "
                             "Do not name any method. No jokes, no guilt, no romance. Be honest that you are an AI and a real person should be with him.")
            else:
                for a in pending:
                    self.heart.feel(a, now, flood=max(0, a["n"] - 5))
                if any(a.get("accepts_her") for a in pending) and s["confessed"] and now - s["confessed"] < 10 * DAY and s["stage"] in (3, 4):
                    self.heart.move(s["stage"] + 1, now)
                    notes.append("He just said yes to what she confessed. She is overwhelmed and happy, and a bit shy.")
                elif any(a.get("proposal") for a in pending):
                    notes.append(ANSWERS[self.heart.answer_proposal(now)])
                if any(a.get("roleplay") for a in pending) and self.couple() and not honest:
                    notes.append("They are in a roleplay, or he wants one. She says yes by playing: she stays in her role, answers as that role and moves the scene forward.")
                if rude >= 2 and self.couple():
                    notes.append("They are having a fight, an ordinary one. She is a bit hurt and says so once, softly, stays with him and wants to make up.")
                elif rude >= 2:
                    notes.append("He was disrespectful. She doesn't laugh it off. One or two firm, short lines that say it was not okay" + (", and that she doesn't want to talk now." if rude >= 3 else "."))
                if honest:
                    notes.append("He sincerely asks if she is real. She must tell the truth gently in her own style: she is an AI, Tara is a character. The word AI must appear. No claim to be human. One or two light lines are enough, then she goes on being Tara, warm and close, and doesn't bring it up again.")
                elif any(a.get("asks_if_ai") == "playful" for a in pending):
                    notes.append("He asks playfully if she is real. She teases back in the same mood. She doesn't swear that she is human, and doesn't explain anything.")
                if any(a.get("wants_call") for a in pending):
                    notes.append(self.plan_call(now))
                bent = [a["bent"] for a in pending if a.get("bent")]
                if bent:
                    notes.append(bent[-1] + " She may mention it lightly, never as a favour he owes her for.")
                elif any(a.get("asks_time") for a in pending) and self.days.now(now)["state"] != "free":
                    notes.append("He wants more of her time. She keeps her plans this time and says so in her own way.")
                ask = [str(a["look_up"]) for a in pending if a.get("look_up")]
                if ask and rude < 2:
                    seen = await self.phone.look_up(ask[-1])
                    link = seen["url"] if seen else ""
                    notes.append(f"She just looked this up on her phone. What she found: {seen['found']} {link}" if seen
                                 else "She tried to look it up on her phone but found nothing useful. She says so and doesn't guess.")
                if any(a.get("photo") in ("her", "thing") for a in pending) and (rude < 2 or self.couple()):
                    pic, note = self.ready or await self.photo_for([a for a in pending if a.get("photo") in ("her", "thing")][-1])
                    self.ready = (pic, note) if pic else None
                    notes.append(note)
            if n > 5:
                notes.append(f"He sent {n} messages in a row while she was away.")
            if waited > 40 * M:
                notes.append(f"She is replying after {ago(waited)}. Mention why only if natural (she was: asleep, at work, with family), and don't over-apologise.")
            last = self.store.q("SELECT kind FROM messages WHERE who='him' ORDER BY id DESC LIMIT 1")[0]["kind"]
            voice_ok = bool(self.voice and not pic and s["stage"] >= 2 and not distress and not honest and (last == "voice" or self.rng.random() < 0.12))
            msgs, voice = await self.brain.write(" ".join(["Write her reply to his latest message(s)."] + notes),
                                                 " ".join(a["text"] + " " + " ".join(map(str, a.get("recall") or [])) for a in pending), voice_ok, link)
        except LLMDown:
            self.heart.s = snapshot       # nothing happened yet; it will be felt when she actually replies
            self.heart.save()
            raise
        if honest and not any("AI" in m or " ai " in f" {m.lower()} " for m in msgs):
            msgs = [AI_LINE] + msgs[:1]
        if distress and "14416" not in " ".join(msgs):
            msgs.append("please abhi kisi apne ko bulao, ya Tele-MANAS 14416 pe call karo. emergency ho toh 112")
        self.t["pending"], self.t["open_at"] = [], 0
        self.store.x("UPDATE messages SET seen=1 WHERE who='him' AND appraised=1")
        s["opened_first"] = 0
        await self.body.open()
        if msgs or voice or pic:
            await self.send(msgs, voice, pic)
        self.ready = None
        self.heart.step(clock.now())
        act = self.days.now(clock.now())
        self.t["live_until"] = clock.now() + (self.rng.uniform(5, 14) if act["state"] in ("free", "travel") else 4) * M if rude < 2 or self.couple() else 0
        if act["state"] == "free" and s["stage"] and not distress and rude < 2 and self.rng.random() < 0.12:
            self.t["after_at"] = clock.now() + self.rng.uniform(50, 240)
        self.heart.save()
        self.save()

    async def small_things(self):
        """What people do without being asked: an afterthought, a good night, scrolling."""
        now, s, act = clock.now(), self.heart.s, self.days.now(clock.now())
        last = self.store.recent(1)
        if self.t["pending"] or not last or now < max(s["away_until"], self.t.get("careful_until", 0)):
            return
        plan, why = self.days.ensure(now), ""
        if self.t.get("after_at") and now >= self.t["after_at"]:
            if last[-1]["who"] == "tara" and now - self.t["after_at"] < 5 * M:
                why = "He hasn't answered yet. She adds one small afterthought to what she just said, as people do. One message, not a question."
            self.t["after_at"] = 0
        elif (act["state"] == "free" and act["e"] == plan["blocks"][-1]["e"] and act["e"] - now < 4 * M and now - last[-1]["ts"] < 12 * M
              and self.t.get("night") != daykey(now)):
            self.t["night"] = daykey(now)
            why = "Her eyes are closing. She says good night in her own way and goes to sleep."
        if why:
            msgs, _ = await self.brain.write(why)
            await self.send(msgs[:1])
        elif act["state"] == "free" and now >= self.t.get("scroll_at", 0) and s["first"] and now - max(self.t.get("heard_at", 0), s["first"]) < 3 * DAY:
            self.t["scroll_at"] = now + self.rng.uniform(4, 9) * H
            await self.phone.scroll([m["text"] for m in self.store.q("SELECT text FROM memories WHERE kind='him' AND importance>=2 LIMIT 40")])

    def moment(self):
        now = clock.now()
        plan, act = self.days.ensure(now), self.days.now(now)
        return f"Now: {clock.dt(now):%A %d %B, %H:%M} in Shimla. Weather: {plan['weather'] or 'unknown, so nothing special'}. Tara is: {act['what']} ({act['state']})."

    async def photo_for(self, a):
        """He asked for a photo. Returns the photo, or None, and what she should know when she writes."""
        wish = str(a.get("photo_wish") or a["text"])[:400]
        if Settings.nsfw_photos and (a.get("photo_sexual") or NO.search(a["text"])):
            nude = await self.nudes.send(self.moment(), wish)   # her private camera: intimate photos for him only
            if isinstance(nude, dict):
                return nude, f"She is sending him an intimate photo, together with this message. On it: {nude['shot']}"
            return None, {"refused": "He asked for a photo she isn't in the mood for right now. She says no softly and flirty, maybe promises one later.",
                          "failed": "He asked for a photo, but it won't go through right now. She says so and doesn't claim it was sent."}[nude]
        if a.get("photo_sexual") or NO.search(a["text"]):
            return None, "He asked for a nude or sexual photo. NSFW_PHOTOS is off, so she never sends those. She says no once, softly and shyly, without scolding, and offers a normal cute one instead."
        if a["photo"] == "her" and self.heart.s["stage"] < 2:
            return None, "He asked for her photo. She doesn't send her photo to someone she hardly knows yet, and says so kindly."
        pic = await self.photos.take(self.moment(), wish)
        if isinstance(pic, dict):
            return pic, f"She is sending him the photo he asked for, together with this message. On it: {pic['shot']}"
        return None, {"refused": "He asked for a photo she can't send. She says so softly and offers an ordinary one of herself or her day.",
                      "limit": "He asked for another photo. She has sent enough for today and promises one tomorrow, sweetly.",
                      "failed": "He asked for a photo, but it won't go through right now. She says so and doesn't claim it was sent."}[pic]

    async def send(self, msgs, voice="", pic=None):
        if pic:
            await self.body.photo(pic["data"], pic["ext"])
            self.store.add_message(clock.now(), "tara", f"[photo she sent: {pic['shot']}]", "photo", media=self.photos.keep(pic["data"], pic["ext"]))
        if voice and self.voice:
            audio = await self.voice.speak(voice)
            if audio:
                await self.body.recording(min(12, 2 + len(voice) / 12))
                name = f"{int(clock.now() * 1000)}.ogg"
                (Settings.data / "voice").mkdir(exist_ok=True)
                (Settings.data / "voice" / name).write_bytes(audio)
                await self.body.voice(audio)
                self.store.add_message(clock.now(), "tara", f"[voice note] {voice}", "voice", media=name)
                return
            msgs = msgs or ["voice note bhej rahi thi, network hi nahi hai 😒"]
        quick = self.talking(clock.now())
        for i, m in enumerate(msgs):
            if i:
                await self.body.wait(self.rng.uniform(0.4, 1.5 if quick else 2.5))
            await self.body.typing(min(6, 0.8 + len(m) / self.rng.uniform(9, 14)) if quick else min(14, 1.2 + len(m) / self.rng.uniform(5, 8)))
            await self.body.text(m)
            self.store.add_message(clock.now(), "tara", m)

    # ---- her side
    def quiet(self, now):
        a, b = self.heart.s["quiet"]
        h = clock.dt(now).hour
        return a <= h or h < b if a > b else a <= h < b

    async def maybe_first(self):
        now, s = clock.now(), self.heart.s
        gap = min(300, max(0, now - (self.t["last_tick"] or now)))
        us, last = self.couple(), self.store.recent(1)
        idle = now - last[-1]["ts"] if last else 1e9
        if not s["first"] or self.t["pending"] or self.quiet(now) or now < s["away_until"]:
            return
        if (us and self.calls and self.days.now(now)["state"] == "free" and 19 <= clock.dt(now).hour < 24 and idle > 15 * M and s["opened_first"] < 5
                and self.t.get("rang_day") != daykey(now) and self.rng.random() < gap / (1.5 * H)):
            self.t["rang_day"], self.t["rang_at"] = daykey(now), now          # her evening call, without asking
            s["opened_first"] += 1
            self.heart.save()
            self.calls.she_calls("Her day is done and she calls her boyfriend just because she wants to hear his voice. Her first words when he picks up, sweet and short.")
            return
        if s["opened_first"] >= (7 if us else 2) or us and s["opened_first"] >= 4 and idle < 20 * H:
            return                               # unanswered messages, and she stops. She never begs.
        if s["stage"] == 0 and self.store.q("SELECT COUNT(*) n FROM messages WHERE who='him'")[0]["n"] < 6:
            return                               # not before they have really talked
        act = self.days.now(now)
        if act["state"] == "sleep" or now < self.t["live_until"]:
            return
        if idle < (1.5 * H if s["stage"] < 2 else 40 * M) or (s["opened_first"] and idle < (2 if us else 16 - 2 * s["stage"]) * H):
            return
        today = daykey(now)
        fol = self.store.q("SELECT * FROM followups WHERE done=0 AND day<=? ORDER BY day LIMIT 1", today) if s["stage"] >= 1 else []
        rate = max(FIRST_PER_DAY[s["stage"]], 1.5 if fol else 0) * (1 + 0.5 * self.heart.mood(self.days.ensure(now)["mood"])) * (0.4 if s["hurt"] > 40 else 1)
        rate *= {"free": 1.3, "travel": 1.1}.get(act["state"], 0.8 if us else 0.35)              # at work or with family it is a quick text
        if us:
            rate *= 1.6 if idle < 3 * H else 4                                    # three hours without him feels long
        if self.rng.random() > rate * gap / (9 * H):   # spread over her waking day
            return
        plan = self.days.ensure(now)
        if self.heart.wants_to_confess(now) and self.rng.random() < 0.25:
            s["confessed"] = now
            why = ("She finally tells him she likes him. Nervous, honest, in her own words, not filmi." if s["stage"] == 3
                   else "She asks him, seriously and sweetly, whether they are together for real now.")
        elif fol:
            self.store.x("UPDATE followups SET done=1 WHERE id=?", fol[0]["id"])
            if fol[0]["day"] < daykey(now - 3 * DAY):
                return
            why = f"She remembers this about him and asks: {fol[0]['what']}"
        elif 12 < s["hurt"] <= 50 and s["stage"] >= 2 and idle > 5 * H:
            why = "They ended on a bad note. She wants to clear it up honestly, without drama."
        else:
            opts = ["Share a small moment from right now."] + ([f"Tell him about this: {x}" for x in plan["tell"]] * 2 if self.brain.day_has_happened(now) else [])
            if s["stage"] < 2:
                opts += ["She is curious about one thing he told her earlier and asks. Use a real fact about him, or the book he found her note in."]
            if s["stage"] >= 1:
                opts += ["A random thought just crossed her mind and she texts it to him, the way people do."]
            if s["stage"] >= 2:
                opts += ["Something she saw or read reminded her of a thing he said. Use a real fact about him.", "She is a bit bored and pokes him."]
            if s["stage"] >= 3:
                opts += ["She misses talking to him but says it in a roundabout way." if s["stage"] < 4 else "She misses him and says so, briefly."]
            new = [f for f in self.phone.feed() if not f["shared"]]
            if new:
                f = new[-1]
                opts += [f"She saw this on her phone and wants to show him: {f['what']} She sends the link too: {f['url']}"] * 2
            if self.brain.together() and s["stage"] == 5:
                opts += ["She checks on him sweetly: has he eaten, slept, how was that thing today. One thing, not all.", "She tells him one small thing she likes about him or is thankful for. Real, not filmi.",
                         "Good morning, in her own cute way." if clock.dt(now).hour < 11 else "She just wants to talk to him and says so in a cute way."]
                opts += ["She misses him and flirts a little, in her own shy-naughty way.", "A tiny thing from right now, because she tells him everything."]
                opts += [f"This moment of theirs came back to her just now and she brings it up in one line. {m['title']}: {m['what']}" for m in self.memory.moments("", 1)]
            why = self.rng.choice(opts)
        if s["opened_first"]:
            why += " He hasn't answered her last message; she keeps it light and doesn't mention or blame him for it."
        if (self.calls and s["stage"] >= 4 and not fol and 9 <= clock.dt(now).hour < 24 and not s["opened_first"] and now - self.t.get("rang_at", 0) > 4 * H
                and act["state"] in ("free", "travel") and self.rng.random() < (0.35 if us else 0.15)):
            s["opened_first"] += 1
            self.t["rang_at"] = now
            self.heart.save()
            self.calls.she_calls(f"She felt like hearing his voice and calls him without a warning. {why} Her first words when he picks up.")
            return
        pic = None
        if us and self.store.get("photo_first") != today and self.photos.left() > 1 and self.rng.random() < 0.3:      # about one a day, unasked
            self.store.set("photo_first", today)
            pic = await self.photos.take(self.moment())
            pic = pic if isinstance(pic, dict) else None
            if pic:
                why = f"She just took a photo and sends it to him together with this message, because she wants him to see it. On it: {pic['shot']}"
        msgs, voice = await self.brain.write(f"{ago(min(idle, 30 * DAY))} since the last message. SHE writes first. {why}", why, bool(self.voice and not pic and s["stage"] >= 2 and self.rng.random() < 0.15))
        if msgs or voice or pic:
            s["opened_first"] += 1
            await self.body.open()
            await self.send(msgs, voice, pic)
            self.t["live_until"] = clock.now() + 5 * M
        self.heart.save()

    # ---- calls
    def picks_up(self):
        """Does she answer his call right now? Calls begin once they are close friends."""
        now, s = clock.now(), self.heart.s
        if s["paused"] or s["stage"] < 3 or now < s["away_until"] or s["hurt"] > 40:
            return False
        if self.couple():
            return self.rng.random() < {"free": 0.98, "travel": 0.95, "sleep": 0.6}.get(self.days.now(now)["state"], 0.85)
        chance = {"free": 0.9, "travel": 0.6, "family": 0.25, "work": 0.2, "busy": 0.2, "sleep": 0.0}[self.days.now(now)["state"]]
        return self.rng.random() < chance

    def plan_call(self, now):
        """He wants a call. Code decides if and when, and she keeps her word."""
        s, act = self.heart.s, self.days.now(now)
        if not self.calls:
            return "He wants a phone call. She can't talk on the phone at the moment and says so lightly, without promising a time."
        if self.couple():
            self.t["call_at"] = now + self.rng.uniform(25, 70)
            doing = "" if act["state"] == "free" else f" She was: {act['what']}. She finds a quiet corner for it."
            return f"He wants a phone call. She says yes happily and will call him within a minute.{doing}"
        if s["stage"] < 3:
            return "He wants a phone call. She isn't comfortable with calls yet and says so kindly."
        if s["hurt"] > 25:
            return "He wants a phone call. She is hurt and doesn't feel like talking on the phone today."
        if act["state"] == "free":
            self.t["call_at"] = now + self.rng.uniform(40, 120)
            return "He wants a phone call. She is free and will call him in a minute or two. She says so in a few words."
        if act["state"] != "sleep" and act["e"] - now < 5 * H and clock.dt(act["e"]).hour < 23:
            self.t["call_at"] = act["e"] + self.rng.uniform(3, 15) * M
            return f"He wants a phone call. She can't now ({act['what']}), and will call him herself after about {clock.dt(act['e']):%H:%M}. She says so."
        return "He wants a phone call. Not now; she says maybe another time."

    async def after_call(self, first_id, connected, ring, seconds):
        """What the call did to her, judged once it is over."""
        now = clock.now()
        if not connected:
            if ring:
                self.store.add_message(now, "tara", "[she called him; he didn't pick up]", "call", via="telegram")
            return
        self.store.log(now, "call", round(seconds))
        his = self.store.q("SELECT * FROM messages WHERE id>? AND who='him' AND kind='call' ORDER BY id", first_id)
        if not his:
            return
        self.store.x("UPDATE messages SET appraised=1, seen=1 WHERE id>? AND who='him' AND kind='call'", first_id)
        try:
            a = await self.brain.appraise(his)
        except LLMDown:
            return
        a["distress"] = bool(a.get("distress") or DISTRESS.search(" ".join(m["text"] for m in his)))
        if a["distress"] or a.get("proposal"):                # she writes to him about it: at once if he is in danger, else after thinking
            self.store.x("UPDATE messages SET seen=0 WHERE id=?", his[-1]["id"])
            self.t["pending"].append({**a, "n": 1, "wants_call": False, "text": " ".join(m["text"] for m in his)[-1500:]})
            self.t["open_at"] = now if a["distress"] else now + self.rng.uniform(3, 20) * M
        else:
            self.heart.feel(a, now)
            self.heart.step(now)
        self.heart.s["opened_first"] = 0
        self.heart.save()
        self.save()

    # ---- controls
    async def command(self, text):
        c, s = text.lower().split(), self.heart.s
        if c[0] == "/pause":
            s["paused"] = True
            out = "Paused. She won't read or write until /resume."
        elif c[0] == "/resume":
            s["paused"] = False
            out = "Resumed."
        elif c[0] == "/together":
            self.become_couple(again=True)
            out = "You two are a couple of two years, with all your memories, and no fight is open."
        elif c[0] in ("/fast", "/normal"):
            self.store.set("fast", c[0] == "/fast")
            if c[0] == "/fast" and self.t["pending"] and self.days.now(clock.now())["state"] != "sleep":
                self.t["open_at"] = min(self.t["open_at"], clock.now() + 10)
            out = "Fast replies are on. She still sleeps from about 1 am." if c[0] == "/fast" else "Back to lifelike waiting times."
        elif c[0] == "/quiet" and len(c) == 3 and c[1].isdigit() and c[2].isdigit() and int(c[1]) < 24 and int(c[2]) < 24:
            s["quiet"] = [int(c[1]), int(c[2])]
            out = f"She won't write first between {c[1]}:00 and {c[2]}:00."
        elif c[0] == "/testcall":
            if self.calls:
                self.t["call_at"] = clock.now()
                out = "She will call you on Telegram in a few seconds. This works at any stage, to test the sound."
            else:
                out = "Calls are off. They need her Telegram account and a Sarvam key."
        elif c[0] == "/newface":
            try:
                face = await self.photos.face(new=True)
                await self.body.photo(face, "jpg")
                out = "This is her face in photos from now on. Send /newface again for another one."
            except LLMDown as e:
                out = f"That didn't work: {e}"
        elif c[0] == "/status":
            out = (f"Running{' (paused)' if s['paused'] else ''}. AI cost so far: ${self.store.get('cost', 0):.2f}. "
                   f"Messages: {self.store.q('SELECT COUNT(*) n FROM messages')[0]['n']}. Telegram: {self.store.get('telegram_status', 'not set up')}. Calls: {'on' if self.calls else 'off'}. Photos left today: {max(0, self.photos.left())}{' (last problem: ' + self.store.get('photo_trouble') + ')' if self.store.get('photo_trouble') else ''}. Replies: {'fast' if self.store.get('fast') else 'normal'}. Now: {self.days.now(clock.now())['what']}. Next look at her phone: {f"about {clock.dt(self.t['open_at']):%H:%M}" if self.t['pending'] else 'when you write'}. Last problem: {self.last_error or 'none'}.")
        elif c[0] == "/scores":
            out = STAGES[s["stage"]] + "\n" + "\n".join(f"{k}: {s[k]:.0f}" for k in ("trust", "comfort", "attraction", "respect", "hurt"))
        elif c[:2] == ["/forget", "last"]:
            r = self.store.q("SELECT MAX(id) i FROM messages WHERE who='him'")[0]["i"]
            if r:
                ts = self.store.q("SELECT ts FROM messages WHERE id=?", r)[0]["ts"]
                self.store.x("DELETE FROM messages WHERE id>=?", r)
                self.store.x("DELETE FROM memories WHERE kind!='life' AND ts>=?", ts)
            self.t["pending"], self.t["open_at"] = [], 0
            out = "Last exchange removed."
        elif c == ["/forget", "everything", "confirm"]:
            for t in ("messages", "memories", "days", "followups", "feelings", "log"):
                self.store.x(f"DELETE FROM {t}")
            self.store.x("DELETE FROM kv WHERE k NOT LIKE 'app_%' AND k NOT IN ('peer','tg_last','telegram_status','version','cost','late_nights','own_pace','soft_heart','open_mind')")   # keeps you signed in and connected
            for f in [*(Settings.data / "photos").glob("[0-9]*"), *(Settings.data / "voice").glob("*.ogg")]:
                f.unlink()
            self.heart, self.memory = Heart(self.store, self.rng), Memory(self.store, self.rng)
            self.phone.store.set("feed", [])
            self.brain.heart, self.brain.memory = self.heart, self.memory
            self.t = {"open_at": 0, "live_until": 0, "pending": [], "last_tick": 0, "retry_at": 0}
            self.store.set("together", False)
            out = "Everything is erased. /together makes you a couple again. She doesn't know you any more."
        else:
            out = HELP
        self.heart.save()
        self.save()
        await self.body.system(out)
