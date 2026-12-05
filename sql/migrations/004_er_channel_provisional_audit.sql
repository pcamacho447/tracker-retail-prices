-- Migración 004: separación de canal propio vs marketplace, taxonomía de provisionales e índice anti-reencolado

ALTER TABLE bridge_sku_trade_item
    ADD COLUMN IF NOT EXISTS channel VARCHAR(16) NOT NULL DEFAULT 'own' CHECK (channel IN ('own', 'marketplace')),
    ADD COLUMN IF NOT EXISTS provisional_reason VARCHAR(40);

CREATE INDEX IF NOT EXISTS idx_bridge_active_channel_method
    ON bridge_sku_trade_item (channel, match_method, provisional_reason)
    WHERE valid_to IS NULL;

ALTER TABLE dim_trade_item
    ADD COLUMN IF NOT EXISTS is_marketplace_only BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS es_marca_propia BOOLEAN NOT NULL DEFAULT FALSE;

CREATE INDEX IF NOT EXISTS idx_review_log_rejected_pair
    ON match_review_log (
        (candidate_a->>'retailer'),
        (candidate_a->>'sku_id'),
        (candidate_b->>'trade_item_id')
    )
    WHERE final_decision IN ('NON_MATCH', 'UNCERTAIN');
