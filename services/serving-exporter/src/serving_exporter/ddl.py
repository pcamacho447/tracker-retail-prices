"""SQLite 3.53 STRICT DDL and immutable build/finalize helpers."""

from __future__ import annotations

import sqlite3

CATALOG_DDL = """
CREATE TABLE snapshot_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT, WITHOUT ROWID;

CREATE TABLE trade_items (
    trade_item_id            TEXT PRIMARY KEY,
    slug                     TEXT NOT NULL,
    canonical_name           TEXT NOT NULL,
    brand                    TEXT,
    marca_madre              TEXT,
    product_type             TEXT,
    variant                  TEXT,
    estado                   TEXT NOT NULL,
    department_slug          TEXT NOT NULL,
    department_label         TEXT NOT NULL,
    es_fmcg_core             INTEGER NOT NULL,
    es_marca_propia          INTEGER NOT NULL,
    combo                    INTEGER NOT NULL,
    al_peso                  INTEGER NOT NULL,
    pack_units               INTEGER,
    contenido_total          REAL,
    contenido_unidad_base    TEXT,
    medida_base              TEXT,
    primary_gtin             TEXT,
    image_url                TEXT,
    image_thumb_url          TEXT,
    fallback_image_urls_json TEXT NOT NULL,
    n_retailers              INTEGER NOT NULL,
    retailers_mask           INTEGER NOT NULL,
    min_selling_cents        INTEGER NOT NULL,
    max_selling_cents        INTEGER NOT NULL,
    min_effective_cents      INTEGER NOT NULL,
    spread_pct               REAL NOT NULL,
    has_card_offer           INTEGER NOT NULL,
    has_promo_offer          INTEGER NOT NULL,
    has_real_drop            INTEGER NOT NULL,
    best_drop_pct            REAL,
    comparison_group_id      TEXT,
    card_programs            TEXT NOT NULL,
    has_fake_discount        INTEGER NOT NULL
) STRICT;

CREATE TABLE offers (
    trade_item_id              TEXT NOT NULL,
    retailer                   TEXT NOT NULL,
    sku_id                     TEXT NOT NULL,
    raw_name                   TEXT NOT NULL,
    product_url                TEXT,
    image_url                  TEXT,
    image_thumb_url            TEXT,
    raw_department             TEXT,
    category_path              TEXT,
    availability_status        TEXT NOT NULL,
    selling_price_cents        INTEGER NOT NULL,
    list_price_cents           INTEGER,
    card_price_cents           INTEGER,
    card_program               TEXT,
    promo_type                 TEXT,
    promo_min_qty              INTEGER,
    promo_combo_total_cents    INTEGER,
    promo_effective_unit_cents INTEGER,
    promo_raw_labels_json      TEXT NOT NULL,
    unit_price_pen             REAL,
    unit_measure               TEXT,
    match_method               TEXT,
    match_confidence           REAL,
    median_30d_cents           INTEGER,
    prev_min_30d_cents         INTEGER,
    n_obs_30d                  INTEGER NOT NULL,
    delta_vs_median_30d_pct    REAL,
    is_fake_discount           INTEGER NOT NULL,
    PRIMARY KEY (trade_item_id, retailer)
) STRICT, WITHOUT ROWID;

CREATE TABLE audited_deals (
    trade_item_id            TEXT NOT NULL,
    retailer                 TEXT NOT NULL,
    sku_id                   TEXT NOT NULL,
    canonical_name           TEXT NOT NULL,
    brand                    TEXT,
    department_slug          TEXT NOT NULL,
    image_thumb_url          TEXT,
    availability_status      TEXT NOT NULL,
    es_fmcg_core             INTEGER NOT NULL,
    n_retailers              INTEGER NOT NULL,
    selling_price_cents      INTEGER NOT NULL,
    list_price_cents         INTEGER,
    card_price_cents         INTEGER,
    card_program             TEXT,
    median_30d_cents         INTEGER NOT NULL,
    prev_min_30d_cents       INTEGER,
    market_median_30d_cents  INTEGER,
    ref_price_cents          INTEGER NOT NULL,
    n_obs_30d                INTEGER NOT NULL,
    drop_vs_median_pct       REAL NOT NULL,
    savings_vs_median_cents  INTEGER NOT NULL,
    is_cross_retailer_best   INTEGER NOT NULL,
    is_new_30d_low           INTEGER NOT NULL,
    deal_tier                TEXT NOT NULL,
    PRIMARY KEY (trade_item_id, retailer)
) STRICT, WITHOUT ROWID;

CREATE TABLE comparison_groups (
    comparison_group_id   TEXT PRIMARY KEY,
    group_code            TEXT NOT NULL UNIQUE,
    category_id           TEXT NOT NULL,
    group_description     TEXT NOT NULL,
    comparison_unit       TEXT NOT NULL,
    n_products            INTEGER NOT NULL,
    n_retailers           INTEGER NOT NULL,
    min_unit_price_pen    REAL NOT NULL
) STRICT;

CREATE TABLE comparison_group_items (
    comparison_group_id   TEXT NOT NULL,
    rank_in_group         INTEGER NOT NULL,
    trade_item_id         TEXT NOT NULL,
    retailer              TEXT NOT NULL,
    brand                 TEXT,
    canonical_name        TEXT NOT NULL,
    image_thumb_url       TEXT,
    selling_price_cents   INTEGER NOT NULL,
    unit_price_pen        REAL NOT NULL,
    gap_vs_cheapest_pct   REAL NOT NULL,
    availability_status   TEXT NOT NULL,
    PRIMARY KEY (comparison_group_id, rank_in_group, trade_item_id, retailer)
) STRICT, WITHOUT ROWID;

CREATE UNIQUE INDEX idx_ti_slug ON trade_items (slug);
CREATE INDEX idx_ti_dept_spread ON trade_items (department_slug, n_retailers DESC, spread_pct DESC);
CREATE INDEX idx_ti_gtin        ON trade_items (primary_gtin) WHERE primary_gtin IS NOT NULL;
CREATE INDEX idx_ti_cg          ON trade_items (comparison_group_id) WHERE comparison_group_id IS NOT NULL;
CREATE INDEX idx_offers_fake   ON offers (retailer) WHERE is_fake_discount = 1;
CREATE INDEX idx_deals_rank     ON audited_deals (es_fmcg_core DESC, is_new_30d_low DESC, drop_vs_median_pct ASC, savings_vs_median_cents DESC);
CREATE INDEX idx_deals_dept     ON audited_deals (department_slug, drop_vs_median_pct ASC);
CREATE INDEX idx_deals_retailer ON audited_deals (retailer, drop_vs_median_pct ASC);
"""

HISTORY_DDL = """
CREATE TABLE snapshot_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT, WITHOUT ROWID;

CREATE TABLE price_change_events (
    trade_item_id        TEXT NOT NULL,
    retailer             TEXT NOT NULL,
    valid_from           TEXT NOT NULL,
    valid_to             TEXT NOT NULL,
    selling_price_cents  INTEGER NOT NULL,
    list_price_cents     INTEGER,
    card_price_cents     INTEGER,
    PRIMARY KEY (trade_item_id, retailer, valid_from)
) STRICT, WITHOUT ROWID;
"""

BASKET_DDL = """
CREATE TABLE snapshot_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
) STRICT, WITHOUT ROWID;

CREATE TABLE basket_items (
    trade_item_id        TEXT PRIMARY KEY,
    slug                 TEXT NOT NULL,
    canonical_name       TEXT NOT NULL,
    brand                TEXT,
    image_thumb_url      TEXT,
    comparison_group_id  TEXT,
    n_retailers          INTEGER NOT NULL
) STRICT, WITHOUT ROWID;

CREATE TABLE basket_offers (
    trade_item_id              TEXT NOT NULL,
    retailer                   TEXT NOT NULL,
    sku_id                     TEXT NOT NULL,
    availability_status        TEXT NOT NULL,
    selling_price_cents        INTEGER NOT NULL,
    card_price_cents           INTEGER,
    card_program               TEXT,
    promo_type                 TEXT,
    promo_min_qty              INTEGER,
    promo_combo_total_cents    INTEGER,
    promo_effective_unit_cents INTEGER,
    PRIMARY KEY (trade_item_id, retailer)
) STRICT, WITHOUT ROWID;
"""


def init_build_db(con: sqlite3.Connection, ddl: str) -> None:
    """Applies build-time PRAGMAs and executes DDL."""
    con.execute("PRAGMA page_size = 4096;")
    con.execute("PRAGMA journal_mode = DELETE;")
    con.execute("PRAGMA synchronous = OFF;")
    con.execute("PRAGMA temp_store = MEMORY;")
    con.executescript(ddl)


def finalize_immutable_db(con: sqlite3.Connection) -> None:
    """Runs ANALYZE, VACUUM, and sets query_only=ON before closing."""
    con.commit()
    con.execute("ANALYZE;")
    con.execute("VACUUM;")
    con.execute("PRAGMA journal_mode = DELETE;")
    con.execute("PRAGMA query_only = ON;")
