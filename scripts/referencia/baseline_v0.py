"""Línea base v0 congelada: extracción, macro-categorías y candados."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import duckdb
import polars as pl

from scripts.tables import (
    period_of,
    precios_path,
    productos_path,
)

BASELINE_VERSION = "v0-2026-11-16"

MACRO: dict[str, str] = {
    # alimentos
    "Abarrotes": "alimentos",
    "Aguas y Bebidas": "alimentos",
    "Alimentos y bebidas": "alimentos",
    "Bebidas": "alimentos",
    "Carnes, Aves y Pescados": "alimentos",
    "Cervezas, Vinos y Licores": "alimentos",
    "Comidas y Rostizados": "alimentos",
    "Congelados": "alimentos",
    "Desayuno": "alimentos",
    "Desayunos": "alimentos",
    "Embutidos y Fiambres": "alimentos",
    "Frutas y Verduras": "alimentos",
    "Lácteos": "alimentos",
    "Lácteos y Huevos": "alimentos",
    "Panadería y Pastelería": "alimentos",
    "Pollo Rostizado y Comidas Preparadas": "alimentos",
    "Quesos y Fiambres": "alimentos",
    "Vinos, licores y cervezas": "alimentos",
    # higiene
    "Belleza, higiene y salud": "higiene",
    "Cuidado Personal y Salud": "higiene",
    "Higiene, Salud y Belleza": "higiene",
    "Bebé e Infantil": "higiene",
    "Niños y Bebés": "higiene",
    # limpieza
    "Limpieza": "limpieza",
    "Útiles de aseo y limpieza": "limpieza",
    # mascotas
    "Mascotas": "mascotas",
}


def macro_categoria(departamento: str | None) -> str:
    """Devuelve la macro-categoría para un departamento o 'otros' si no coincide o es nulo."""
    if not departamento:
        return "otros"
    return MACRO.get(departamento, "otros")


NUM = r"(\d+(?:\.\d+)?)"
MV = r"(kg|kilos?|grs?|gs?|gramos?|mg|ml|lts?|l|litros?|cc|cl|oz|mts?|metros?|m|cm)"
CU = r"(unidades|unidad|unid|unds?|uds?|un|u|pzas?|piezas?|rollos?|hojas?|sobres?|tabletas?|capsulas?|panales?|filtrantes?|sachets?)"
RE_MULT = rf"\b(\d+)\s?x\s?{NUM}\s?{MV}\b"
RE_CONTENT = rf"\b{NUM}\s?{MV}\b"
RE_COUNT = rf"\b(\d+)\s?{CU}\b"
RE_PACKN = r"\b(?:pack|paquete)\s?(?:x\s?|de\s)?(\d+)\b|\b(\d+)\s?pack\b|\bx\s?(\d+)\b"
PACK_WORDS = {
    "sixpack": 6,
    "six pack": 6,
    "tripack": 3,
    "tri pack": 3,
    "twopack": 2,
    "two pack": 2,
    "duopack": 2,
    "duo pack": 2,
    "bipack": 2,
    "fourpack": 4,
    "four pack": 4,
    "twelve pack": 12,
}
STOP = [
    "de",
    "del",
    "la",
    "el",
    "los",
    "las",
    "y",
    "en",
    "para",
    "a",
    "sabor",
    "x",
    "",
    "botella",
    "bolsa",
    "lata",
    "caja",
    "paquete",
    "pack",
    "frasco",
    "doypack",
    "pote",
    "envase",
    "sobre",
    "bandeja",
    "tetrapak",
    "sachet",
    "tarro",
    "vaso",
    "barra",
    "display",
    "und",
    "un",
    "sixpack",
    "tripack",
    "twopack",
    "fourpack",
    "six",
    "empaque",
    "tubo",
    "blister",
]
FACT = {
    "kg": ("g", 1000.0),
    "kilo": ("g", 1000.0),
    "kilos": ("g", 1000.0),
    "g": ("g", 1.0),
    "gr": ("g", 1.0),
    "grs": ("g", 1.0),
    "gs": ("g", 1.0),
    "gramo": ("g", 1.0),
    "gramos": ("g", 1.0),
    "mg": ("g", 0.001),
    "l": ("ml", 1000.0),
    "lt": ("ml", 1000.0),
    "lts": ("ml", 1000.0),
    "litro": ("ml", 1000.0),
    "litros": ("ml", 1000.0),
    "ml": ("ml", 1.0),
    "cc": ("ml", 1.0),
    "cl": ("ml", 10.0),
    "oz": ("oz", 1.0),
    "m": ("m", 1.0),
    "mt": ("m", 1.0),
    "mts": ("m", 1.0),
    "metro": ("m", 1.0),
    "metros": ("m", 1.0),
    "cm": ("m", 0.01),
}


def norm(e: pl.Expr) -> pl.Expr:
    return (
        e.fill_null("")
        .str.to_lowercase()
        .str.normalize("NFKD")
        .str.replace_all(r"\p{Mn}", "")
        .str.replace_all(r"(\d)[.,](\d)", "${1}_${2}")
        .str.replace_all(r"[^a-z0-9_]+", " ")
        .str.replace_all("_", ".", literal=True)
        .str.replace_all(r"\s+", " ")
        .str.strip_chars()
    )


def extract_v0(lf: pl.LazyFrame) -> pl.LazyFrame:
    """Extrae las variables de la línea base v0."""
    lf = lf.with_columns(
        name_norm=norm(pl.col("raw_name")), brand_norm=norm(pl.col("brand"))
    )
    lf = lf.with_columns(
        brand_key=pl.col("brand_norm").str.replace_all(" ", "", literal=True),
        mult=pl.col("name_norm").str.extract_groups(RE_MULT),
        cont=pl.col("name_norm").str.extract_groups(RE_CONTENT),
        cnt=pl.col("name_norm").str.extract(RE_COUNT, 1).cast(pl.Int64, strict=False),
        name_rest=pl.col("name_norm")
        .str.replace_all(RE_MULT, " ")
        .str.replace_all(RE_CONTENT, " ")
        .str.replace_all(RE_COUNT, " "),
    )
    pack_word = pl.lit(None, dtype=pl.Int64)
    for w, n in PACK_WORDS.items():
        pack_word = (
            pl.when(pl.col("name_norm").str.contains(rf"\b{w}\b"))
            .then(pl.lit(n))
            .otherwise(pack_word)
        )
    packn = pl.col("name_rest").str.extract_groups(RE_PACKN)
    raw_unit = pl.coalesce(pl.col("mult").struct[2], pl.col("cont").struct[1])
    lf = lf.with_columns(
        c_val=pl.coalesce(pl.col("mult").struct[1], pl.col("cont").struct[0]).cast(
            pl.Float64, strict=False
        ),
        c_unit=raw_unit.replace_strict(
            {k: v[0] for k, v in FACT.items()},
            default=None,
            return_dtype=pl.String,
        ),
        c_fact=raw_unit.replace_strict(
            {k: v[1] for k, v in FACT.items()},
            default=None,
            return_dtype=pl.Float64,
        ),
        pack_stated=pl.coalesce(
            pl.col("mult").struct[0].cast(pl.Int64, strict=False),
            pack_word,
            packn.struct[0].cast(pl.Int64, strict=False),
            packn.struct[1].cast(pl.Int64, strict=False),
            packn.struct[2].cast(pl.Int64, strict=False),
        ),
    )
    lf = lf.with_columns(
        c_qty=(pl.col("c_val") * pl.col("c_fact")).round(
            3
        ),  # contenido por unidad, en g / ml / m / oz
        # con contenido: el conteo es multipack; sin contenido: el conteo son piezas
        n_pack=pl.when(pl.col("c_unit").is_not_null())
        .then(pl.coalesce("pack_stated", "cnt", pl.lit(1)))
        .otherwise(pl.col("pack_stated")),
        piezas=pl.when(pl.col("c_unit").is_null())
        .then(pl.col("cnt"))
        .otherwise(None),
    )
    lf = lf.with_columns(
        rest_tokens=pl.col("name_rest")
        .str.split(" ")
        .list.set_difference(pl.col("brand_norm").str.split(" ")),
    ).with_columns(
        core_tokens=pl.col("rest_tokens")
        .list.set_difference(pl.lit(STOP))
        .list.unique()
        .list.sort(),
    ).with_columns(
        core_key=pl.col("core_tokens").list.join(" "),
        # texto canónico: marca + nombre sin marca (Tottus no escribe la marca en el nombre)
        canon=pl.concat_str(
            [pl.col("brand_norm"), pl.col("core_tokens").list.join(" ")],
            separator=" ",
        ),
        head=pl.col("name_norm").str.extract(r"^([a-z]+)", 1),
    )

    # envase: lata > caja > flexible > rigido
    lf = lf.with_columns(
        envase=pl.when(pl.col("name_norm").str.contains(r"\b(lata)\b"))
        .then(pl.lit("lata"))
        .when(pl.col("name_norm").str.contains(r"\b(caja|tetrapak|tetra pak)\b"))
        .then(pl.lit("caja"))
        .when(
            pl.col("name_norm").str.contains(
                r"\b(bolsa|sobre|doypack|sachet|pouch|bolsita)\b"
            )
        )
        .then(pl.lit("flexible"))
        .when(
            pl.col("name_norm").str.contains(
                r"\b(botella|frasco|pote|tarro|galonera|vaso|bidon)\b"
            )
        )
        .then(pl.lit("rigido"))
        .otherwise(None)
    )

    return lf.drop("mult", "cont", "rest_tokens", "c_val", "c_fact")


GUARDS_SQL = """
  case when a.brand_key = '' or b.brand_key = '' then 'u' when a.brand_key = b.brand_key then 'e' else 'c' end as g_marca,
  case when a.c_unit is null or b.c_unit is null then 'u' when a.c_unit = b.c_unit and a.c_qty = b.c_qty then 'e' else 'c' end as g_contenido,
  case when a.n_pack is not null and b.n_pack is not null then (case when a.n_pack = b.n_pack then 'e' else 'c' end)
       when a.piezas is not null and b.piezas is not null then (case when a.piezas = b.piezas then 'e' else 'c' end)
       else 'u' end as g_pack,
  case when a.core_key = b.core_key then 'igual'
       when list_has_all(a.core_tokens, b.core_tokens) or list_has_all(b.core_tokens, a.core_tokens) then 'subconjunto'
       else 'difiere' end as g_nucleo,
  case when a.envase is null or b.envase is null then 'u' when a.envase = b.envase then 'e' else 'c' end as g_envase,
  case when a.head = b.head then 'e' else 'c' end as g_cabeza
"""


def load_day(repo: Path, dt: date) -> pl.DataFrame:
    """Carga los datos del día uniendo precios y productos por (retailer, sku_id)."""
    p_file = precios_path(repo, dt)
    prod_file = productos_path(repo, period_of(dt))

    con = duckdb.connect()
    df = con.sql(
        f"""
        select p.retailer, p.sku_id, coalesce(p.es_marketplace, false) as mkt, p.departamento,
               pr.raw_name, pr.brand, pr.category_path, pr.gtin, pr.gtin_interno,
               pr.measurement_unit, pr.product_url
        from read_parquet('{p_file}') p
        join read_parquet('{prod_file}') pr using (retailer, sku_id)
        """
    ).pl()
    # Add macro column
    macros = [macro_categoria(d) for d in df["departamento"].to_list()]
    df = df.with_columns(macro=pl.Series(macros, dtype=pl.String))
    return df
