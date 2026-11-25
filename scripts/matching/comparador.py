"""Comparador de tres estados (e/c/u), candado de palabras no explicadas y política v1."""

from __future__ import annotations

import re
from typing import Any

from scripts.matching import RulesBundle, load_rules
from scripts.matching.extractor import CompiledRules, extract_record_v1


def _levenshtein_le1(a: str, b: str) -> bool:
    """True si la distancia de edición entre a y b es <= 1."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(1 for x, y in zip(a, b) if x != y) <= 1
    if la > lb:
        a, b = b, a
        la, lb = lb, la
    # Insertar 1 char en a para obtener b
    i = j = diffs = 0
    while i < la and j < lb:
        if a[i] == b[j]:
            i += 1
            j += 1
        else:
            diffs += 1
            if diffs > 1:
                return False
            j += 1
    return True


def _token_matches_any(tok: str, other_tokens: set[str]) -> bool:
    if tok in other_tokens:
        return True
    for o in other_tokens:
        # Plurales / prefijo >= 4 letras (gato/gatos, esterilizado/esterilizados)
        if len(tok) >= 4 and len(o) >= 4:
            if tok.startswith(o) or o.startswith(tok):
                if abs(len(tok) - len(o)) <= 3:
                    return True
            if len(tok) >= 6 and len(o) >= 6 and _levenshtein_le1(tok, o):
                return True
    return False


def _brand_in_text(brand_key: str | None, brand_norm: str | None, other_name_norm: str) -> bool:
    if not other_name_norm:
        return False
    other_compact = other_name_norm.replace(" ", "")
    if brand_key and len(brand_key) >= 4 and brand_key in other_compact:
        return True
    if brand_norm:
        toks = [t for t in brand_norm.split() if len(t) >= 3]
        if toks and all(re.search(rf"\b{re.escape(t)}\b", other_name_norm) for t in toks):
            return True
    return False


def _envases_compatibles(ea: str, eb: str, compiled: CompiledRules) -> bool:
    if ea == eb:
        return True
    for pair in compiled.bundle.envases.get("compatibles", []):
        if len(pair) == 2 and {ea, eb} == {pair[0], pair[1]}:
            return True
    return False


def compare_extracted_v1(
    side_a: dict[str, Any],
    ext_a: dict[str, Any],
    side_b: dict[str, Any],
    ext_b: dict[str, Any],
    compiled: CompiledRules | None = None,
) -> dict[str, Any]:
    """Compara dos productos ya extraídos con v1 y devuelve todos los candados y la decisión."""
    if compiled is None:
        compiled = CompiledRules(load_rules())

    # 1. Código compartido (misma regla que v0 / § 7.3)
    gtin_a = side_a.get("gtin")
    gtin_b = side_b.get("gtin")
    ret_a = str(side_a.get("retailer") or "")
    ret_b = str(side_b.get("retailer") or "")
    int_a = bool(side_a.get("gtin_interno", False))
    int_b = bool(side_b.get("gtin_interno", False))

    comparte_codigo = (
        gtin_a is not None
        and gtin_b is not None
        and str(gtin_a) == str(gtin_b)
        and ret_a != ret_b
        and ((not int_a and not int_b) or (ret_a in ("metro", "wong") and ret_b in ("metro", "wong")))
    )
    codigos_distintos = (
        gtin_a is not None
        and gtin_b is not None
        and str(gtin_a) != str(gtin_b)
        and (not int_a and not int_b)
    )

    # 2. g_marca (con búsqueda cruzada en el nombre del otro producto y submarcas)
    ma, mb = ext_a["marca_norm"], ext_b["marca_norm"]
    mma, mmb = ext_a["marca_madre"], ext_b["marca_madre"]
    if ma is None or mb is None:
        # Si un lado no tiene marca, comprobar si la marca del otro aparece en su nombre
        if ma is not None and _brand_in_text(ma, ext_a["brand_norm"], ext_b["name_norm"]):
            g_marca = "e"
        elif mb is not None and _brand_in_text(mb, ext_b["brand_norm"], ext_a["name_norm"]):
            g_marca = "e"
        else:
            g_marca = "u"
    elif ma == mb or (mma and mmb and mma == mmb):
        g_marca = "e"
    elif _brand_in_text(ma, ext_a["brand_norm"], ext_b["name_norm"]) or _brand_in_text(
        mb, ext_b["brand_norm"], ext_a["name_norm"]
    ):
        g_marca = "e"
    else:
        g_marca = "c"

    # 3. g_combo y g_al_peso (vetos duros)
    ca, cb = bool(ext_a["combo"]), bool(ext_b["combo"])
    g_combo = "c" if ca != cb else ("e" if ca else "e")
    pa, pb = bool(ext_a["al_peso"]), bool(ext_b["al_peso"])
    g_al_peso = "c" if pa != pb else "e"

    # 4. g_contenido (sobre contenido_total en unidad base, tolerancia 1 %; ambiguo -> 'u')
    esta_c_a, esta_c_b = ext_a["contenido_estado"], ext_b["contenido_estado"]
    tot_a, tot_b = ext_a["contenido_total"], ext_b["contenido_total"]
    ub_a, ub_b = ext_a["contenido_unidad_base"], ext_b["contenido_unidad_base"]
    if esta_c_a != "ok" or esta_c_b != "ok" or tot_a is None or tot_b is None or ub_a is None or ub_b is None:
        g_contenido = "u"
    elif ub_a != ub_b:
        g_contenido = "c"
    else:
        tol = 0.01 * max(abs(float(tot_a)), abs(float(tot_b)), 1.0)
        g_contenido = "e" if abs(float(tot_a) - float(tot_b)) <= tol else "c"

    # 5. g_pack (unidades)
    ua, ub = ext_a["unidades"], ext_b["unidades"]
    if ext_a["unidades_estado"] != "ok" or ext_b["unidades_estado"] != "ok" or ua is None or ub is None:
        g_pack = "u"
    elif ua == ub:
        g_pack = "e"
    else:
        # Si ambos tienen el mismo contenido_total exacto y uno omitió decir el número interno de unidades
        # (ej. "Hamburguesa 600g X 4UDS" vs "Hamburguesa 600g"), solo marcar conflicto si ninguno es 1 o si difiere contenido_total.
        # Si g_contenido == 'c', claramente es conflicto de pack también.
        # Si contenido_total es igual y uno dice ua=1 y el otro ub>1 pero con contenido_es=='total', podría ser omisión de conteo -> 'u' (no falso conflicto en Z2, pero tampoco aprueba N2).
        if g_contenido == "e" and (
            (ua == 1 and ext_b.get("contenido_es") == "total")
            or (ub == 1 and ext_a.get("contenido_es") == "total")
        ):
            g_pack = "u"
        else:
            g_pack = "c"

    # 6. g_envase (clases finas con tabla de compatibilidad)
    eva, evb = ext_a["envase"], ext_b["envase"]
    if eva is None or evb is None:
        g_envase = "u"
    elif _envases_compatibles(eva, evb, compiled):
        g_envase = "e"
    else:
        g_envase = "c"

    # 7. g_residuo (palabras no explicadas / variantes en un solo lado)
    # Quitar también la marca del otro lado si apareció en el texto (ej. Tottus no escribe la marca, Wong sí)
    toks_a = set(ext_a["core_tokens"])
    toks_b = set(ext_b["core_tokens"])

    other_brand_a = set((ext_b["brand_norm"] or "").split()) | ({ext_b["marca_norm"]} if ext_b["marca_norm"] else set())
    other_brand_b = set((ext_a["brand_norm"] or "").split()) | ({ext_a["marca_norm"]} if ext_a["marca_norm"] else set())
    toks_a = {t for t in toks_a if t not in other_brand_a}
    toks_b = {t for t in toks_b if t not in other_brand_b}

    solo_a = sorted(t for t in toks_a if not _token_matches_any(t, toks_b))
    solo_b = sorted(t for t in toks_b if not _token_matches_any(t, toks_a))

    var_a = [t for t in solo_a if t in compiled.variantes_criticas]
    var_b = [t for t in solo_b if t in compiled.variantes_criticas]

    if not solo_a and not solo_b:
        g_residuo = "e"
        g_nucleo = "igual"
    elif (solo_a and solo_b) or var_a or var_b:
        # Conflicto si ambos lados tienen tokens residuales distintos o si un lado trae variante crítica ausente en el otro
        g_residuo = "c"
        g_nucleo = "difiere" if (solo_a and solo_b) else "subconjunto"
    else:
        # Solo un lado añade palabras no clasificadas como variante crítica -> desconocido ('u')
        g_residuo = "u"
        g_nucleo = "subconjunto"

    g_cabeza = "e" if (ext_a["head"] and ext_a["head"] == ext_b["head"]) else "c"

    # Similitud Jaccard sobre core_tokens
    union_n = len(toks_a | toks_b)
    jac = (len(toks_a & toks_b) / union_n) if union_n > 0 else 0.0

    # Blocking (idéntico al criterio B3 en productos propios)
    en_blocking = (
        not bool(side_a.get("mkt", False))
        and not bool(side_b.get("mkt", False))
        and ret_a != ret_b
        and (
            (g_marca == "e")
            or (len(toks_a & toks_b) >= 1 and g_contenido == "e")
            or (len(toks_a & toks_b) >= 2)
            or (len(toks_a) == 1 and toks_a == toks_b)
        )
    )

    out = {
        "comparte_codigo": comparte_codigo,
        "codigos_distintos": codigos_distintos,
        "g_marca": g_marca,
        "g_contenido": g_contenido,
        "g_pack": g_pack,
        "g_envase": g_envase,
        "g_combo": g_combo,
        "g_al_peso": g_al_peso,
        "g_residuo": g_residuo,
        "g_nucleo": g_nucleo,
        "g_cabeza": g_cabeza,
        "solo_a": solo_a,
        "solo_b": solo_b,
        "jac": jac,
        "en_blocking": en_blocking,
    }
    return out


def decide_v1(guards: dict[str, Any], tfidf: float = 0.0) -> str:
    """Política de decisión v1 (§ 7.4): 'N1', 'N2', 'veto', 'abstencion' o 'no_match'.

    Regla A3 inviolable: cualquier conflicto crítico ('c') impide aprobación automática.
    """
    cc = bool(guards.get("comparte_codigo", False))
    cd = bool(guards.get("codigos_distintos", False))
    hard_guards = (
        guards.get("g_marca"),
        guards.get("g_contenido"),
        guards.get("g_pack"),
        guards.get("g_envase"),
        guards.get("g_combo"),
        guards.get("g_al_peso"),
    )
    has_hard_conflict = "c" in hard_guards
    has_bilateral_residuo = bool(guards.get("solo_a")) and bool(guards.get("solo_b"))
    has_var_conflict = guards.get("g_residuo") == "c"

    if cc:
        # N1: mismo código sin conflicto crítico ni contradicción de variantes en el nombre
        if has_hard_conflict or has_bilateral_residuo or has_var_conflict:
            return "abstencion"
        return "N1"

    # Sin código común: un conflicto crítico siempre veta (regla A3)
    if has_hard_conflict:
        return "veto"

    # Códigos globales distintos nunca se aprueban solos (§ 7.4)
    if cd:
        return "abstencion" if (tfidf >= 0.5 or guards.get("jac", 0.0) >= 0.5) else "no_match"

    # N2: llave exacta — todos los atributos críticos conocidos e iguales, y CERO palabras sin explicar
    if (
        guards.get("g_marca") == "e"
        and guards.get("g_contenido") == "e"
        and guards.get("g_pack") == "e"
        and guards.get("g_envase") != "c"
        and guards.get("g_combo") != "c"
        and guards.get("g_al_peso") != "c"
        and guards.get("g_residuo") == "e"
    ):
        return "N2"

    # Sin conflictos duros: abstención si hay similitud media/alta; si no, no_match
    if tfidf >= 0.5 or guards.get("jac", 0.0) >= 0.5:
        return "abstencion"
    return "no_match"


def compare_pair_v1(
    side_a: dict[str, Any],
    side_b: dict[str, Any],
    compiled: CompiledRules | None = None,
    tfidf: float = 0.0,
) -> dict[str, Any]:
    if compiled is None:
        compiled = CompiledRules(load_rules())
    ea = extract_record_v1(side_a.get("raw_name"), side_a.get("brand"), side_a.get("measurement_unit"), compiled)
    eb = extract_record_v1(side_b.get("raw_name"), side_b.get("brand"), side_b.get("measurement_unit"), compiled)
    g = compare_extracted_v1(side_a, ea, side_b, eb, compiled)
    g["decision_v1"] = decide_v1(g, tfidf=tfidf)
    return g
