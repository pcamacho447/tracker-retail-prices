import sys
from datetime import date
from pathlib import Path
import duckdb
import polars as pl
import pytest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.referencia.baseline_v0 import load_day, extract_v0
from scripts.referencia.universo import (
    load_features,
    build_idf,
    score_pairs,
    build_universe,
    ZONE_SQL,
)
from tests.referencia_helpers import write_day

def test_each_zone_is_populated(tmp_path):
    rows = [
        # Z1: Schick 200 ml Metro / Wong, mismo gtin, sin conflicto
        {
            "retailer": "metro",
            "sku_id": "m1",
            "raw_name": "Espuma de Afeitar Schick 200ml",
            "brand": "Schick",
            "departamento": "Cuidado Personal y Salud",
            "gtin": "7750000000001",
            "gtin_interno": False,
        },
        {
            "retailer": "wong",
            "sku_id": "w1",
            "raw_name": "Espuma de Afeitar Schick 200ml",
            "brand": "Schick",
            "departamento": "Cuidado Personal y Salud",
            "gtin": "7750000000001",
            "gtin_interno": False,
        },
        # Z2: Heineken lata contra sixpack, mismo gtin (conflicto de contenido o pack)
        {
            "retailer": "metro",
            "sku_id": "m2",
            "raw_name": "Cerveza Heineken Lata 310ml",
            "brand": "Heineken",
            "departamento": "Cervezas, Vinos y Licores",
            "gtin": "7750000000002",
            "gtin_interno": False,
        },
        {
            "retailer": "wong",
            "sku_id": "w2",
            "raw_name": "Sixpack Cerveza Heineken Lata 310ml",
            "brand": "Heineken",
            "departamento": "Cervezas, Vinos y Licores",
            "gtin": "7750000000002",
            "gtin_interno": False,
        },
        # Z3: Lejía Clorox 4 kg Tottus / Metro (llave exacta, al menos un lado sin gtin)
        {
            "retailer": "tottus",
            "sku_id": "t3",
            "raw_name": "Lejia Tradicional Clorox Botella 4 Kg",
            "brand": "Clorox",
            "departamento": "Limpieza",
            "gtin": None,
        },
        {
            "retailer": "metro",
            "sku_id": "m3",
            "raw_name": "Lejía Tradicional Botella 4 Kg",
            "brand": "Clorox",
            "departamento": "Limpieza",
            "gtin": "7750000000003",
            "gtin_interno": False,
        },
        # Z4: Suavizante Bolívar 4.8 L Tottus / Plaza Vea (no conflicto, tfidf >= 0.5, pero no llave exacta por contenido incompleto o palabras distintas)
        {
            "retailer": "tottus",
            "sku_id": "t4",
            "raw_name": "Suavizante Bolivar Aroma Floral 4.8 L",
            "brand": "Bolivar",
            "departamento": "Limpieza",
            "gtin": None,
        },
        {
            "retailer": "plazavea",
            "sku_id": "p4",
            "raw_name": "Suavizante Bolivar Aroma Dulce Floral 4.8 L",
            "brand": "Bolivar",
            "departamento": "Limpieza",
            "gtin": "7750000000004",
            "gtin_interno": False,
        },
        # Z5: Coca-Cola 1.5 L contra 3 L (misma marca, tfidf >= 0.6, pero g_contenido = 'c')
        {
            "retailer": "plazavea",
            "sku_id": "p5",
            "raw_name": "Gaseosa Coca Cola Sabor Original Botella 1.5L",
            "brand": "Coca Cola",
            "departamento": "Bebidas",
            "gtin": None,
        },
        {
            "retailer": "metro",
            "sku_id": "m5",
            "raw_name": "Gaseosa Coca Cola Sabor Original Botella 3L",
            "brand": "Coca Cola",
            "departamento": "Bebidas",
            "gtin": None,
        },
        # Z6: par débil de la misma marca
        {
            "retailer": "plazavea",
            "sku_id": "p6",
            "raw_name": "Galleta Dulce Morochas Rellena de Vainilla 6un",
            "brand": "Nestle",
            "departamento": "Abarrotes",
            "gtin": None,
        },
        {
            "retailer": "metro",
            "sku_id": "m6",
            "raw_name": "Chocolate con Leche Sublime Clasico Barra 30g",
            "brand": "Nestle",
            "departamento": "Abarrotes",
            "gtin": None,
        },
        # Marketplace con gtin común (Z1)
        {
            "retailer": "plazavea",
            "sku_id": "p_mkt",
            "raw_name": "Espuma de Afeitar Schick 200ml",
            "brand": "Schick",
            "departamento": "Cuidado Personal y Salud",
            "gtin": "7750000000001",
            "gtin_interno": False,
            "es_marketplace": True,
        }
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    df = load_day(tmp_path, date(2026, 11, 15))
    feats = extract_v0(df.lazy()).collect()

    con = duckdb.connect()
    counts = build_universe(con, feats)
    for z in ["Z1", "Z2", "Z3", "Z4", "Z5", "Z6"]:
        assert z in counts and counts[z] > 0, f"Zona {z} no poblada: {counts}"

def test_marketplace_only_by_code(tmp_path):
    rows = [
        {
            "retailer": "plazavea",
            "sku_id": "p_mkt",
            "raw_name": "Arroz Costeño 1kg",
            "brand": "Costeño",
            "departamento": "Abarrotes",
            "gtin": None,
            "es_marketplace": True,
        },
        {
            "retailer": "metro",
            "sku_id": "m_own",
            "raw_name": "Arroz Costeño 1kg",
            "brand": "Costeño",
            "departamento": "Abarrotes",
            "gtin": None,
            "es_marketplace": False,
        }
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    df = load_day(tmp_path, date(2026, 11, 15))
    feats = extract_v0(df.lazy()).collect()

    con = duckdb.connect()
    counts = build_universe(con, feats)
    assert sum(counts.values()) == 0

def test_internal_gtin_only_between_metro_and_wong(tmp_path):
    rows = [
        {
            "retailer": "plazavea",
            "sku_id": "p1",
            "raw_name": "Pan Molde 500g",
            "brand": "Bimbo",
            "gtin": "2012345678901",
            "gtin_interno": True,
        },
        {
            "retailer": "metro",
            "sku_id": "m1",
            "raw_name": "Pan Molde 500g",
            "brand": "Bimbo",
            "gtin": "2012345678901",
            "gtin_interno": True,
        },
        {
            "retailer": "wong",
            "sku_id": "w1",
            "raw_name": "Pan Molde 500g",
            "brand": "Bimbo",
            "gtin": "2012345678901",
            "gtin_interno": True,
        }
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    df = load_day(tmp_path, date(2026, 11, 15))
    feats = extract_v0(df.lazy()).collect()

    con = duckdb.connect()
    build_universe(con, feats)
    pares = con.sql("select a_retailer, b_retailer, comparte_codigo from pares").fetchall()
    for ar, br, cc in pares:
        if (ar, br) == ("metro", "wong") or (ar, br) == ("wong", "metro"):
            assert cc is True
        else:
            assert cc is False

def test_score_pairs_is_the_single_path(tmp_path):
    rows = [
        {
            "retailer": "metro",
            "sku_id": "m1",
            "raw_name": "Espuma de Afeitar Schick 200ml",
            "brand": "Schick",
            "departamento": "Cuidado Personal y Salud",
            "gtin": "7750000000001",
            "gtin_interno": False,
        },
        {
            "retailer": "wong",
            "sku_id": "w1",
            "raw_name": "Espuma de Afeitar Schick 200ml",
            "brand": "Schick",
            "departamento": "Cuidado Personal y Salud",
            "gtin": "7750000000001",
            "gtin_interno": False,
        }
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    df = load_day(tmp_path, date(2026, 11, 15))
    feats = extract_v0(df.lazy()).collect()

    con = duckdb.connect()
    build_universe(con, feats)
    # Comparar pares contra score_pairs directo
    idf = build_idf(con)
    con.execute("create table test_input as select a_id, b_id from pares")
    score_pairs(con, "test_input", idf)

    r1 = con.sql("select tfidf, jw, jac, g_marca, g_contenido, g_pack, g_nucleo, g_envase, g_cabeza, comparte_codigo, en_blocking, zona, pareja, categoria from pares").fetchall()
    r2 = con.sql("select tfidf, jw, jac, g_marca, g_contenido, g_pack, g_nucleo, g_envase, g_cabeza, comparte_codigo, en_blocking, zona, pareja, categoria from test_input_s").fetchall()
    assert r1 == r2

def test_zone_sql_conflict_never_in_auto_zones(tmp_path):
    rows = [
        {
            "retailer": "plazavea",
            "sku_id": "p1",
            "raw_name": "Gaseosa Botella 1.5L",
            "brand": "Inca Kola",
            "gtin": None,
        },
        {
            "retailer": "metro",
            "sku_id": "m1",
            "raw_name": "Gaseosa Botella 3L",
            "brand": "Inca Kola",
            "gtin": None,
        }
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    df = load_day(tmp_path, date(2026, 11, 15))
    feats = extract_v0(df.lazy()).collect()

    con = duckdb.connect()
    build_universe(con, feats)
    zonas = con.sql("select zona from pares").fetchall()
    for (z,) in zonas:
        assert z not in ("Z1", "Z3")

def test_unknown_neither_approves_nor_vetoes(tmp_path):
    # regla de la ausencia: mismo nombre y marca, contenido solo en un lado (g_contenido = 'u'),
    # sin código común -> ni Z3 (aprobación) ni Z5 (veto); queda en Z4
    rows = [
        {
            "retailer": "plazavea",
            "sku_id": "p1",
            "raw_name": "Arroz Extra Costeño 1kg",
            "brand": "Costeño",
            "gtin": None,
        },
        {
            "retailer": "metro",
            "sku_id": "m1",
            "raw_name": "Arroz Extra Costeño",
            "brand": "Costeño",
            "gtin": None,
        }
    ]
    write_day(tmp_path, date(2026, 11, 15), rows)
    df = load_day(tmp_path, date(2026, 11, 15))
    feats = extract_v0(df.lazy()).collect()

    con = duckdb.connect()
    build_universe(con, feats)
    zonas = [z for (z,) in con.sql("select zona from pares").fetchall()]
    assert "Z4" in zonas
    assert "Z3" not in zonas
    assert "Z5" not in zonas
