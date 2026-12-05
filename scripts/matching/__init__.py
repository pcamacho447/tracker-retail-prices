"""Cargador versionado de reglas y diccionarios de matching (`config/matching/`)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RULES_SEMVER = "v1.0.0"
REQUIRED_CONFIG_FILES = (
    "unidades.json",
    "envases.json",
    "marcas.json",
    "stopwords.json",
    "variantes.json",
    "plausibilidad_taxonomia.json",
)
DEFAULT_CONFIG_DIR = Path(__file__).resolve().parent.parent.parent / "config" / "matching"


@dataclass(frozen=True)
class RulesBundle:
    version: str
    rules_hash: str
    config_dir: Path
    unidades: dict[str, Any]
    envases: dict[str, Any]
    marcas: dict[str, Any]
    stopwords: frozenset[str]
    variantes: dict[str, Any]
    plausibilidad_taxonomia: dict[str, Any]


def compute_rules_hash(config_dir: Path) -> str:
    """SHA-256 determinista sobre los nombres ordenados y bytes de los JSON de reglas requeridos."""
    h = hashlib.sha256()
    json_files = sorted(config_dir / req for req in REQUIRED_CONFIG_FILES if (config_dir / req).exists())
    if not json_files:
        raise FileNotFoundError(f"No hay archivos JSON en {config_dir}")
    for fp in json_files:
        h.update(fp.name.encode("utf-8"))
        h.update(b"\x00")
        h.update(fp.read_bytes())
        h.update(b"\x00")
    return h.hexdigest()


def load_rules(config_dir: Path | None = None) -> RulesBundle:
    """Carga y valida los diccionarios versionados de config/matching/."""
    cdir = Path(config_dir) if config_dir is not None else DEFAULT_CONFIG_DIR
    if not cdir.exists():
        raise FileNotFoundError(f"Directorio de configuración no existe: {cdir}")

    for req in REQUIRED_CONFIG_FILES:
        if not (cdir / req).exists():
            raise FileNotFoundError(f"Falta archivo requerido de reglas: {cdir / req}")

    unidades = json.loads((cdir / "unidades.json").read_text(encoding="utf-8"))
    envases = json.loads((cdir / "envases.json").read_text(encoding="utf-8"))
    marcas = json.loads((cdir / "marcas.json").read_text(encoding="utf-8"))
    stopwords_raw = json.loads((cdir / "stopwords.json").read_text(encoding="utf-8"))
    variantes = json.loads((cdir / "variantes.json").read_text(encoding="utf-8"))
    plausibilidad_taxonomia = json.loads((cdir / "plausibilidad_taxonomia.json").read_text(encoding="utf-8"))

    # Validación mínima de esquema
    for key in ("contenido", "pack_palabras", "conteo_unidades", "al_peso_patrones"):
        if key not in unidades:
            raise ValueError(f"unidades.json no tiene la clave requerida '{key}'")
    for key in ("clases", "genericos"):
        if key not in envases:
            raise ValueError(f"envases.json no tiene la clave requerida '{key}'")
    for key in ("genericas", "alias", "submarcas"):
        if key not in marcas:
            raise ValueError(f"marcas.json no tiene la clave requerida '{key}'")
    if "stopwords" not in stopwords_raw:
        raise ValueError("stopwords.json no tiene la clave requerida 'stopwords'")
    for key in ("sinonimos_token", "variantes_criticas"):
        if key not in variantes:
            raise ValueError(f"variantes.json no tiene la clave requerida '{key}'")

    r_hash = compute_rules_hash(cdir)
    version = f"{RULES_SEMVER}+{r_hash[:12]}"

    return RulesBundle(
        version=version,
        rules_hash=r_hash,
        config_dir=cdir,
        unidades=unidades,
        envases=envases,
        marcas=marcas,
        stopwords=frozenset(stopwords_raw["stopwords"]),
        variantes=variantes,
        plausibilidad_taxonomia=plausibilidad_taxonomia,
    )
