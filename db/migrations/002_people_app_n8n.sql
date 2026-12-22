-- The people in her life: family, friends, and the ones who hurt her.
CREATE TABLE people(
  name TEXT PRIMARY KEY, relation TEXT NOT NULL, about TEXT NOT NULL, feeling TEXT NOT NULL,
  aka TEXT NOT NULL DEFAULT '', stage INTEGER NOT NULL DEFAULT 0);

-- How her feelings moved over time, one row per reply.
CREATE TABLE feelings(
  ts REAL NOT NULL, stage INTEGER NOT NULL, mood REAL NOT NULL,
  trust REAL NOT NULL, comfort REAL NOT NULL, attraction REAL NOT NULL, respect REAL NOT NULL, hurt REAL NOT NULL);
CREATE INDEX feelings_ts ON feelings(ts);

-- News that n8n tells her. used = she has already written to you about it.
CREATE TABLE events(id INTEGER PRIMARY KEY, ts REAL NOT NULL, text TEXT NOT NULL, used INTEGER NOT NULL DEFAULT 0);

-- Phones that get a notification when she writes.
CREATE TABLE devices(endpoint TEXT PRIMARY KEY, sub TEXT NOT NULL, added REAL NOT NULL);

-- via: which app a message came from ('web' or 'telegram'), so she answers in the same place. media: voice note file name.
ALTER TABLE messages ADD COLUMN via TEXT NOT NULL DEFAULT 'telegram';
ALTER TABLE messages ADD COLUMN media TEXT;
