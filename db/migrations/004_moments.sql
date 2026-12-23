-- The two years she and he have been together. Loaded from db/seed/together.json, used only when kv 'together' is on.
-- tone: love, good, funny, fight, bad. last_used stops her from repeating the same memory.
CREATE TABLE moments(
  title TEXT PRIMARY KEY, day TEXT NOT NULL, what TEXT NOT NULL, feeling TEXT NOT NULL,
  tone TEXT NOT NULL, importance REAL NOT NULL DEFAULT 3, last_used REAL NOT NULL DEFAULT 0);
CREATE INDEX moments_day ON moments(day);
