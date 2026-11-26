-- Migración 003: alinear anchos VARCHAR entre cola/log de revisión y puente SCD2 (hallazgo QA #13)

ALTER TABLE match_review_log
    ALTER COLUMN suggested_match TYPE VARCHAR(48);

ALTER TABLE bridge_sku_trade_item
    ALTER COLUMN rule_version TYPE VARCHAR(80),
    ALTER COLUMN model_version TYPE VARCHAR(80);
