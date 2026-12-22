-- Tara's core memory. IF NOT EXISTS lets an older Tara database be upgraded in place.

-- Small pieces of state: her heart (trust, comfort...), timing, today's date, AI cost.
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);

-- Every message, from both sides. appraised = she has judged how it felt; seen = she has opened it (blue ticks).
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, ts REAL, who TEXT, text TEXT, kind TEXT DEFAULT 'text',
  ext_id TEXT UNIQUE, appraised INTEGER DEFAULT 0, seen INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS m_ts ON messages(ts);

-- What she remembers. kind: life (her past), him (facts about you), us (shared moments), me (what she told you), view (her opinion of you).
-- stage = how close you must be before she shares it; told = she has already mentioned it.
CREATE TABLE IF NOT EXISTS memories(
  id INTEGER PRIMARY KEY, ts REAL, kind TEXT, text TEXT, feeling TEXT DEFAULT '',
  importance REAL DEFAULT 3, stage INTEGER DEFAULT 0, told INTEGER DEFAULT 0, last_used REAL DEFAULT 0);

-- Her days: the plan invented each morning and the summary written while she sleeps.
CREATE TABLE IF NOT EXISTS days(day TEXT PRIMARY KEY, plan TEXT, summary TEXT);

-- Things in your life she wants to ask about on a certain date.
CREATE TABLE IF NOT EXISTS followups(id INTEGER PRIMARY KEY, day TEXT, what TEXT, done INTEGER DEFAULT 0);

-- Milestones and problems, for debugging.
CREATE TABLE IF NOT EXISTS log(ts REAL, what TEXT, detail TEXT);
