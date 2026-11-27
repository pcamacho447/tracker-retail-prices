from __future__ import annotations

from pathlib import Path
import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.matching.promociones import EffectivePromo, parse_promocion_texto


def test_parse_2x1_and_3x2() -> None:
    res = parse_promocion_texto("2x1 en leches seleccionadas", selling_price=5.00)
    assert isinstance(res, EffectivePromo)
    assert res.unidades == 2
    assert res.unidades_requeridas == 2
    assert res.precio_total == 5.00
    assert res.precio_total_combo == 5.00
    assert res.precio_unitario_efectivo == 2.50

    res32 = parse_promocion_texto("Tag-p3x2|Tag - Metro Jugos", selling_price=6.00)
    assert res32 is not None
    assert res32.unidades == 3
    assert res32.precio_total == 12.00
    assert res32.precio_unitario_efectivo == 4.00


def test_parse_segundo_al_porcentaje() -> None:
    res = parse_promocion_texto("2do al 70% de descuento", selling_price=10.00)
    assert res is not None
    assert res.unidades == 2
    assert res.precio_total == 13.00
    assert res.precio_unitario_efectivo == 6.50

    res_tag = parse_promocion_texto("Tag-p2con40|Tag - Wong Cuidado Bucal Colgate del 23al29 Noviembre", selling_price=10.00)
    assert res_tag is not None
    assert res_tag.unidades == 2
    assert res_tag.precio_total == 16.00
    assert res_tag.precio_unitario_efectivo == 8.00

    res_tottus_a = parse_promocion_texto("2do a 50% en seleccionados", selling_price=12.00)
    assert res_tottus_a is not None
    assert res_tottus_a.unidades == 2
    assert res_tottus_a.precio_total == 18.00
    assert res_tottus_a.precio_unitario_efectivo == 9.00
    assert res_tottus_a.tipo_promo == "2do_al_50pct"


def test_parse_nx_precio_fijo_y_tags_reales() -> None:
    res = parse_promocion_texto("Lleva 3 por S/ 12.00", selling_price=5.00)
    assert res is not None
    assert res.unidades == 3
    assert res.precio_total == 12.00
    assert res.precio_unitario_efectivo == 4.00

    res_wong = parse_promocion_texto("Tag-p2x23.90|Tag - Wong Desodorantes Nivea del 09al30 Noviembre", selling_price=15.00)
    assert res_wong is not None
    assert res_wong.unidades == 2
    assert res_wong.precio_total == 23.90
    assert res_wong.precio_unitario_efectivo == 11.95

    res_tottus = parse_promocion_texto("2X28.9", selling_price=17.90)
    assert res_tottus is not None
    assert res_tottus.unidades == 2
    assert res_tottus.precio_total == 28.90
    assert res_tottus.precio_unitario_efectivo == 14.45


def test_parse_rejects_malformed_and_non_discount_promos() -> None:
    assert parse_promocion_texto("2 x S/ NaN", selling_price=10.00) is None
    assert parse_promocion_texto("Lleva 2do con desc", selling_price=10.00) is None
    assert parse_promocion_texto("TARJETA OH - PVEA", selling_price=10.00) is None
    assert parse_promocion_texto("2x1", selling_price=0.0) is None
    assert parse_promocion_texto("2x1", selling_price=float("nan")) is None
    assert parse_promocion_texto("Lleva 2 por S/ 25.00", selling_price=10.00) is None
    assert parse_promocion_texto("2do al 150% de descuento", selling_price=10.00) is None
