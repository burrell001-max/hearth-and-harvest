-- Hearth & Harvest newsletter list. Kept separate from every other site.
CREATE TABLE IF NOT EXISTS subscribers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE,
  lang TEXT NOT NULL DEFAULT 'en' CHECK (lang IN ('en', 'es')),
  status TEXT NOT NULL DEFAULT 'pending'
    CHECK (status IN ('pending', 'confirmed', 'unsubscribed', 'bounced', 'complained')),
  confirm_token_hash TEXT,
  confirm_expires_at INTEGER,
  created_at INTEGER NOT NULL,
  confirmed_at INTEGER,
  unsubscribed_at INTEGER,
  last_sent_at INTEGER
);

CREATE INDEX IF NOT EXISTS idx_subscribers_status ON subscribers(status);
CREATE INDEX IF NOT EXISTS idx_subscribers_confirm ON subscribers(confirm_token_hash);

CREATE TABLE IF NOT EXISTS rate_limits (
  bucket TEXT PRIMARY KEY,
  count INTEGER NOT NULL,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS announcements (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  announcement_key TEXT NOT NULL UNIQUE,
  created_at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS announcement_sends (
  announcement_id INTEGER NOT NULL,
  subscriber_id INTEGER NOT NULL,
  sent_at INTEGER NOT NULL,
  PRIMARY KEY (announcement_id, subscriber_id)
);

CREATE INDEX IF NOT EXISTS idx_sends_subscriber ON announcement_sends(subscriber_id);
