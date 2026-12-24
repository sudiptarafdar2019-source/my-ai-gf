"""Her feelings and the relationship. Plain code with no AI, so she can't be talked into a 'yes'."""
import re
from .config import clock

STAGES = ["stranger", "acquaintance", "friend", "close friend", "romantic", "partner"]
DAY = 86400
# What must be true before a stage can begin (days = days since his first message).
NEED = {
    1: dict(trust=10, comfort=18, days=0, active=1),
    2: dict(trust=22, comfort=34, days=2, active=3, remembered=1),
    3: dict(trust=40, comfort=50, respect=50, days=10, active=7, max_hurt=20),
    4: dict(trust=54, comfort=58, attraction=52, respect=54, days=14, active=10, max_hurt=15),
    5: dict(trust=64, comfort=64, attraction=62, respect=60, days=28, active=18, max_hurt=12),
}
DAILY_CAP = dict(trust=5, comfort=8, attraction=4.5, respect=4)

NEW = dict(
    trust=8.0, comfort=12.0, attraction=4.0, respect=40.0, hurt=0.0,
    fast=0.0, slow=0.15, updated=0.0, stage=0, stage_since=0.0, first=0.0,
    active_days=[], gains={}, remembered=0, away_until=0.0, last_proposal=0.0,
    confessed=0.0, opened_first=0, paused=False, quiet=[1, 8],
)


def clamp(x, lo=0.0, hi=100.0):
    return max(lo, min(hi, x))


class Heart:
    def __init__(self, store, rng):
        self.store, self.rng = store, rng
        self.s = {**NEW, **(store.get("heart") or {})}

    def save(self):
        self.store.set("heart", self.s)

    def together(self, met, since):
        """They are a couple of two years: deep trust, no hurt."""
        now = clock.now()
        self.s.update(stage=5, stage_since=since, first=met, trust=86.0, comfort=90.0, attraction=84.0, respect=84.0, hurt=0.0, fast=0.3, slow=0.35, updated=now,
                      remembered=max(30, self.s["remembered"]), away_until=0.0, last_proposal=0.0, confessed=since, opened_first=0,
                      active_days=[clock.dt(now - i * DAY).strftime("%Y-%m-%d") for i in range(60, 0, -1)])
        self.store.log(now, "together", STAGES[5])
        self.save()

    # ---- time passing
    def drift(self, now=None):
        s, now = self.s, now or clock.now()
        if s["updated"]:
            h = max(0, (now - s["updated"]) / 3600)
            s["fast"] *= 0.5 ** (h / 2)                       # a sharp feeling fades in hours
            s["slow"] = 0.15 + (s["slow"] - 0.15) * 0.5 ** (h / 30)  # a mood lasts days
            s["hurt"] = s["hurt"] * 0.5 ** (h / 1.5) if self.store.get("together") else clamp(s["hurt"] - 2.0 * h / 24)     # a couple gets over it in hours
        s["updated"] = now

    def days(self, now=None):
        return ((now or clock.now()) - self.s["first"]) / DAY if self.s["first"] else 0

    # ---- what he said lands on her
    def feel(self, a, now=None, flood=0):
        """a = the appraisal of his messages: each trait scored 0-3."""
        now = now or clock.now()
        self.drift(now)
        s = self.s
        s["first"] = s["first"] or now
        today = clock.dt(now).strftime("%Y-%m-%d")
        if s["gains"].get("day") != today:
            s["gains"] = {"day": today}
        if today not in s["active_days"]:
            s["active_days"] = (s["active_days"] + [today])[-400:]

        g = lambda k: clamp(float(a.get(k) or 0), 0, 3)
        rem = 1 if a.get("remembered") else 0
        kind, fun, effort, honest = g("kindness"), g("humor"), g("effort"), g("honesty")
        push, rude, sorry = g("pressure"), g("disrespect"), g("apology")
        lie, broke = bool(a.get("lied")), bool(a.get("broke_promise"))
        if rude or push >= 2:
            kind = fun = effort = 0        # sweet words around an insult don't count
        s["remembered"] += rem
        early = 0.35 if s["trust"] < 20 else 1

        couple = bool(self.store.get("together"))
        if couple:                         # two years of love: insisting is normal and a fight is only a fight
            push, flood, rude_hurts = 0, 0, 0.2
        else:
            rude_hurts = 1

        up = dict(
            trust=0.7 * honest + 0.45 * kind + 1.8 * rem + (1.2 if a.get("accepts_no") else 0) + (0.6 * sorry if s["hurt"] > 5 else 0),
            comfort=0.8 * kind + 0.8 * fun + 0.6 * effort + 1.0 * rem,
            attraction=(0.6 * fun + 0.6 * effort + 0.3 * kind + 1.4 * rem) * early,
            respect=0.35 * kind + 0.4 * honest + (2.5 if a.get("accepts_no") else 0),
        )
        for k, v in up.items():
            room = DAILY_CAP[k] - s["gains"].get(k, 0)
            v = max(0, min(v * (1 - s[k] / 125), room))
            s["gains"][k] = s["gains"].get(k, 0) + v
            s[k] = clamp(s[k] + v)

        down = dict(
            trust=5 * rude + 12 * lie + 6 * broke,
            comfort=2.5 * push + 6 * rude + 0.8 * flood,
            attraction=2 * push + 5 * rude + 4 * lie + 0.4 * flood,
            respect=2.5 * push + 8 * rude + 5 * lie,
        )
        for k, v in down.items():
            s[k] = clamp(s[k] - v * rude_hurts)
        close = 0.6 + s["stage"] * 0.15    # closer people can hurt her more
        if couple:
            s["hurt"] = clamp(s["hurt"] + 5 * max(0, rude - 1) + 5 * lie - 20 * sorry - 8 * kind - 6 * fun, 0, 20)      # harsh words alone leave no mark
        else:
            s["hurt"] = clamp(s["hurt"] + close * (7 * rude + 2 * max(0, push - 1) + 10 * lie + 8 * broke) - 5 * sorry - (1.5 * kind if s["hurt"] else 0))

        hit = clamp(float(a.get("valence") or 0), -2, 2) / 2
        if rude:
            hit = -0.15 * rude if couple else -1
        s["fast"] = clamp(s["fast"] * 0.5 + hit, -1, 1)
        s["slow"] = clamp(s["slow"] + hit * 0.12, -1, 1)
        if rude >= 3 and not couple:
            s["away_until"] = now + self.rng.uniform(16, 40) * 3600
        self.store.x("INSERT INTO feelings VALUES(?,?,?,?,?,?,?,?)", now, s["stage"], self.mood(),
                     *(s[k] for k in ("trust", "comfort", "attraction", "respect", "hurt")))
        self.save()

    def delighted(self, a):
        """Did he make her feel good enough to change her plans for him?"""
        s, g = self.s, lambda k: clamp(float(a.get(k) or 0), 0, 3)
        if self.store.get("together"):
            return not a.get("distress") and (bool(a.get("asks_time")) or g("kindness") + g("humor") + g("effort") >= 3)
        if a.get("distress") or g("disrespect") or g("pressure") >= 2 or s["hurt"] > 15 or s["paused"]:
            return False
        joy = g("kindness") + g("humor") + g("effort") + g("honesty") + (3 if a.get("remembered") else 0) + max(0, float(a.get("valence") or 0))
        return joy >= 5.5 - 0.6 * s["stage"] - (1.5 if a.get("asks_time") else 0)

    # ---- the relationship
    def ready(self, stage, slack=0, now=None):
        n, s = NEED[stage], self.s
        return (all(s[k] >= n[k] - slack for k in ("trust", "comfort", "attraction", "respect") if k in n)
                and self.days(now) >= n["days"] and len(s["active_days"]) >= n["active"]
                and s["remembered"] >= n.get("remembered", 0) and s["hurt"] <= n.get("max_hurt", 35) + slack)

    def move(self, stage, now=None):
        old, self.s["stage"] = self.s["stage"], stage
        self.s["stage_since"] = now or clock.now()
        self.store.log(self.s["stage_since"], "stage", [STAGES[old], STAGES[stage]])
        self.save()
        return STAGES[stage]

    def step(self, now=None):
        """Friendship grows by itself. Romance never does: that needs a question and a 'yes'."""
        s = self.s
        if self.store.get("together"):
            return                             # a fight never changes what they are
        st = s["stage"]
        n = NEED.get(st, {})
        broken = st and (s["hurt"] > 65 or any(s[k] < n[k] - 14 for k in ("trust", "comfort", "respect", "attraction") if k in n))
        if broken:
            return self.move(st - 1, now)
        if st < 3 and self.ready(st + 1, now=now):
            return self.move(st + 1, now)

    def answer_proposal(self, now=None):
        """yes / not_yet / no_friends / no_distance"""
        now, s = now or clock.now(), self.s
        again = s["last_proposal"] and now - s["last_proposal"] < 7 * DAY
        s["last_proposal"] = now
        if again:
            s["comfort"], s["attraction"], s["respect"] = clamp(s["comfort"] - 5), clamp(s["attraction"] - 4), clamp(s["respect"] - 4)
        target = min(5, max(4, s["stage"] + 1))
        if s["hurt"] > 30 or s["respect"] < 30:
            ans = "no_distance"
        elif s["stage"] == 5:
            ans = "already"
        elif s["stage"] >= 3 and self.ready(target, now=now) and self.mood() > -0.3 and self.rng.random() < 0.85:
            ans = "yes"
            self.move(target, now)
        elif s["stage"] >= 3 or (s["stage"] == 2 and s["attraction"] > 38):
            ans = "not_yet"
        else:
            ans = "no_friends"
        self.store.log(now, "proposal", ans)
        self.save()
        return ans

    def wants_to_confess(self, now=None):
        s, now = self.s, now or clock.now()
        t = s["stage"] + 1
        return s["stage"] in (3, 4) and self.ready(t, slack=-3, now=now) and now - s["confessed"] > 20 * DAY and now - s["stage_since"] > 4 * DAY

    # ---- in words, for the writer
    def mood(self, day_mood=0.0):
        s = self.s
        return clamp(0.6 * s["fast"] + s["slow"] + 0.35 * day_mood - s["hurt"] / 120, -1, 1)

    def words(self, day_mood=0.0, couple=False):
        s, m = self.s, self.mood(day_mood)
        mood = ("very low" if m < -0.55 else "low, a bit irritable" if m < -0.2 else "flat, ordinary" if m < 0.1
                else "fairly good" if m < 0.45 else "happy and playful")
        out = [f"Mood right now: {mood}."]
        if couple:
            return "Mood right now: " + mood.replace("irritable", "needy") + ". With him she stays sweet in any mood."
        if s["hurt"] > 40:
            out.append("She is deeply hurt by him. Short, dry replies. She says it if he asks sincerely. She does not pretend all is fine.")
        elif s["hurt"] > 15:
            out.append("She is still a little hurt by him. Fewer emojis, slightly guarded. A sincere apology would help.")
        if s["comfort"] < 25:
            out.append("Not comfortable with him yet: careful, keeps things light.")
        if s["trust"] < 30:
            out.append("Doesn't fully trust him. Doesn't share private things.")
        if s["stage"] >= 2 and s["attraction"] > 45:
            out.append("She likes him more than she would admit." if s["stage"] < 4 else "She is drawn to him and enjoys showing it in small ways.")
        return " ".join(out)


# ---- safety nets that don't depend on the AI model
DISTRESS = re.compile(r"suicid|kill myself|end my life|want to die|self.?harm|hurt myself|khudkushi|khud ?kushi|aatmahatya|"
                      r"mar(na)? ?jaana? (chahta|chahti|hai mujhe)|marna chaht|jeena nahi (chaht|hai)|jeene ka man nahi|"
                      r"apni jaan (le|de)|khatam kar (lu|du|loon|doon)n? (khud|apne)|आत्महत्या|मरना चाहत|जीना नहीं", re.I)
ASK_AI = re.compile(r"\b(are|r) (you|u) (an? )?(real|ai|bot|robot|human|chatbot)|\b(tum|aap|tu)\b[^?]{0,25}\b(ai|bot|robot|chatbot|insaan|asli|real)\b[^?]{0,12}(ho|hai|hain|h|ladki)\b|(real|asli) (ho|ladki|insaan)", re.I)
AI_WORD = re.compile(r"\b(ai|bot|robot|chatbot)\b", re.I)      # with this in the question there is no doubt what he means
MONEY = re.compile(r"(paise|paisa|money|rupa?ye|rs\.?|₹)\s*\w{0,8}\s*(bhej|send|transfer|de do|dedo|udhaar)|upi id|(gpay|paytm|phonepe) (kar|pe)|recharge kar(a|wa)? ?d", re.I)
