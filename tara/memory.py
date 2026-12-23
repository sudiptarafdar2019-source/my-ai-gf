"""Her memory: life story (locked by relationship stage), facts about him, shared moments. Small things fade."""
import math, re
from .config import clock

STOP = set("the a an and or but to of in on at is was are be it this that he she his her him i you me my your with for as not no so if "
           "hai hain ho tha thi the ka ki ke ko se me mein main mai tum aap kya kuch nahi haan aur bhi toh to par wo woh ye yeh ek hi na".split())


def words(t):
    return {w[:6] for w in re.findall(r"[a-z\u0900-\u097f]{3,}", t.lower()) if w not in STOP}


class Memory:
    def __init__(self, store, rng):
        self.store, self.rng = store, rng
        store.seed()

    def add(self, kind, text, feeling="", importance=3, now=None):
        """kind: him (facts about him), me (things she said about herself), us (shared moments), view (her opinion of him)"""
        text = str(text or "").strip()[:400]
        if not text:
            return
        try:
            importance = max(1, min(5, float(importance or 3)))
        except (TypeError, ValueError):
            importance = 3
        w = words(text)
        for m in self.store.q("SELECT id,text FROM memories WHERE kind=?", kind):
            o = words(m["text"])
            if w and o and len(w & o) / len(w | o) > 0.75:   # same thing again: strengthen it
                self.store.x("UPDATE memories SET ts=?, importance=MIN(5, importance+0.3) WHERE id=?", now or clock.now(), m["id"])
                return
        self.store.x("INSERT INTO memories(ts,kind,text,feeling,importance) VALUES(?,?,?,?,?)",
                     now or clock.now(), kind, text, str(feeling or ""), importance)

    def recall(self, query, stage, n=12, now=None):
        now, q = now or clock.now(), words(query)
        rows = self.store.q("SELECT * FROM memories WHERE stage<=?", stage)
        df = {}
        for m in rows:
            for w in words(m["text"] + " " + m["feeling"]):
                df[w] = df.get(w, 0) + 1

        def score(m):
            hit = sum(math.log(1 + len(rows) / df[w]) for w in q & words(m["text"] + " " + m["feeling"]))
            fresh = math.exp(-(now - m["ts"]) / 86400 / 20) if m["ts"] else 0
            return 1.4 * hit + 0.35 * m["importance"] + 1.2 * fresh + (0.8 if m["kind"] == "him" else 0) + self.rng.random() * 0.4
        top = sorted(rows, key=score, reverse=True)[:n]
        for m in top:
            self.store.db.execute("UPDATE memories SET last_used=? WHERE id=?", (now, m["id"]))
        self.store.db.commit()
        return top

    def moments(self, query, n=6, now=None):
        """Scenes from their two years: the ones this chat touches, the big ones, and any whose date is near."""
        now, q = now or clock.now(), words(query)
        today = clock.dt(now)

        def score(m):
            hit = len(q & words(f"{m['title']} {m['what']} {m['feeling']} {m['tone']}"))
            near = abs(today.timetuple().tm_yday - (int(m["day"][5:7]) - 1) * 30.44 - int(m["day"][8:])) <= 2.5
            tired = 1.5 if now - m["last_used"] < 2 * 86400 and not hit else 0      # not the same memory every time
            return 2 * hit + 0.3 * m["importance"] + (2 if near else 0) - tired + self.rng.random() * 1.2
        top = sorted(self.store.q("SELECT * FROM moments WHERE day<=?", today.strftime("%Y-%m-%d")), key=score, reverse=True)[:n]
        for m in top:
            self.store.x("UPDATE moments SET last_used=? WHERE title=?", now, m["title"])
        return sorted(top, key=lambda m: m["day"])

    def people(self, query, stage):
        """The people he is talking about, if she is close enough to him to speak of them."""
        q = set(re.findall(r"[a-z]+", query.lower()))
        return [p for p in self.store.q("SELECT * FROM people WHERE stage<=? ORDER BY stage", stage)
                if q & set(f"{p['name']} {p['aka']}".lower().split())][:4]

    def fade(self, now=None):
        now = now or clock.now()
        self.store.x("DELETE FROM memories WHERE kind!='life' AND importance<2.5 AND ts<? AND last_used<?", now - 45 * 86400, now - 20 * 86400)
