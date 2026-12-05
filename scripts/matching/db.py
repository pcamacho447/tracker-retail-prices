"""Cliente minimalista y seguro sobre psql y pg_dump (sin dependencias externas)."""

from __future__ import annotations

import csv
import hashlib
import io
import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Any
from collections.abc import Iterable, Mapping, Sequence

DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parent.parent.parent / "sql" / "migrations"
_SQL_IDENT_RE = re.compile(r"^[a-z_][a-z0-9_]*$")


class PostgresError(RuntimeError):
    """Error ejecutando psql o pg_dump."""


def _pg_bin(name: str) -> str:
    """Resuelve el binario cliente de PostgreSQL más reciente compatible (evita desajuste 12 vs 14+)."""
    override = os.environ.get("PG_BIN_DIR")
    if override:
        cand = Path(override) / name
        if cand.exists():
            return str(cand)
    pg_root = Path("/usr/lib/postgresql")
    if pg_root.exists():
        versions: list[tuple[int, Path]] = []
        for entry in pg_root.iterdir():
            if entry.is_dir() and entry.name.isdigit():
                bin_path = entry / "bin" / name
                if bin_path.exists():
                    versions.append((int(entry.name), bin_path))
        if versions:
            versions.sort(key=lambda x: x[0], reverse=True)
            return str(versions[0][1])
    return name


def _base_psql_cmd(database: str | None = None, extra_args: Sequence[str] = ()) -> list[str]:
    cmd = [_pg_bin("psql"), "-v", "ON_ERROR_STOP=1", "--no-psqlrc", "--quiet"]
    if database:
        cmd.extend(["-d", database])
    cmd.extend(extra_args)
    return cmd


def _clean_env(env: dict[str, str] | None = None) -> dict[str, str]:
    merged = dict(os.environ)
    if env:
        merged.update(env)
    return merged


def run_sql(
    sql: str,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
    tuples_only: bool = False,
) -> str:
    """Ejecuta un script SQL vía stdin en psql. Nunca incluye contraseñas en CLI."""
    extra = ["-t", "-A"] if tuples_only else []
    cmd = _base_psql_cmd(database=database, extra_args=extra)
    proc = subprocess.run(
        cmd,
        input=sql,
        text=True,
        capture_output=True,
        env=_clean_env(env),
        check=False,
    )
    if proc.returncode != 0:
        raise PostgresError(f"psql falló (rc={proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout


def run_sql_file(
    path: Path,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> str:
    cmd = _base_psql_cmd(database=database, extra_args=["-f", str(path)])
    proc = subprocess.run(
        cmd,
        text=True,
        capture_output=True,
        env=_clean_env(env),
        check=False,
    )
    if proc.returncode != 0:
        raise PostgresError(f"psql -f {path.name} falló (rc={proc.returncode}): {proc.stderr.strip()}")
    return proc.stdout


def query_csv(
    select_sql: str,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> list[dict[str, str]]:
    """Ejecuta un SELECT usando COPY (...) TO STDOUT WITH (FORMAT csv, HEADER true)."""
    clean_sql = select_sql.strip().rstrip(";")
    copy_sql = f"COPY ({clean_sql}) TO STDOUT WITH (FORMAT csv, HEADER true, NULL '__PG_NULL__');"
    out = run_sql(copy_sql, database=database, env=env)
    if not out.strip():
        return []
    reader = csv.DictReader(io.StringIO(out))
    rows: list[dict[str, Any]] = []
    for row in reader:
        cleaned = {k: (None if v == "__PG_NULL__" else v) for k, v in row.items()}
        rows.append(cleaned)
    return rows


def has_columns(
    table: str,
    columns: Sequence[str],
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> bool:
    """Retorna True si todas las columnas existen en la tabla resuelta vía search_path."""
    if not _SQL_IDENT_RE.match(table):
        raise ValueError(f"Identificador de tabla SQL inválido: {table!r}")
    cols = list(dict.fromkeys(columns))
    for col in cols:
        if not _SQL_IDENT_RE.match(col):
            raise ValueError(f"Identificador de columna SQL inválido: {col!r}")
    if not cols:
        return True
    in_list = ", ".join(f"'{c}'" for c in cols)
    rows = query_csv(
        f"""
        SELECT count(*)::int AS cnt
        FROM pg_attribute
        WHERE attrelid = to_regclass('{table}')
          AND attnum > 0
          AND NOT attisdropped
          AND attname IN ({in_list})
        """,
        database=database,
        env=env,
    )
    if not rows:
        return False
    return int(rows[0]["cnt"]) == len(cols)


def format_csv_rows(rows: Iterable[Sequence[Any]], null_token: str = "__PG_NULL__") -> str:
    """Serializa filas a CSV seguro para PostgreSQL COPY WITH (FORMAT csv, NULL '__PG_NULL__')."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for row in rows:
        out_row = []
        for val in row:
            if val is None:
                out_row.append(null_token)
            elif isinstance(val, bool):
                out_row.append("true" if val else "false")
            else:
                out_row.append(str(val))
        writer.writerow(out_row)
    return buf.getvalue()


def execute_transaction_with_csv(
    sql_template: str,
    csv_files: Mapping[str, Iterable[Sequence[Any]]],
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> str:
    """Ejecuta una transacción atómica BEGIN...COMMIT donde sql_template referencia
    placeholders `{nombre}` que se reemplazan por rutas absolutas de archivos CSV temporales (0600)
    usados con `\\copy <tabla> FROM '<ruta>' WITH (FORMAT csv, NULL '__PG_NULL__')`.

    Si cualquier instrucción falla, PostgreSQL hace ROLLBACK automático y se borran los temporales.
    """
    with tempfile.TemporaryDirectory(prefix="retail_pg_copy_") as tmpdir:
        os.chmod(tmpdir, 0o700)
        paths: dict[str, str] = {}
        for name, rows in csv_files.items():
            fp = Path(tmpdir) / f"{name}.csv"
            content = format_csv_rows(rows)
            fp.write_text(content, encoding="utf-8")
            os.chmod(fp, 0o600)
            paths[name] = fp.as_posix()

        rendered_sql = sql_template.format(**paths)
        script_path = Path(tmpdir) / "tx.sql"
        script_path.write_text(rendered_sql, encoding="utf-8")
        os.chmod(script_path, 0o600)
        return run_sql_file(script_path, database=database, env=env)


def check_connection(*, database: str | None = None, env: dict[str, str] | None = None) -> dict[str, str]:
    """Comprueba conectividad básica a PostgreSQL sin exponer credenciales."""
    rows = query_csv(
        "SELECT current_database() AS db, current_user AS usr, current_setting('server_version') AS ver",
        database=database,
        env=env,
    )
    if not rows:
        raise PostgresError("PostgreSQL respondió vacío a SELECT current_database().")
    return rows[0]


def apply_migrations(
    migrations_dir: Path | None = None,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, list[str]]:
    """Aplica migraciones SQL numeradas en orden, validando SHA-256 de las ya aplicadas."""
    mdir = Path(migrations_dir) if migrations_dir is not None else DEFAULT_MIGRATIONS_DIR
    files = sorted(mdir.glob("*.sql"))
    if not files:
        raise FileNotFoundError(f"No hay archivos .sql en {mdir}")

    # Asegurar tabla schema_migrations antes de consultar
    run_sql(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            filename    VARCHAR(128) PRIMARY KEY,
            sha256      VARCHAR(64) NOT NULL,
            applied_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        """,
        database=database,
        env=env,
    )

    applied_rows = query_csv(
        "SELECT filename, sha256 FROM schema_migrations ORDER BY filename",
        database=database,
        env=env,
    )
    applied_map = {r["filename"]: r["sha256"] for r in applied_rows}

    newly_applied: list[str] = []
    skipped: list[str] = []

    for fp in files:
        file_hash = hashlib.sha256(fp.read_bytes()).hexdigest()
        if fp.name in applied_map:
            if applied_map[fp.name] != file_hash:
                raise PostgresError(
                    f"Migración ya aplicada '{fp.name}' fue modificada en disco "
                    f"(esperado {applied_map[fp.name]}, actual {file_hash})."
                )
            skipped.append(fp.name)
            continue

        sql_body = fp.read_text(encoding="utf-8")
        wrapped = (
            "BEGIN;\n"
            + sql_body
            + "\n"
            + f"INSERT INTO schema_migrations (filename, sha256) VALUES ('{fp.name}', '{file_hash}') "
            + "ON CONFLICT (filename) DO NOTHING;\n"
            + "COMMIT;\n"
        )
        run_sql(wrapped, database=database, env=env)
        newly_applied.append(fp.name)

    return {"applied": newly_applied, "skipped": skipped}


def rotate_backups(
    backup_dir: Path,
    *,
    keep: int = 4,
    pattern: str = "retail_intel_*.dump",
) -> list[Path]:
    """Conserva los `keep` respaldos `.dump` más recientes y elimina los antiguos (y su `.sha256`)."""
    backup_dir = Path(backup_dir)
    if keep < 1 or not backup_dir.exists():
        return []
    dumps = sorted(backup_dir.glob(pattern), key=lambda p: (p.stat().st_mtime, p.name), reverse=True)
    deleted: list[Path] = []
    for old_dump in dumps[keep:]:
        sha_path = Path(str(old_dump) + ".sha256")
        if sha_path.exists():
            sha_path.unlink()
        old_dump.unlink()
        deleted.append(old_dump)
    return deleted


def backup_db(
    out_path: Path,
    *,
    database: str | None = None,
    env: dict[str, str] | None = None,
    keep: int = 4,
) -> dict[str, str]:
    """Genera un respaldo custom de PostgreSQL con pg_dump, escribe .sha256 y rota antiguos."""
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = out_path.with_suffix(out_path.suffix + ".tmp")

    cmd = [_pg_bin("pg_dump"), "--format=custom", "--no-owner", "--no-acl", "-f", str(tmp_path)]
    if database:
        cmd.extend(["-d", database])

    proc = subprocess.run(
        cmd,
        text=True,
        capture_output=True,
        env=_clean_env(env),
        check=False,
    )
    if proc.returncode != 0:
        if tmp_path.exists():
            tmp_path.unlink()
        raise PostgresError(f"pg_dump falló (rc={proc.returncode}): {proc.stderr.strip()}")

    tmp_path.replace(out_path)
    sha = hashlib.sha256(out_path.read_bytes()).hexdigest()
    sha_path = Path(str(out_path) + ".sha256")
    sha_path.write_text(f"{sha}  {out_path.name}\n", encoding="utf-8")
    rotate_backups(out_path.parent, keep=keep)
    return {"dump_path": str(out_path), "sha256_path": str(sha_path), "sha256": sha}
