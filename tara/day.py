"""Her day. A new one is invented every morning, so there is no fixed timetable."""
import json
from datetime import datetime, timedelta
import httpx
from .config import TZ, clock

STATES = {"free", "work", "family", "busy", "travel"}
FESTIVALS = {
    "01-01": "New Year's Day", "01-13": "Lohri", "01-14": "Makar Sankranti (khichdi at home)", "01-26": "Republic Day", "04-15": "Himachal Day",
    "08-15": "Independence Day", "11-14": "her own birthday", "12-25": "Christmas; Christ Church on the Ridge is lit up and crowded",
    "12-31": "New Year's Eve, the Mall is packed with tourists",
    "2027-03-06": "Maha Shivratri", "2027-03-22": "Holi", "2027-04-07": "Chaitra Navratri begins (she keeps the fast)",
    "2027-04-15": "Ram Navami and Himachal Day", "2027-08-17": "Raksha Bandhan (Ayush)", "2027-08-25": "Janmashtami",
    "2027-10-01": "Navratri begins (she keeps the fast)", "2027-10-09": "Dussehra", "2027-10-18": "Karwa Chauth", "2027-10-29": "Diwali",
}


def daykey(ts):
    """Her day ends at 4 am."""
    return (clock.dt(ts) - timedelta(hours=4)).strftime("%Y-%m-%d")


def at(day, hhmm):
    h, m = map(int, hhmm.split(":"))
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(hhmm)
    d = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=TZ) + timedelta(hours=h, minutes=m)
    return (d + timedelta(days=1) if h < 4 else d).timestamp()


def fallback(day, rng):
    """Used when the AI can't be reached. Still random, still believable."""
    b = []
    add = lambda a, z, w, s: b.append({"from": a, "to": z, "what": w, "state": s})
    add(f"{rng.choice([6, 7, 7, 7]):02d}:{rng.randrange(0, 60, 5):02d}", "08:30", "chai, diya, getting ready", "free")
    if rng.random() < 0.22:
        add("08:30", "11:00", "washing clothes and helping Mummy", "busy")
        add("11:00", "13:30", rng.choice(["lying in the sun with a book", "at Ritika's place", "Lower Bazaar with Mummy"]), "free")
        add("13:30", "15:00", "lunch with family", "family")
        add("15:00", "19:30", rng.choice(["reading at home", "a walk to Lakkar Bazaar", "momos with Pema"]), "free")
    else:
        s, e = rng.choice([("09:30", "17:00"), ("11:00", "19:00"), ("12:30", "20:00")])
        add("08:30", s, "breakfast, then bus and walk to the café", "travel")
        add(s, "14:00", "café shift, billing and coffee", "work")
        add("14:00", "14:40", "late lunch, feeding Bhutto", "free")
        add("14:40", e, "café shift, arranging books", "work")
        add(e, f"{int(e[:2]) + 1}:{e[3:]}", "walking home", "travel")
    add("21:00", "21:50", "dinner at home", "family")
    add("21:50", f"23:{rng.randrange(0, 59, 5):02d}", "in bed with her phone or a book", "free")
    return {"mood": round(rng.uniform(-0.5, 0.7), 2), "blocks": b, "weather": "",
            "happenings": [rng.choice(["Bhutto stole a customer's patty", "a tourist asked for 'the Instagram coffee'", "the bus was late again",
                                       "a little girl bought a book with coins", "Papa was in a rare good mood", "the power went for two hours"])]}


def clean(plan, day, rng):
    """Never trust a generated plan blindly: fix order and overlaps, drop nonsense."""
    out = []
    for b in plan.get("blocks") or []:
        try:
            s, e = at(day, b["from"]), at(day, b["to"])
            if b["state"] not in STATES:
                continue
        except (KeyError, ValueError, TypeError, AttributeError):
            continue
        if out:
            s = max(s, out[-1]["e"])
        if e > s:
            out.append({"s": s, "e": e, "what": str(b.get("what", ""))[:160], "state": b["state"]})
    bed = at(day, "00:45") + rng.randrange(0, 35) * 60           # she is a night owl: awake until about 1 am
    if out and out[-1]["e"] < bed:
        if out[-1]["state"] == "free":
            out[-1]["e"] = bed
        else:
            out.append({"s": out[-1]["e"], "e": bed, "what": "in bed with her phone", "state": "free"})
    if len(out) < 4 or not any(b["state"] == "free" for b in out):
        return clean(fallback(day, rng), day, rng)
    try:
        mood = max(-1.0, min(1.0, float(plan.get("mood", 0))))
    except (TypeError, ValueError):
        mood = 0.0
    lst = lambda k: [str(x)[:200] for x in plan[k] if x][:3] if isinstance(plan.get(k), list) else []
    return {"mood": mood, "weather": str(plan.get("weather") or "")[:120], "blocks": out,
            "happenings": lst("happenings"), "tell": lst("want_to_tell") or lst("happenings")}


async def weather():
    """Real Shimla weather, so when she says it's snowing, it is."""
    try:
        async with httpx.AsyncClient(timeout=10) as c:
            r = await c.get("https://api.open-meteo.com/v1/forecast", params={
                "latitude": 31.104, "longitude": 77.173, "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,snowfall_sum",
                "timezone": "Asia/Kolkata", "forecast_days": 1})
            d = r.json()["daily"]
        return f"{d['temperature_2m_min'][0]:.0f} to {d['temperature_2m_max'][0]:.0f}°C, precipitation {d['precipitation_sum'][0]:.0f} mm, snow {d['snowfall_sum'][0]:.0f} cm"
    except Exception:
        return ""


class Days:
    def __init__(self, store, rng):
        self.store, self.rng = store, rng

    def plan(self, ts):
        r = self.store.q("SELECT plan FROM days WHERE day=?", daykey(ts))
        return json.loads(r[0]["plan"]) if r and r[0]["plan"] else None

    def save(self, day, plan):
        self.store.x("INSERT INTO days(day,plan) VALUES(?,?) ON CONFLICT(day) DO UPDATE SET plan=excluded.plan", day, json.dumps(plan, ensure_ascii=False))

    def ensure(self, ts):
        p = self.plan(ts)
        if not p:
            p = clean(fallback(daykey(ts), self.rng), daykey(ts), self.rng)
            self.save(daykey(ts), p)
        return p

    def stay_up(self, ts):
        """Gives a plan made by an older version the later bedtime."""
        p, bed = self.ensure(ts), at(daykey(ts), "01:00")
        if p["blocks"][-1]["e"] < bed:
            p["blocks"].append({"s": max(p["blocks"][-1]["e"], min(ts, bed - 60)), "e": bed, "what": "in bed with her phone", "state": "free"})
            self.save(daykey(ts), p)

    def now(self, ts):
        """What she is doing: {'state','what','e' (when it ends)}"""
        b = self.ensure(ts)["blocks"]
        if ts < b[0]["s"]:
            return {"state": "sleep", "what": "asleep", "e": b[0]["s"]}
        if ts >= b[-1]["e"]:
            return {"state": "sleep", "what": "asleep", "e": at(daykey(ts + 86400), "07:10")}
        for x in b:
            if ts < x["s"]:
                return {"state": "free", "what": "nothing much", "e": x["s"]}
            if ts < x["e"]:
                return x

    def bend(self, ts, eager=False):
        """She changes her plans for him: a break, a later dinner, a later night. At most three times a day, or ten when eager. Returns what she did, or ''."""
        p, act, u = self.ensure(ts), self.now(ts), self.rng.uniform
        b, day, note = p["blocks"], daykey(ts), ""
        act = next((x for x in b if x == act), act)       # the same block inside this plan, so changes are saved
        if p.get("bent", 0) >= (10 if eager else 3):
            return ""
        latest = at(day, "03:30" if eager else "02:15")
        after = [x for x in b if x["s"] > ts]
        if act["state"] == "sleep":
            if b[-1]["e"] <= ts < min(b[-1]["e"] + (10800 if eager else 5400), latest):
                b.append({"s": ts, "e": min(latest, ts + u(20, 45) * 60), "what": "awake in bed, texting him instead of sleeping", "state": "free"})
                note = "She was already in bed with the light off, but stays up a little for him."
        elif act["state"] in ("work", "busy", "family"):
            left = act["e"] - ts
            if left > 900 and self.rng.random() < (1 if eager else 0) + {"work": 0.8, "busy": 0.9, "family": 0.65}[act["state"]]:
                i, stop = b.index(act), ts + min(left - 120, u(12, 25) * 60)
                b[i:i + 1] = [{**act, "e": ts}, {"s": ts, "e": stop, "what": f"a short break from this: {act['what']}", "state": "free"}, {**act, "s": stop}]
                note = f"She was in the middle of this: {act['what']}. She took a short break to talk to him."
        elif act["state"] == "free" and not after and act["e"] - ts < 4500 and act["e"] < latest:
            act["e"] = min(latest, act["e"] + u(30, 60) * 60)
            note = "It is late and she planned to sleep soon, but she stays up longer for him."
        elif act["state"] == "free" and after and after[0]["state"] in ("busy", "family") and after[0]["s"] - ts < 2400 and after[0]["e"] - after[0]["s"] > 1800:
            nxt = after[0]
            wait = min(u(15, 35) * 60, nxt["e"] - nxt["s"] - 900)
            if act in b:
                act["e"] = nxt["s"] + wait
            nxt["s"] += wait
            note = f"She should start this soon: {nxt['what']}. She pushed it back a little to keep talking to him."
        if note:
            p["bent"] = p.get("bent", 0) + 1
            p["blocks"] = [x for x in b if x["e"] > x["s"]]
            self.save(day, p)
        return note

    def day_off(self, ts):
        """He asked for her day: everything left of it becomes free."""
        p, n = self.ensure(ts), 0
        for x in list(p["blocks"]):
            if x["e"] > ts and x["state"] in ("work", "busy", "travel", "family"):
                n += 1
                i = p["blocks"].index(x)
                new = {**x, "s": max(ts, x["s"]), "state": "free", "what": f"free for him; she got out of this: {x['what']}"}
                p["blocks"][i:i + 1] = ([{**x, "e": ts}] if x["s"] < ts else []) + [new]
        if n:
            self.save(daykey(ts), p)
        return "She cancelled what was left of her plans today to be with him, and tells him so happily." if n else "She is free today anyway, and tells him she is all his."

    def festival(self, day):
        return FESTIVALS.get(day) or FESTIVALS.get(day[5:]) or ""
