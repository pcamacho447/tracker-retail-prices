"""Clasificador determinístico de plausibilidad taxonómica para capa Silver (`fichas.py`)."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any


def _norm(text: str | None) -> str:
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", str(text).lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return re.sub(r"\s+", " ", s).strip()


def derive_departamento(retailer: str, category_path: str | None, departamento: str | None = None) -> str:
    """Deriva el departamento normalizado cuando no viene explícito en productos."""
    if departamento and departamento.strip():
        return _norm(departamento)
    cp = (category_path or "").strip()
    if not cp:
        return ""
    if retailer == "tottus" or re.match(r"^J\d{2,}", cp, re.IGNORECASE):
        if cp.upper().startswith(("J1102", "J1104", "J11")):
            return "belleza, higiene y salud"
        return _norm(cp)
    parts = [p.strip() for p in cp.split("/") if p.strip()]
    return _norm(parts[0]) if parts else ""


@dataclass(frozen=True)
class TaxonomyPlausibility:
    clase_taxonomia: str
    es_fmcg_core: bool
    motivo_taxonomia: str | None


class CompiledTaxonomyRules:
    """Compila patrones de `config/matching/plausibilidad_taxonomia.json`."""

    def __init__(self, cfg: dict[str, Any]) -> None:
        self.departamentos_higiene_belleza = {_norm(d) for d in cfg.get("departamentos_higiene_belleza", [])}
        self.departamentos_fuera_de_alcance = {_norm(d) for d in cfg.get("departamentos_fuera_de_alcance", [])}
        self.marcas_electrobelleza = {_norm(m) for m in cfg.get("marcas_electrobelleza", [])}

        self.re_rutas_fuera = [re.compile(p, re.IGNORECASE) for p in cfg.get("rutas_fuera_de_alcance", [])]
        self.re_rutas_electro = [re.compile(p, re.IGNORECASE) for p in cfg.get("rutas_electrobelleza", [])]
        self.re_excl = [re.compile(p, re.IGNORECASE) for p in cfg.get("exclusiones_consumibles", [])]
        self.re_sec_cabello = [re.compile(p, re.IGNORECASE) for p in cfg.get("contexto_secadora_cabello", [])]
        self.re_electro_tit = [re.compile(p, re.IGNORECASE) for p in cfg.get("patrones_electrobelleza_titulo", [])]
        self.re_durable_tit = [re.compile(p, re.IGNORECASE) for p in cfg.get("patrones_durable_hogar_titulo", [])]
        self.re_durable_orig = [re.compile(p, re.IGNORECASE) for p in cfg.get("patrones_durable_hogar_orig_tipo", [])]
        self.re_auto_tit = [re.compile(p, re.IGNORECASE) for p in cfg.get("patrones_durable_auto_titulo", [])]
        self.re_auto_orig = [re.compile(p, re.IGNORECASE) for p in cfg.get("patrones_durable_auto_orig_tipo", [])]
        self.re_secadora_lit = re.compile(r"\bsecadora?\b", re.IGNORECASE)


def _any_match(patterns: list[re.Pattern[str]], text: str) -> re.Match[str] | None:
    for pat in patterns:
        m = pat.search(text)
        if m:
            return m
    return None


def classify_taxonomy_plausibility(
    *,
    retailer: str,
    raw_name: str | None,
    brand: str | None,
    category_path: str | None,
    departamento: str | None,
    orig_tipo_producto: str | None,
    rules: CompiledTaxonomyRules,
) -> TaxonomyPlausibility:
    """Clasifica un SKU en Silver según coherencia taxonómica (estático, sin precios)."""
    name_n = _norm(raw_name)
    brand_n = _norm(brand)
    cp_n = _norm(category_path)
    dept_n = derive_departamento(retailer, category_path, departamento)
    orig_n = _norm(orig_tipo_producto)

    # 1. Fuera de alcance explícito
    if dept_n in rules.departamentos_fuera_de_alcance or _any_match(rules.re_rutas_fuera, cp_n):
        return TaxonomyPlausibility(
            clase_taxonomia="fuera_de_alcance",
            es_fmcg_core=False,
            motivo_taxonomia=f"Ruta o departamento fuera de alcance FMCG ({departamento or category_path})",
        )

    # 2. Exclusión temprana de consumibles con palabras trampa
    if _any_match(rules.re_excl, name_n) or (orig_n and _any_match(rules.re_excl, orig_n)):
        return TaxonomyPlausibility("fmcg_valido", True, None)

    # 3. Electrobelleza / salud (antes que durable genérico para proteger secadoras de cabello)
    is_hygiene = dept_n in rules.departamentos_higiene_belleza or any(
        k in dept_n for k in ("higiene", "belleza", "cuidado personal", "dermocosmetica")
    )
    if _any_match(rules.re_rutas_electro, cp_n):
        return TaxonomyPlausibility(
            clase_taxonomia="durable_electrobelleza_salud",
            es_fmcg_core=False,
            motivo_taxonomia=f"Electrobelleza/salud en ruta dedicada ({category_path})",
        )
    if is_hygiene:
        if rules.re_secadora_lit.search(name_n) and (
            _any_match(rules.re_sec_cabello, name_n) or brand_n in rules.marcas_electrobelleza
        ):
            return TaxonomyPlausibility(
                clase_taxonomia="durable_electrobelleza_salud",
                es_fmcg_core=False,
                motivo_taxonomia=f"Secadora de cabello / electrobelleza ({brand or 'sin marca'})",
            )
        if _any_match(rules.re_electro_tit, name_n):
            return TaxonomyPlausibility(
                clase_taxonomia="durable_electrobelleza_salud",
                es_fmcg_core=False,
                motivo_taxonomia="Artículo de electrobelleza o salud en departamento de cuidado personal",
            )

    # 4. Automotriz durable en limpieza
    if ("automovil" in cp_n or "auto" in orig_n) and (
        _any_match(rules.re_auto_tit, name_n) or (orig_n and _any_match(rules.re_auto_orig, orig_n))
    ):
        return TaxonomyPlausibility(
            clase_taxonomia="durable_automotriz_en_limpieza",
            es_fmcg_core=False,
            motivo_taxonomia="Accesorio/herramienta automotriz durable en departamento de limpieza",
        )

    # 5. Mal categorizado del retailer (durables hogar en FMCG, excluyendo mascotas)
    if dept_n != "mascotas":
        m_orig = _any_match(rules.re_durable_orig, orig_n) if orig_n else None
        m_tit = _any_match(rules.re_durable_tit, name_n)
        m_sec = rules.re_secadora_lit.search(name_n)
        if m_orig or m_tit or m_sec:
            return TaxonomyPlausibility(
                clase_taxonomia="mal_categorizado_retailer",
                es_fmcg_core=False,
                motivo_taxonomia=f"Producto duradero/hogar ubicado dentro de '{departamento or category_path}'",
            )

    return TaxonomyPlausibility("fmcg_valido", True, None)
