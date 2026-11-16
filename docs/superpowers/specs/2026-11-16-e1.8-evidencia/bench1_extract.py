"""Medición 1: normalización + extracción por reglas con Polars (solo librerías instaladas).
Uso: python -I bench1_extract.py <main_checkout> <out_dir>
No escribe nada en el repositorio.
"""
import sys
import time

import duckdb
import polars as pl

M, OUT = sys.argv[1], sys.argv[2]

con = duckdb.connect()
t0 = time.perf_counter()
df = con.sql(
    f"""
    select p.retailer, p.sku_id, coalesce(p.es_marketplace, false) as mkt, p.departamento,
           pr.raw_name, pr.brand, pr.category_path, pr.gtin, pr.gtin_interno
    from read_parquet('{M}/data/tablas/precios/dt=2026-11-15.parquet') p
    join read_parquet('{M}/data/tablas/productos/2026-11_2026-12.parquet') pr using (retailer, sku_id)
    """
).pl()
t_load = time.perf_counter() - t0

UNIT = (
    r"(kg|kilos?|gr?s?|gramos?|mg|ml|lts?|l|litros?|cc|cl|oz|"
    r"unidades|unidad|unid|unds?|uds?|un|u|pzas?|piezas?|rollos?|hojas?|sobres?|"
    r"tabletas?|capsulas?|panales?|mts?|metros?|m|cm)"
)
NUM = r"(\d+(?:\.\d+)?)"
RE_MULT = rf"\b(\d+)\s?x\s?{NUM}\s?{UNIT}\b"  # 3x110g, 6 x 355 ml
RE_QTY = rf"\b{NUM}\s?{UNIT}\b"  # 390g, 1.5 l, 6un
RE_PACKN = r"\b(?:pack|paquete|caja|bolsa|display)\s?(?:x\s?|de\s)?(\d+)\b|\b(\d+)\s?pack\b|\bx\s?(\d+)\b"
PACK_WORDS = {"sixpack": 6, "six pack": 6, "tripack": 3, "tri pack": 3, "twopack": 2, "two pack": 2,
              "duopack": 2, "duo pack": 2, "bipack": 2, "fourpack": 4, "four pack": 4, "twelve pack": 12}
STOP = ["de", "del", "la", "el", "los", "las", "y", "en", "para", "a", "sabor", "x", "",
        "botella", "bolsa", "lata", "caja", "paquete", "pack", "frasco", "doypack", "pote", "envase",
        "sobre", "bandeja", "tetrapak", "sachet", "tarro", "vaso", "barra", "display", "und", "un",
        "sixpack", "tripack", "twopack", "fourpack", "six"]

MASS = {"kg": 1000.0, "kilo": 1000.0, "kilos": 1000.0, "g": 1.0, "gr": 1.0, "grs": 1.0, "gs": 1.0,
        "gramo": 1.0, "gramos": 1.0, "mg": 0.001}
VOL = {"l": 1000.0, "lt": 1000.0, "lts": 1000.0, "litro": 1000.0, "litros": 1000.0, "ml": 1.0,
       "cc": 1.0, "cl": 10.0}
LEN = {"m": 1.0, "mt": 1.0, "mts": 1.0, "metro": 1.0, "metros": 1.0, "cm": 0.01}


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


def unit_factor(u: pl.Expr, table: dict) -> pl.Expr:
    return u.replace_strict(table, default=None, return_dtype=pl.Float64)


def pipeline(lf: pl.LazyFrame) -> pl.LazyFrame:
    lf = lf.with_columns(
        name_norm=norm(pl.col("raw_name")),
        brand_norm=norm(pl.col("brand")),
        # huella para el incremental: cambia si cambia cualquier texto de origen
        huella=pl.concat_str(
            [pl.col("raw_name").fill_null(""), pl.col("brand").fill_null(""), pl.col("category_path").fill_null("")],
            separator="\x1f",
        ).hash(seed=1),
    )
    lf = lf.with_columns(
        brand_key=pl.col("brand_norm").str.replace_all(" ", "", literal=True),
        mult=pl.col("name_norm").str.extract_groups(RE_MULT),
        qty=pl.col("name_norm").str.extract_groups(RE_QTY),
        packn=pl.col("name_norm").str.extract_groups(RE_PACKN),
        n_qty=pl.col("name_norm").str.count_matches(RE_QTY),
    )
    pack_word = pl.lit(None, dtype=pl.Int64)
    for w, n in PACK_WORDS.items():
        pack_word = pl.when(pl.col("name_norm").str.contains(rf"\b{w}\b")).then(pl.lit(n)).otherwise(pack_word)
    lf = lf.with_columns(
        q_val=pl.coalesce(pl.col("mult").struct[1], pl.col("qty").struct[0]).cast(pl.Float64, strict=False),
        q_unit=pl.coalesce(pl.col("mult").struct[2], pl.col("qty").struct[1]),
        pack_units=pl.coalesce(
            pl.col("mult").struct[0].cast(pl.Int64, strict=False),
            pack_word,
            pl.col("packn").struct[0].cast(pl.Int64, strict=False),
            pl.col("packn").struct[1].cast(pl.Int64, strict=False),
            pl.col("packn").struct[2].cast(pl.Int64, strict=False),
        ),
    )
    f_mass, f_vol, f_len = (unit_factor(pl.col("q_unit"), tb) for tb in (MASS, VOL, LEN))
    lf = lf.with_columns(
        base_unit=pl.when(f_mass.is_not_null()).then(pl.lit("g"))
        .when(f_vol.is_not_null()).then(pl.lit("ml"))
        .when(f_len.is_not_null()).then(pl.lit("m"))
        .when(pl.col("q_unit") == "oz").then(pl.lit("oz"))
        .when(pl.col("q_unit").is_not_null()).then(pl.lit("u"))
        .otherwise(None),
        base_qty=(pl.col("q_val") * pl.coalesce(f_mass, f_vol, f_len, pl.lit(1.0))).round(3),
    )
    # "pack 6 unidades": la cantidad ES el número de unidades, no un multiplicador aparte
    lf = lf.with_columns(
        pack_units=pl.when(pl.col("base_unit") == "u").then(pl.lit(1)).otherwise(pl.col("pack_units").fill_null(1)),
    ).with_columns(total_base=(pl.col("base_qty") * pl.col("pack_units")).round(3))
    # tokens "núcleo": nombre sin marca, sin cantidades, sin envases ni palabras vacías
    lf = lf.with_columns(
        core_tokens=pl.col("name_norm")
        .str.replace_all(RE_MULT, " ")
        .str.replace_all(RE_QTY, " ")
        .str.split(" ")
        .list.set_difference(pl.col("brand_norm").str.split(" "))
        .list.set_difference(pl.lit(STOP))
        .list.unique()
        .list.sort(),
    ).with_columns(core_key=pl.col("core_tokens").list.join(" "))
    return lf.drop("mult", "qty", "packn")


# --- tiempos: 3 repeticiones, mediana -------------------------------------------------
def timed(frame: pl.DataFrame, reps: int = 5) -> tuple[float, pl.DataFrame]:
    ts, out = [], None
    for _ in range(reps):
        t = time.perf_counter()
        out = pipeline(frame.lazy()).collect()
        ts.append(time.perf_counter() - t)
    ts.sort()
    return ts[len(ts) // 2], out


n_all = df.height
t_all, out = timed(df)
t_60k, _ = timed(df.sample(60000, seed=7))
print(f"filas={n_all}  carga_parquet={t_load:.3f}s")
print(f"normalizar+extraer (Polars, mediana 5 corridas): {n_all} filas {t_all:.3f}s ({n_all / t_all:,.0f} filas/s) | 60,000 filas {t_60k:.3f}s")

# --- incremental por huella -------------------------------------------------------------
prev = out.select("retailer", "sku_id", "huella")
hoy = df.with_columns(
    raw_name=pl.when(pl.int_range(pl.len()) % 50 == 0).then(pl.col("raw_name") + " nuevo").otherwise(pl.col("raw_name"))
)
t = time.perf_counter()
hoy_h = hoy.with_columns(
    huella=pl.concat_str(
        [pl.col("raw_name").fill_null(""), pl.col("brand").fill_null(""), pl.col("category_path").fill_null("")],
        separator="\x1f",
    ).hash(seed=1)
)
cambiados = hoy_h.join(prev, on=["retailer", "sku_id", "huella"], how="anti")
t_inc = time.perf_counter() - t
t = time.perf_counter()
pipeline(cambiados.lazy()).collect()
t_inc2 = time.perf_counter() - t
print(f"incremental simulado (2% cambia): detectar {cambiados.height} cambiados en {t_inc*1000:.1f} ms; reprocesarlos {t_inc2*1000:.1f} ms")

# --- cobertura de la extracción ----------------------------------------------------------
cov = (
    out.group_by("retailer", "mkt")
    .agg(
        n=pl.len(),
        con_cantidad=(pl.col("base_qty").is_not_null()).mean().round(3),
        varias_cantidades=(pl.col("n_qty") > 1).mean().round(3),
        multipack=(pl.col("pack_units") > 1).mean().round(3),
        con_marca=(pl.col("brand_key") != "").mean().round(3),
        marca_en_nombre=pl.struct("name_norm", "brand_norm")
        .map_elements(lambda s: bool(s["brand_norm"]) and s["brand_norm"] in s["name_norm"], return_dtype=pl.Boolean)
        .mean()
        .round(3),
        tokens_nucleo=pl.col("core_tokens").list.len().mean().round(2),
    )
    .sort("retailer", "mkt")
)
with pl.Config(tbl_cols=-1, tbl_width_chars=200):
    print(cov)
    print(out.group_by("base_unit").len().sort("len", descending=True))
    print(out.filter(~pl.col("mkt")).select("retailer", "raw_name", "brand_key", "base_qty", "base_unit", "pack_units", "core_key").sample(14, seed=3))

out.write_parquet(f"{OUT}/features.parquet")
print("ok ->", f"{OUT}/features.parquet", out.estimated_size("mb"), "MB en memoria")
