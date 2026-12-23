"""SQLite storage. Everything Tara knows lives in one file. The tables are described in db/migrations."""
import json, sqlite3, time
from pathlib import Path
from .config import ROOT

MIGRATIONS = ROOT / "db" / "migrations"


class Store:
    def __init__(self, path):
        self.path = str(path)
        self.db = sqlite3.connect(self.path, timeout=15)
        self.db.row_factory = sqlite3.Row
        self.migrate()
        self.db.execute("PRAGMA journal_mode=WAL")

    def version(self):
        return self.db.execute("PRAGMA user_version").fetchone()[0]

    def migrate(self, folder=MIGRATIONS):
        """Runs each new numbered file once, in order. A file that fails is undone completely."""
        done = []
        for f in sorted(folder.glob("[0-9]*.sql")):
            n = int(f.name.split("_")[0])
            if n <= self.version():
                continue
            try:
                self.db.executescript(f"BEGIN;\n{f.read_text(encoding='utf-8')}\nPRAGMA user_version={n};\nCOMMIT;")
            except sqlite3.Error:
                if self.db.in_transaction:
                    self.db.rollback()
                raise
            done.append(f.name)
        return done

    def q(self, sql, *a):
        return [dict(r) for r in self.db.execute(sql, a)]

    def x(self, sql, *a):
        c = self.db.execute(sql, a)
        self.db.commit()
        return c

    def get(self, k, default=None):
        r = self.q("SELECT v FROM kv WHERE k=?", k)
        return json.loads(r[0]["v"]) if r else default

    def set(self, k, v):
        self.x("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", k, json.dumps(v, ensure_ascii=False))

    def add_message(self, ts, who, text, kind="text", ext_id=None, via="web", media=None):
        """Returns False for a message that is already stored (Telegram can deliver one twice)."""
        done = 1 if who == "tara" else 0
        c = self.x("INSERT OR IGNORE INTO messages(ts,who,text,kind,ext_id,appraised,seen,via,media) VALUES(?,?,?,?,?,?,?,?,?)",
                   ts, who, text, kind, ext_id, done, done, via, media)
        return c.rowcount == 1

    def recent(self, n=30):
        return self.q("SELECT * FROM messages ORDER BY id DESC LIMIT ?", n)[::-1]

    def log(self, ts, what, detail=""):
        self.x("INSERT INTO log VALUES(?,?,?)", ts, what, json.dumps(detail, ensure_ascii=False))

    def seed(self):
        """Loads her past and her people from db/seed. Edited files are picked up at the next start; what she already told you is kept."""
        life = json.loads((ROOT / "db/seed/life.json").read_text(encoding="utf-8"))
        have = {m["text"] for m in self.q("SELECT text FROM memories WHERE kind='life'")}
        for m in life:
            if m["text"] in have:
                self.db.execute("UPDATE memories SET feeling=?, importance=?, stage=? WHERE kind='life' AND text=?", (m["feeling"], m.get("importance", 4), m["stage"], m["text"]))
            else:
                self.db.execute("INSERT INTO memories(ts,kind,text,feeling,importance,stage) VALUES(0,'life',?,?,?,?)", (m["text"], m["feeling"], m.get("importance", 4), m["stage"]))
        for gone in have - {m["text"] for m in life}:
            self.db.execute("DELETE FROM memories WHERE kind='life' AND text=?", (gone,))
        ours = json.loads((ROOT / "db/seed/together.json").read_text(encoding="utf-8"))["moments"]
        for m in ours:
            self.db.execute("""INSERT INTO moments(title,day,what,feeling,tone,importance) VALUES(:title,:day,:what,:feeling,:tone,:importance)
                ON CONFLICT(title) DO UPDATE SET day=excluded.day, what=excluded.what, feeling=excluded.feeling, tone=excluded.tone, importance=excluded.importance""", m)
        self.db.execute(f"DELETE FROM moments WHERE title NOT IN ({','.join('?' * len(ours))})", [m["title"] for m in ours])
        self.db.execute("DELETE FROM people")
        for p in json.loads((ROOT / "db/seed/people.json").read_text(encoding="utf-8")):
            self.db.execute("INSERT INTO people(name,relation,about,feeling,aka,stage) VALUES(:name,:relation,:about,:feeling,:aka,:stage)", p)
        self.db.commit()

    def backup(self, name=None, keep=7):
        """A daily copy in data/backups; the last seven are kept."""
        if self.path == ":memory:":
            return
        d = Path(self.path).parent / "backups"
        d.mkdir(exist_ok=True)
        path = d / (name or time.strftime("tara-%Y%m%d.db"))
        out = sqlite3.connect(path)
        self.db.backup(out)
        out.close()
        for old in sorted(d.glob("tara-*.db"))[:-keep]:
            old.unlink()
        return path
