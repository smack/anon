CREATE TABLE IF NOT EXISTS prefixes (
    guild_id INTEGER NOT NULL PRIMARY KEY,
    prefix TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS anon (
    guild_id INTEGER PRIMARY KEY
);

-- Keep IDs for cleanup even if Discord refuses deletion on disable.
CREATE TABLE IF NOT EXISTS anon_webhooks (
    guild_id INTEGER NOT NULL,
    channel_id INTEGER NOT NULL,
    webhook_id INTEGER NOT NULL,
    PRIMARY KEY (guild_id, channel_id)
);

CREATE TABLE IF NOT EXISTS anon_whitelist (
    guild_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('user', 'role')),
    added_by INTEGER NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (guild_id, target_id, kind)
);
