import sys
from datetime import date
from pathlib import Path
import pyarrow as pa
import pyarrow.parquet as pq

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from scripts.tables import (
    PRECIOS_SCHEMA,
    PRODUCTOS_SCHEMA,
    precios_path,
    productos_path,
    period_of,
)

def write_day(repo: Path, dt: date, rows: list[dict]) -> None:
    """Escribe precios y productos con PRECIOS_SCHEMA y PRODUCTOS_SCHEMA en las rutas de precios_path y productos_path.
    Las columnas que falten en rows van nulas.
    """
    seen_products = set()
    precios_records = []
    productos_records = []

    for r in rows:
        p_row = {field.name: r.get(field.name, None) for field in PRECIOS_SCHEMA}
        p_row["dt"] = dt
        precios_records.append(p_row)

        prod_key = (r.get("retailer"), r.get("sku_id"))
        if prod_key not in seen_products:
            seen_products.add(prod_key)
            prod_row = {field.name: r.get(field.name, None) for field in PRODUCTOS_SCHEMA}
            productos_records.append(prod_row)

    p_table = pa.Table.from_pylist(precios_records, schema=PRECIOS_SCHEMA)
    prod_table = pa.Table.from_pylist(productos_records, schema=PRODUCTOS_SCHEMA)

    p_file = precios_path(repo, dt)
    prod_file = productos_path(repo, period_of(dt))

    p_file.parent.mkdir(parents=True, exist_ok=True)
    prod_file.parent.mkdir(parents=True, exist_ok=True)

    pq.write_table(p_table, p_file, compression="zstd")
    pq.write_table(prod_table, prod_file, compression="zstd")
