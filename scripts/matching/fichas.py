"""Generador incremental de fichas de producto en Silver (`data/tablas/fichas/fichas.parquet`)."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any

import duckdb
import polars as pl

from scripts.matching import RulesBundle, load_rules
from scripts.matching.extractor import CompiledRules, extract_record_v1
from scripts.matching.plausibilidad import CompiledTaxonomyRules, classify_taxonomy_plausibility

LIMA_TZ = timezone(timedelta(hours=-5))
_RE_WS = re.compile(r"\s+")

FICHAS_SCHEMA: dict[str, pl.DataType | type[pl.DataType]] = {
    "retailer": pl.String,
    "sku_id": pl.String,
    "huella": pl.String,
    "version_reglas": pl.String,
    "fecha_proceso": pl.String,
    "orig_tipo_producto": pl.String,
    "orig_contenido_neto": pl.String,
    "orig_presentacion": pl.String,
    "orig_unidades_pack": pl.String,
    "marca_norm": pl.String,
    "marca_madre": pl.String,
    "marca_estado": pl.String,
    "combo": pl.Boolean,
    "al_peso": pl.Boolean,
    "unidades": pl.Int64,
    "unidades_estado": pl.String,
    "contenido_valor": pl.Float64,
    "contenido_unidad": pl.String,
    "contenido_es": pl.String,
    "contenido_total": pl.Float64,
    "contenido_unidad_base": pl.String,
    "contenido_estado": pl.String,
    "medida_base": pl.String,
    "factor_base": pl.Float64,
    "envase": pl.String,
    "envase_estado": pl.String,
    "tokens_sin_explicar": pl.List(pl.String),
    "estado_ficha": pl.String,
    "clase_taxonomia": pl.String,
    "es_fmcg_core": pl.Boolean,
    "motivo_taxonomia": pl.String,
}


def collapse_ws(val: str | None) -> str:
    if val is None:
        return ""
    return _RE_WS.sub(" ", str(val)).strip()


def compute_fingerprint(
    raw_name: str | None,
    brand: str | None,
    category_path: str | None,
    gtin: str | None,
    gtin_interno: bool | None,
    orig_tipo: str | None,
    orig_contenido: str | None,
    orig_presentacion: str | None,
    orig_unidades: str | None,
) -> str:
    """Huella SHA-256 estable con espacios colapsados (§ 7.5)."""
    payload = [
        collapse_ws(raw_name),
        collapse_ws(brand),
        collapse_ws(category_path),
        collapse_ws(gtin),
        bool(gtin_interno) if gtin_interno is not None else False,
        collapse_ws(orig_tipo),
        collapse_ws(orig_contenido),
        collapse_ws(orig_presentacion),
        collapse_ws(orig_unidades),
    ]
    canon = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def _clean_orig_val(val: str | None, placeholder: str | None = None) -> str | None:
    if val is None:
        return None
    s = collapse_ws(val)
    if not s or s.lower() in ("no indica", "n/a", "na", "null", "none", "-"):
        return None
    if placeholder and s.lower() == placeholder.lower():
        return None
    return s


def extract_source_attributes_from_bronze(repo: Path, dt: str | None = None) -> dict[tuple[str, str], dict[str, str | None]]:
    """Extrae atributos de origen (Metro/Wong Tipo de Producto; Plaza Vea Contenido/Presentación/Pack)
    desde el bronze disponible en disco sin modificar ningún archivo.
    """
    bronze_root = repo / "data" / "bronze"
    if not bronze_root.exists():
        return {}

    if dt:
        dt_dirs = [bronze_root / f"dt={dt}"] if (bronze_root / f"dt={dt}").exists() else []
    else:
        dt_dirs = sorted(p for p in bronze_root.glob("dt=*") if p.is_dir())
        # Leer solo el día más reciente completo (1 día basta para atributos de origen; evita multiplicar RAM)
        dt_dirs = dt_dirs[-1:]

    out: dict[tuple[str, str], dict[str, str | None]] = {}
    con = duckdb.connect()
    try:
        con.execute("SET preserve_insertion_order=false; SET threads=1;")
        for ddir in dt_dirs:
            for ret in ("metro", "wong", "plazavea"):
                rdir = ddir / f"retailer={ret}"
                if not rdir.exists():
                    continue
                pqs = sorted(rdir.glob("part-*.parquet"))
                for pq in pqs:
                    pq_s = pq.as_posix()
                    # Leer en streaming con fetchmany para no materializar JSON enormes en RAM
                    if ret in ("metro", "wong"):
                        cur = con.execute(
                            f"""
                            SELECT sku_id,
                                   json_extract_string(raw_payload, '$."Tipo de Producto"[0]') AS orig_tipo
                            FROM read_parquet('{pq_s}')
                            WHERE raw_payload IS NOT NULL
                            """
                        )
                        while True:
                            batch = cur.fetchmany(2000)
                            if not batch:
                                break
                            for sku_id, orig_tipo in batch:
                                t_clean = _clean_orig_val(orig_tipo, placeholder="Tipo de Producto")
                                if t_clean is None:
                                    continue
                                key = (ret, str(sku_id))
                                prev = out.get(key, {})
                                out[key] = {
                                    "orig_tipo_producto": t_clean or prev.get("orig_tipo_producto"),
                                    "orig_contenido_neto": prev.get("orig_contenido_neto"),
                                    "orig_presentacion": prev.get("orig_presentacion"),
                                    "orig_unidades_pack": prev.get("orig_unidades_pack"),
                                }
                    else:
                        cur = con.execute(
                            f"""
                            SELECT sku_id,
                                   coalesce(
                                       json_extract_string(raw_payload, '$."Contenido Neto"[0]'),
                                       json_extract_string(raw_payload, '$."Volumen Neto"[0]')
                                   ) AS orig_cont,
                                   json_extract_string(raw_payload, '$."Presentación/Empaque"[0]') AS orig_pres,
                                   json_extract_string(raw_payload, '$."Unidades Por Paquete"[0]') AS orig_unid
                            FROM read_parquet('{pq_s}')
                            WHERE raw_payload IS NOT NULL
                            """
                        )
                        while True:
                            batch = cur.fetchmany(2000)
                            if not batch:
                                break
                            for sku_id, orig_cont, orig_pres, orig_unid in batch:
                                c_cl = _clean_orig_val(orig_cont)
                                p_cl = _clean_orig_val(orig_pres)
                                u_cl = _clean_orig_val(orig_unid)
                                if c_cl is None and p_cl is None and u_cl is None:
                                    continue
                                key = (ret, str(sku_id))
                                prev = out.get(key, {})
                                out[key] = {
                                    "orig_tipo_producto": prev.get("orig_tipo_producto"),
                                    "orig_contenido_neto": c_cl or prev.get("orig_contenido_neto"),
                                    "orig_presentacion": p_cl or prev.get("orig_presentacion"),
                                    "orig_unidades_pack": u_cl or prev.get("orig_unidades_pack"),
                                }
    finally:
        con.close()
    return out


def _estado_ficha(ext: dict[str, Any]) -> str:
    if ext["contenido_estado"] == "ambiguo" or ext["unidades_estado"] == "ambiguo":
        return "ambiguo"
    if ext["combo"] or ext["al_peso"]:
        return "ok" if ext["marca_estado"] == "ok" else "parcial"
    if ext["marca_estado"] == "ok" and ext["unidades_estado"] == "ok" and ext["contenido_estado"] == "ok":
        return "ok"
    return "parcial"


def load_products_catalog(repo: Path) -> pl.DataFrame:
    """Carga los productos vigentes (último registro por retailer, sku_id) desde data/tablas/productos/*.parquet."""
    prod_dir = repo / "data" / "tablas" / "productos"
    pqs = sorted(prod_dir.glob("*.parquet")) if prod_dir.exists() else []
    if not pqs:
        raise FileNotFoundError(f"No se encontraron archivos Parquet en {prod_dir}")

    paths_sql = ", ".join(f"'{p.as_posix()}'" for p in pqs)
    con = duckdb.connect()
    try:
        df = con.sql(
            f"""
            SELECT retailer, sku_id, raw_name, brand, category_path, gtin, gtin_interno, measurement_unit
            FROM (
                SELECT *, ROW_NUMBER() OVER (
                    PARTITION BY retailer, sku_id
                    ORDER BY last_seen DESC
                ) AS rn
                FROM read_parquet([{paths_sql}], union_by_name=true)
            )
            WHERE rn = 1
            ORDER BY retailer, sku_id
            """
        ).pl()
    finally:
        con.close()
    return df


def build_fichas(
    repo: Path,
    rules: RulesBundle | None = None,
    dt: str | None = None,
    dry_run: bool = False,
    out_path: Path | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Construye o actualiza incrementalmente data/tablas/fichas/fichas.parquet."""
    repo = Path(repo).resolve()
    bundle = rules if rules is not None else load_rules()
    compiled = CompiledRules(bundle)
    taxo_rules = CompiledTaxonomyRules(bundle.plausibilidad_taxonomia)
    target = out_path if out_path is not None else (repo / "data" / "tablas" / "fichas" / "fichas.parquet")

    df_prods = load_products_catalog(repo)
    orig_attrs = extract_source_attributes_from_bronze(repo, dt=dt)

    prev_by_key: dict[tuple[str, str], dict[str, Any]] = {}
    if target.exists():
        prev_df = pl.read_parquet(target)
        for row in prev_df.to_dicts():
            prev_by_key[(str(row["retailer"]), str(row["sku_id"]))] = row

    now_iso = datetime.now(LIMA_TZ).isoformat()
    critical_cols = ("marca_norm", "combo", "al_peso", "unidades", "contenido_total", "contenido_unidad_base", "envase", "clase_taxonomia")

    new_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()
    n_reused = 0
    n_reprocessed = 0
    n_new = 0
    n_changed_critical = 0

    for prod in df_prods.to_dicts():
        ret = str(prod["retailer"])
        sid = str(prod["sku_id"])
        key = (ret, sid)
        seen_keys.add(key)
        prev = prev_by_key.get(key)
        bronze_a = orig_attrs.get(key, {})

        # Conservar atributos de origen previos si el bronze reciente ya no trae ese SKU
        orig_tipo = bronze_a.get("orig_tipo_producto") or (prev.get("orig_tipo_producto") if prev else None)
        orig_cont = bronze_a.get("orig_contenido_neto") or (prev.get("orig_contenido_neto") if prev else None)
        orig_pres = bronze_a.get("orig_presentacion") or (prev.get("orig_presentacion") if prev else None)
        orig_unid = bronze_a.get("orig_unidades_pack") or (prev.get("orig_unidades_pack") if prev else None)

        huella = compute_fingerprint(
            prod.get("raw_name"),
            prod.get("brand"),
            prod.get("category_path"),
            prod.get("gtin"),
            prod.get("gtin_interno"),
            orig_tipo,
            orig_cont,
            orig_pres,
            orig_unid,
        )

        if (
            not force
            and prev is not None
            and prev.get("huella") == huella
            and prev.get("version_reglas") == bundle.version
            and all(k in prev for k in FICHAS_SCHEMA)
        ):
            n_reused += 1
            new_rows.append(prev)
            continue

        ext = extract_record_v1(
            prod.get("raw_name"),
            prod.get("brand"),
            prod.get("measurement_unit"),
            compiled,
            orig_attrs={
                "orig_tipo_producto": orig_tipo,
                "orig_contenido_neto": orig_cont,
                "orig_presentacion": orig_pres,
                "orig_unidades_pack": orig_unid,
            },
        )
        taxo = classify_taxonomy_plausibility(
            retailer=ret,
            raw_name=prod.get("raw_name"),
            brand=prod.get("brand"),
            category_path=prod.get("category_path"),
            departamento=None,
            orig_tipo_producto=orig_tipo,
            rules=taxo_rules,
        )
        row_out = {
            "retailer": ret,
            "sku_id": sid,
            "huella": huella,
            "version_reglas": bundle.version,
            "fecha_proceso": now_iso,
            "orig_tipo_producto": orig_tipo,
            "orig_contenido_neto": orig_cont,
            "orig_presentacion": orig_pres,
            "orig_unidades_pack": orig_unid,
            "marca_norm": ext["marca_norm"],
            "marca_madre": ext["marca_madre"],
            "marca_estado": ext["marca_estado"],
            "combo": ext["combo"],
            "al_peso": ext["al_peso"],
            "unidades": ext["unidades"],
            "unidades_estado": ext["unidades_estado"],
            "contenido_valor": ext["contenido_valor"],
            "contenido_unidad": ext["contenido_unidad"],
            "contenido_es": ext["contenido_es"],
            "contenido_total": ext["contenido_total"],
            "contenido_unidad_base": ext["contenido_unidad_base"],
            "contenido_estado": ext["contenido_estado"],
            "medida_base": ext["medida_base"],
            "factor_base": ext["factor_base"],
            "envase": ext["envase"],
            "envase_estado": ext["envase_estado"],
            "tokens_sin_explicar": ext["tokens_sin_explicar"],
            "estado_ficha": _estado_ficha(ext),
            "clase_taxonomia": taxo.clase_taxonomia,
            "es_fmcg_core": taxo.es_fmcg_core,
            "motivo_taxonomia": taxo.motivo_taxonomia,
        }
        new_rows.append(row_out)

        if prev is None:
            n_new += 1
        else:
            n_reprocessed += 1
            if any(prev.get(c) != row_out.get(c) for c in critical_cols):
                n_changed_critical += 1

    # Conservar fichas históricas de bimestres archivados que ya no estén en data/tablas/productos/ (semántica upsert)
    n_preserved_hist = 0
    for key, prev_row in prev_by_key.items():
        if key not in seen_keys:
            row_copy = dict(prev_row)
            row_copy.setdefault("clase_taxonomia", "fmcg_valido")
            row_copy.setdefault("es_fmcg_core", True)
            row_copy.setdefault("motivo_taxonomia", None)
            new_rows.append(row_copy)
            n_preserved_hist += 1
    new_rows.sort(key=lambda r: (str(r["retailer"]), str(r["sku_id"])))

    if not dry_run:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_target = target.with_suffix(".parquet.tmp")
        pl.DataFrame(new_rows, schema=FICHAS_SCHEMA).write_parquet(tmp_target)
        tmp_target.replace(target)

    n_orig_tipo = sum(1 for r in new_rows if r.get("orig_tipo_producto"))
    n_orig_cont = sum(1 for r in new_rows if r.get("orig_contenido_neto"))
    n_orig_pres = sum(1 for r in new_rows if r.get("orig_presentacion"))
    n_ok = sum(1 for r in new_rows if r.get("estado_ficha") == "ok")
    n_amb = sum(1 for r in new_rows if r.get("estado_ficha") == "ambiguo")
    n_par = sum(1 for r in new_rows if r.get("estado_ficha") == "parcial")

    return {
        "total": len(new_rows),
        "nuevos": n_new,
        "reprocesados": n_reprocessed,
        "sin_cambios": n_reused,
        "cambios_atributos_criticos": n_changed_critical,
        "version_reglas": bundle.version,
        "estado": {"ok": n_ok, "parcial": n_par, "ambiguo": n_amb},
        "origen": {"tipo_producto": n_orig_tipo, "contenido_neto": n_orig_cont, "presentacion": n_orig_pres},
        "dry_run": dry_run,
        "path": str(target),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Construir fichas de productos en Silver (incremental).")
    parser.add_argument("--repo", default=".", help="Raíz del repositorio")
    parser.add_argument("--dt", default=None, help="Fecha YYYY-MM-DD de bronze para atributos de origen (opcional)")
    parser.add_argument("--dry-run", action="store_true", help="Mostrar cambios sin escribir a disco")
    parser.add_argument("--force", action="store_true", help="Reprocesar todas las fichas ignorando caché")
    args = parser.parse_args(argv)

    stats = build_fichas(Path(args.repo), dt=args.dt, dry_run=args.dry_run, force=args.force)
    prefix = "[DRY-RUN] " if stats["dry_run"] else ""
    print(f"{prefix}Fichas v1 ({stats['version_reglas']}): total={stats['total']} nuevos={stats['nuevos']} reprocesados={stats['reprocesados']} sin_cambios={stats['sin_cambios']} cambios_criticos={stats['cambios_atributos_criticos']}")
    print(f"  Estados: ok={stats['estado']['ok']} parcial={stats['estado']['parcial']} ambiguo={stats['estado']['ambiguo']}")
    print(f"  Atributos de origen: tipo_producto={stats['origen']['tipo_producto']} contenido_neto={stats['origen']['contenido_neto']} presentacion={stats['origen']['presentacion']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
