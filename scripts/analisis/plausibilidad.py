"""Vistas Gold de plausibilidad de precios y calidad taxonómica en DuckDB."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import duckdb

DEFAULT_PRICE_PLAUSIBILITY_PATH = (
    Path(__file__).resolve().parent.parent.parent / "config" / "analisis" / "plausibilidad_precios.json"
)


def load_price_plausibility_config(path: Path = DEFAULT_PRICE_PLAUSIBILITY_PATH) -> dict[str, Any]:
    """Carga la configuración de techos y whitelist de microformatos para Gold."""
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _sql_regex_union(patterns: list[str]) -> str:
    cleaned = [p.replace("'", "''") for p in patterns if p]
    return "|".join(f"(?:{p})" for p in cleaned) if cleaned else "(?!)"


def define_plausibilidad_views(
    con: duckdb.DuckDBPyConnection,
    config: dict[str, Any] | None = None,
) -> None:
    """Crea las vistas Gold `alertas_plausibilidad` y `precios_propio_limpio`."""
    cfg = config if config is not None else load_price_plausibility_config()
    techos = cfg.get("techos_precio_unitario", {})
    techo_abs = float(cfg.get("techo_precio_absoluto_fmcg_sin_licores", 500.0))
    whitelist_re = _sql_regex_union(cfg.get("whitelist_microformatos_regex", []))

    lac_kg = float(techos.get("lacteos", {}).get("kg", 450.0))
    lac_l = float(techos.get("lacteos", {}).get("L", 150.0))
    aba_kg = float(techos.get("abarrotes_alimentos", {}).get("kg", 800.0))
    aba_l = float(techos.get("abarrotes_alimentos", {}).get("L", 300.0))
    beb_l = float(techos.get("bebidas_sin_alcohol", {}).get("L", 120.0))
    lim_kg = float(techos.get("limpieza", {}).get("kg", 500.0))
    lim_l = float(techos.get("limpieza", {}).get("L", 350.0))
    car_kg = float(techos.get("carnes_pescados", {}).get("kg", 650.0))
    fru_kg = float(techos.get("frutas_verduras", {}).get("kg", 300.0))
    pan_kg = float(techos.get("panaderia", {}).get("kg", 350.0))
    mas_kg = float(techos.get("mascotas", {}).get("kg", 350.0))
    mas_l = float(techos.get("mascotas", {}).get("L", 400.0))

    con.execute(
        f"""
        CREATE OR REPLACE VIEW alertas_plausibilidad AS
        WITH base AS (
            SELECT
                pu.dt,
                pu.retailer,
                pu.sku_id,
                pu.departamento,
                pr.category_path,
                pr.raw_name,
                pr.brand,
                pu.selling_price,
                pu.medida_base,
                pu.factor_base,
                pu.precio_por_unidad_base,
                pu.clase_taxonomia,
                pu.es_fmcg_core,
                pu.motivo_taxonomia,
                regexp_matches(lower(coalesce(pr.raw_name, '')), '{whitelist_re}') AS en_whitelist,
                CASE
                    WHEN lower(coalesce(pu.departamento, '')) LIKE '%lacteo%' OR lower(coalesce(pu.departamento, '')) LIKE '%queso%' THEN 'lacteos'
                    WHEN lower(coalesce(pu.departamento, '')) LIKE '%bebida%' AND lower(coalesce(pu.departamento, '')) NOT LIKE '%licor%' AND lower(coalesce(pu.departamento, '')) NOT LIKE '%vino%' THEN 'bebidas_sin_alcohol'
                    WHEN lower(coalesce(pu.departamento, '')) LIKE '%limpieza%' OR lower(coalesce(pu.departamento, '')) LIKE '%aseo%' THEN 'limpieza'
                    WHEN lower(coalesce(pu.departamento, '')) LIKE '%carne%' OR lower(coalesce(pu.departamento, '')) LIKE '%pescado%' THEN 'carnes_pescados'
                    WHEN lower(coalesce(pu.departamento, '')) LIKE '%fruta%' OR lower(coalesce(pu.departamento, '')) LIKE '%verdura%' THEN 'frutas_verduras'
                    WHEN lower(coalesce(pu.departamento, '')) LIKE '%panaderia%' THEN 'panaderia'
                    WHEN lower(coalesce(pu.departamento, '')) LIKE '%mascota%' THEN 'mascotas'
                    WHEN lower(coalesce(pu.departamento, '')) LIKE '%abarrote%' OR lower(coalesce(pu.departamento, '')) LIKE '%alimento%' OR lower(coalesce(pu.departamento, '')) LIKE '%desayuno%' THEN 'abarrotes_alimentos'
                    ELSE 'otros'
                END AS macro_dept
            FROM precio_unitario pu
            JOIN productos pr USING (retailer, sku_id)
        ),
        eval AS (
            SELECT
                *,
                CASE
                    WHEN macro_dept = 'lacteos' AND medida_base = 'kg' THEN {lac_kg}
                    WHEN macro_dept = 'lacteos' AND medida_base = 'L' THEN {lac_l}
                    WHEN macro_dept = 'abarrotes_alimentos' AND medida_base = 'kg' THEN {aba_kg}
                    WHEN macro_dept = 'abarrotes_alimentos' AND medida_base = 'L' THEN {aba_l}
                    WHEN macro_dept = 'bebidas_sin_alcohol' AND medida_base = 'L' THEN {beb_l}
                    WHEN macro_dept = 'limpieza' AND medida_base = 'kg' THEN {lim_kg}
                    WHEN macro_dept = 'limpieza' AND medida_base = 'L' THEN {lim_l}
                    WHEN macro_dept = 'carnes_pescados' AND medida_base = 'kg' THEN {car_kg}
                    WHEN macro_dept = 'frutas_verduras' AND medida_base = 'kg' THEN {fru_kg}
                    WHEN macro_dept = 'panaderia' AND medida_base = 'kg' THEN {pan_kg}
                    WHEN macro_dept = 'mascotas' AND medida_base = 'kg' THEN {mas_kg}
                    WHEN macro_dept = 'mascotas' AND medida_base = 'L' THEN {mas_l}
                    ELSE NULL
                END AS techo_pu
            FROM base
        )
        SELECT
            dt,
            retailer,
            sku_id,
            departamento,
            category_path,
            raw_name,
            brand,
            selling_price,
            medida_base,
            factor_base,
            precio_por_unidad_base,
            clase_taxonomia,
            CASE
                WHEN clase_taxonomia = 'mal_categorizado_retailer' THEN 'mal_categorizado_retailer'
                WHEN clase_taxonomia = 'fuera_de_alcance' THEN 'fuera_de_alcance'
                WHEN es_fmcg_core AND techo_pu IS NOT NULL AND precio_por_unidad_base > techo_pu AND NOT en_whitelist THEN 'precio_unitario_implausible'
                WHEN es_fmcg_core AND lower(coalesce(departamento, '')) NOT SIMILAR TO '.*(licor|vino|cerveza|carne|navidad).*' AND selling_price >= {techo_abs} THEN 'precio_absoluto_atipico'
                WHEN clase_taxonomia IN ('durable_electrobelleza_salud', 'durable_automotriz_en_limpieza') THEN clase_taxonomia
                ELSE NULL
            END AS alerta_tipo,
            CASE
                WHEN clase_taxonomia = 'mal_categorizado_retailer' THEN 'CRITICA'
                WHEN es_fmcg_core AND techo_pu IS NOT NULL AND precio_por_unidad_base > techo_pu AND NOT en_whitelist THEN 'CRITICA'
                WHEN clase_taxonomia = 'fuera_de_alcance' THEN 'ALTA'
                WHEN es_fmcg_core AND lower(coalesce(departamento, '')) NOT SIMILAR TO '.*(licor|vino|cerveza|carne|navidad).*' AND selling_price >= {techo_abs} THEN 'MEDIA'
                WHEN clase_taxonomia IN ('durable_electrobelleza_salud', 'durable_automotriz_en_limpieza') THEN 'INFORMATIVA'
                ELSE NULL
            END AS severidad,
            coalesce(
                motivo_taxonomia,
                CASE
                    WHEN es_fmcg_core AND techo_pu IS NOT NULL AND precio_por_unidad_base > techo_pu AND NOT en_whitelist
                        THEN 'precio_por_unidad_base excede techo de ' || macro_dept || ' (' || CAST(techo_pu AS VARCHAR) || ')'
                    WHEN es_fmcg_core AND selling_price >= {techo_abs}
                        THEN 'selling_price >= ' || CAST({techo_abs} AS VARCHAR) || ' en departamento FMCG'
                    ELSE NULL
                END
            ) AS motivo
        FROM eval
        WHERE clase_taxonomia <> 'fmcg_valido'
           OR (es_fmcg_core AND techo_pu IS NOT NULL AND precio_por_unidad_base > techo_pu AND NOT en_whitelist)
           OR (es_fmcg_core AND lower(coalesce(departamento, '')) NOT SIMILAR TO '.*(licor|vino|cerveza|carne|navidad).*' AND selling_price >= {techo_abs})
        """
    )

    con.execute(
        """
        CREATE OR REPLACE VIEW precios_propio_limpio AS
        SELECT pu.*
        FROM precio_unitario pu
        WHERE pu.es_fmcg_core IS TRUE
          AND NOT EXISTS (
              SELECT 1
              FROM alertas_plausibilidad ap
              WHERE ap.dt = pu.dt
                AND ap.retailer = pu.retailer
                AND ap.sku_id = pu.sku_id
                AND ap.severidad = 'CRITICA'
          )
        """
    )
