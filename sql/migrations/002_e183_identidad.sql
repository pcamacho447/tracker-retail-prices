-- =============================================================================
-- Migration 002: E1.8.3 Canonical Identities, Multi-GTIN, Traceability & Queue
-- Implements spec § 7.7 changes idempotently.
-- =============================================================================

-- 1. dim_trade_item: allow multiple GTINs via trade_item_gtin and add canonical fields
ALTER TABLE dim_trade_item
    DROP CONSTRAINT IF EXISTS dim_trade_item_gtin_key;

ALTER TABLE dim_trade_item
    ADD COLUMN IF NOT EXISTS product_type VARCHAR(128),
    ADD COLUMN IF NOT EXISTS variant TEXT,
    ADD COLUMN IF NOT EXISTS estado VARCHAR(24) NOT NULL DEFAULT 'provisional',
    ADD COLUMN IF NOT EXISTS rule_version VARCHAR(80),
    ADD COLUMN IF NOT EXISTS exact_key TEXT,
    ADD COLUMN IF NOT EXISTS combo BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS al_peso BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS contenido_total NUMERIC(14,4),
    ADD COLUMN IF NOT EXISTS contenido_unidad_base VARCHAR(16),
    ADD COLUMN IF NOT EXISTS core_key TEXT,
    ADD COLUMN IF NOT EXISTS marca_madre VARCHAR(128);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'chk_dim_trade_item_estado'
    ) THEN
        ALTER TABLE dim_trade_item
            ADD CONSTRAINT chk_dim_trade_item_estado
            CHECK (estado IN ('provisional', 'confirmado'));
    END IF;
END $$;

CREATE INDEX IF NOT EXISTS idx_dim_trade_item_exact_key
    ON dim_trade_item (exact_key)
    WHERE exact_key IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_dim_trade_item_estado
    ON dim_trade_item (estado);

-- 2. trade_item_gtin: multiple barcodes per Trade Item (global & cencosud internal)
CREATE TABLE IF NOT EXISTS trade_item_gtin (
    gtin           VARCHAR(14) NOT NULL,
    gtin_interno   BOOLEAN NOT NULL DEFAULT FALSE,
    retailer_scope VARCHAR(32) NOT NULL DEFAULT 'global',
    trade_item_id  UUID NOT NULL REFERENCES dim_trade_item(trade_item_id),
    first_seen_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (gtin, gtin_interno, retailer_scope)
);

CREATE INDEX IF NOT EXISTS idx_trade_item_gtin_trade_item
    ON trade_item_gtin (trade_item_id);

-- 3. Version registry & run log
CREATE TABLE IF NOT EXISTS matching_version (
    version_id   VARCHAR(80) PRIMARY KEY,
    kind         VARCHAR(16) NOT NULL CHECK (kind IN ('rules', 'model')),
    semver       VARCHAR(32) NOT NULL,
    content_hash VARCHAR(64) NOT NULL,
    metadata     JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS matching_run (
    run_id                UUID PRIMARY KEY,
    started_at            TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at           TIMESTAMPTZ,
    status                VARCHAR(24) NOT NULL CHECK (status IN ('running', 'ok', 'failed')),
    rule_version          VARCHAR(80) NOT NULL REFERENCES matching_version(version_id),
    model_version         VARCHAR(80),
    skus_total            INTEGER NOT NULL DEFAULT 0,
    skus_skipped          INTEGER NOT NULL DEFAULT 0,
    skus_processed        INTEGER NOT NULL DEFAULT 0,
    decisions_n1          INTEGER NOT NULL DEFAULT 0,
    decisions_n1b         INTEGER NOT NULL DEFAULT 0,
    decisions_n2          INTEGER NOT NULL DEFAULT 0,
    decisions_provisional INTEGER NOT NULL DEFAULT 0,
    queued_review         INTEGER NOT NULL DEFAULT 0,
    notes                 TEXT
);

CREATE INDEX IF NOT EXISTS idx_matching_run_started_at
    ON matching_run (started_at DESC);

-- 4. Append-only decision ledger (D1 traceability)
CREATE TABLE IF NOT EXISTS match_decision (
    decision_id   UUID PRIMARY KEY,
    run_id        UUID REFERENCES matching_run(run_id),
    retailer      VARCHAR(32) NOT NULL,
    sku_id        VARCHAR(64) NOT NULL,
    trade_item_id UUID REFERENCES dim_trade_item(trade_item_id),
    level         VARCHAR(16) NOT NULL CHECK (level IN ('N1', 'N1b', 'N2', 'N3', 'H', 'PROVISIONAL')),
    outcome       VARCHAR(24) NOT NULL CHECK (outcome IN ('match', 'no_match', 'abstencion', 'provisional', 'keep_human', 'fingerprint_refresh')),
    score         NUMERIC(8,4),
    evidence      JSONB NOT NULL DEFAULT '{}'::jsonb,
    rule_version  VARCHAR(80) NOT NULL,
    model_version VARCHAR(80),
    decided_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_match_decision_sku
    ON match_decision (retailer, sku_id, decided_at DESC);

CREATE INDEX IF NOT EXISTS idx_match_decision_run
    ON match_decision (run_id);

-- 5. Human review queue (conflicts, multiple candidates, human-link SKU changes)
CREATE TABLE IF NOT EXISTS match_review_queue (
    queue_id                BIGSERIAL PRIMARY KEY,
    retailer                VARCHAR(32) NOT NULL,
    sku_id                  VARCHAR(64) NOT NULL,
    candidate_trade_item_id UUID REFERENCES dim_trade_item(trade_item_id),
    reason                  VARCHAR(48) NOT NULL,
    priority                NUMERIC(8,4) NOT NULL DEFAULT 0.5,
    evidence                JSONB NOT NULL DEFAULT '{}'::jsonb,
    status                  VARCHAR(24) NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'resolved', 'dismissed')),
    run_id                  UUID REFERENCES matching_run(run_id),
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    resolved_at             TIMESTAMPTZ
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_review_queue_pending
    ON match_review_queue (
        retailer,
        sku_id,
        coalesce(candidate_trade_item_id, '00000000-0000-0000-0000-000000000000'::uuid),
        reason
    )
    WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_review_queue_status_priority
    ON match_review_queue (status, priority DESC, created_at ASC);

-- 6. Comparison group bridge (§ 7.1 separation)
CREATE TABLE IF NOT EXISTS bridge_trade_item_comparison_group (
    trade_item_id       UUID NOT NULL REFERENCES dim_trade_item(trade_item_id),
    comparison_group_id UUID NOT NULL REFERENCES dim_comparison_group(comparison_group_id),
    rule_version        VARCHAR(80) NOT NULL,
    assigned_at         TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (trade_item_id, comparison_group_id)
);

-- 7. bridge_sku_trade_item: traceability + fingerprint + store duplicate flag
ALTER TABLE bridge_sku_trade_item
    ADD COLUMN IF NOT EXISTS decision_id UUID REFERENCES match_decision(decision_id),
    ADD COLUMN IF NOT EXISTS sku_fingerprint VARCHAR(64),
    ADD COLUMN IF NOT EXISTS is_store_duplicate BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS idx_bridge_sku_fingerprint
    ON bridge_sku_trade_item (retailer, sku_id, sku_fingerprint)
    WHERE valid_to IS NULL;
