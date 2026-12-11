CREATE TABLE users (
    user_id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE revoked_sessions (
    jti TEXT PRIMARY KEY,
    expires_at INTEGER NOT NULL
) STRICT;

CREATE INDEX revoked_sessions_expiry ON revoked_sessions (expires_at);

CREATE TABLE card_wallet (
    user_id TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    card_program TEXT NOT NULL CHECK (card_program IN ('Oh!', 'Cencosud', 'CMR')),
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, card_program)
) STRICT;

CREATE TABLE saved_lists (
    list_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
    include_listed_unknown INTEGER NOT NULL DEFAULT 1 CHECK (include_listed_unknown IN (0, 1)),
    max_stores INTEGER NOT NULL DEFAULT 2 CHECK (max_stores BETWEEN 1 AND 4),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE INDEX saved_lists_user ON saved_lists (user_id, created_at, list_id);
CREATE UNIQUE INDEX saved_lists_active ON saved_lists (user_id) WHERE is_active = 1;

CREATE TABLE saved_list_items (
    list_id TEXT NOT NULL REFERENCES saved_lists (list_id) ON DELETE CASCADE,
    trade_item_id TEXT NOT NULL,
    qty INTEGER NOT NULL CHECK (qty >= 1),
    cached_name TEXT,
    added_at TEXT NOT NULL,
    PRIMARY KEY (list_id, trade_item_id)
) STRICT;

CREATE TABLE favorites (
    user_id TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    trade_item_id TEXT NOT NULL,
    cached_name TEXT NOT NULL,
    image_thumb_url TEXT,
    department_slug TEXT,
    saved_at TEXT NOT NULL,
    PRIMARY KEY (user_id, trade_item_id)
) STRICT;

CREATE TABLE pantry_items (
    pantry_item_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    trade_item_id TEXT,
    custom_label TEXT NOT NULL,
    label_key TEXT NOT NULL,
    quantity REAL NOT NULL DEFAULT 1.0 CHECK (quantity >= 0),
    unit TEXT,
    restock_threshold REAL CHECK (restock_threshold >= 0),
    expires_on TEXT,
    updated_at TEXT NOT NULL
) STRICT;

CREATE UNIQUE INDEX pantry_trade_item ON pantry_items (user_id, trade_item_id)
    WHERE trade_item_id IS NOT NULL;
CREATE UNIQUE INDEX pantry_custom_label ON pantry_items (user_id, label_key)
    WHERE trade_item_id IS NULL;
CREATE INDEX pantry_user ON pantry_items (user_id, updated_at, pantry_item_id);

CREATE TABLE price_alerts (
    alert_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    trade_item_id TEXT NOT NULL,
    product_name TEXT NOT NULL,
    target_price_cents INTEGER NOT NULL CHECK (target_price_cents > 0),
    retailer TEXT NOT NULL CHECK (retailer IN ('any', 'wong', 'metro', 'plazavea', 'tottus')),
    is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
    last_triggered_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (user_id, trade_item_id, retailer)
) STRICT;

CREATE TABLE guest_merges (
    user_id TEXT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    payload_hash TEXT NOT NULL,
    PRIMARY KEY (user_id, payload_hash)
) STRICT;
