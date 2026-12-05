"""Extractor v1 de atributos críticos, estados (ok/desconocido/ambiguo) y cobertura léxica."""

from __future__ import annotations

import re
import unicodedata
from typing import Any

import polars as pl

from scripts.matching import RulesBundle, load_rules

_RE_DEC = re.compile(r"(\d)[.,](\d)")
_RE_NON_ALNUM_PLUS = re.compile(r"[^a-z0-9_+]+")
_RE_NON_ALNUM = re.compile(r"[^a-z0-9_]+")
_RE_SPACES = re.compile(r"\s+")
_RE_DIM_3D = re.compile(r"\b\d+(?:\.\d+)?\s*x\s*\d+(?:\.\d+)?(?:\s*x\s*\d+(?:\.\d+)?)?\s*(?:cm|mm|m|mts?|metros?)\b")
_RE_DIM_MM = re.compile(r"\b\d+(?:\.\d+)?\s*mm\b")
_RE_FPS_PLUS = re.compile(r"\b(?:fps|spf|nad|advance|b|vitamina|omega)\s*\d*\+", re.IGNORECASE)
_RE_PLUS_SEP = re.compile(r"(?:\s+\+\s+|\s+\+[a-z0-9])")
_RE_DOSAGE_CONTEXT = re.compile(
    r"\b(?:tabletas?|tabs?|capsulas?|caps|pastillas?|comprimidos?|vitaminas?|zinc|magnesio|omega\s*3?|nicotina|panadol|paracetamol|ibuprofeno|colageno|melatonina|biotina|calcio|hierro|probioticos?|suplementos?)\b"
)
_RE_EACH_UNIT_HINT = re.compile(r"\b(?:c\s*u|cada\s+uno|cada\s+una|por\s+sobre|por\s+bolsita|por\s+unidad)\b")
_RE_TYPO_ML_CONTEXT = re.compile(
    r"\b(?:pisco|ron|whisky|vino|vodka|tequila|gin|cerveza|espumante|champagne|licor|quitamanchas|detergente|suavizante|lejia|limpiador|lavavajillas|desinfectante|shampoo|acondicionador|jabon|agua|gaseosa|jugo|leche|aceite(?!\s+esencial))\b"
)
_RE_TYPO_G_GROCERY = re.compile(
    r"\b(?:harina|arroz|azucar|avena|fideo|tallarin|pasta|menestra|lenteja|frejol|quinua|sal|detergente|yogurt?|leche|queso|mantequilla)\b"
)
_RE_TYPO_G_PET_DRY = re.compile(
    r"\b(?:alimento\s+para\s+perros|alimento\s+para\s+gatos|comida\s+para\s+perros|dog\s+chow|cat\s+chow|ricocan|mimaskot|pedigree)\b"
)
_RE_PET_WET = re.compile(r"\b(?:humedo|pouch|sachet|sobre|lata|pate)\b")


def _is_dosage_mg(name_norm: str, u_raw: str, v_base: float, has_count_units: bool) -> bool:
    """Detecta dosis en mg de suplementos/fármacos para no tratarlas como peso neto."""
    if u_raw != "mg":
        return False
    if _RE_DOSAGE_CONTEXT.search(name_norm):
        return True
    return has_count_units and v_base <= 5.0


def _is_implausible_retailer_unit_typo(name_norm: str, u_base: str, v_base: float) -> bool:
    """Cuarentena typos obvios de unidad en el título del retailer (escala x1000)."""
    if u_base == "ml" and v_base < 10.0 and _RE_TYPO_ML_CONTEXT.search(name_norm):
        return True
    if u_base == "g" and v_base < 10.0 and _RE_TYPO_G_GROCERY.search(name_norm):
        return True
    if u_base == "g" and v_base < 20.0 and _RE_TYPO_G_PET_DRY.search(name_norm) and not _RE_PET_WET.search(name_norm):
        return True
    return False


def norm_text(text: str | None) -> str:
    """Normaliza a minúsculas sin tildes, preserva decimales y colapsa espacios."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", str(text).lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = _RE_DEC.sub(r"\1_\2", s)
    s = _RE_NON_ALNUM.sub(" ", s)
    s = s.replace("_", ".")
    return _RE_SPACES.sub(" ", s).strip()


def norm_text_with_plus(text: str | None) -> str:
    """Normaliza preservando el símbolo '+' para detectar combos."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", str(text).lower())
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = _RE_DEC.sub(r"\1_\2", s)
    s = _RE_NON_ALNUM_PLUS.sub(" ", s)
    s = s.replace("_", ".")
    return _RE_SPACES.sub(" ", s).strip()


def brand_key_norm(brand: str | None) -> str:
    return norm_text(brand).replace(" ", "")


class CompiledRules:
    """Regex y tablas precompiladas desde RulesBundle para extracción rápida."""

    def __init__(self, bundle: RulesBundle):
        self.bundle = bundle
        u = bundle.unidades
        e = bundle.envases
        m = bundle.marcas
        v = bundle.variantes

        self.contenido_map: dict[str, tuple[str, float]] = {
            k: (val[0], float(val[1])) for k, val in u["contenido"].items()
        }
        self.longitud_map: dict[str, tuple[str, float]] = {
            k: (val[0], float(val[1])) for k, val in u.get("longitud", {}).items()
        }
        self.contextos_longitud = tuple(u.get("contextos_longitud_valida", []))
        self.contextos_descartar_oz = tuple(u.get("contextos_descartar_oz", []))
        self.pack_palabras: dict[str, int] = {k: int(val) for k, val in u["pack_palabras"].items()}
        self.pack_palabras_re: list[tuple[re.Pattern[str], int, str]] = [
            (re.compile(rf"\b{re.escape(w)}\b"), n, w)
            for w, n in sorted(self.pack_palabras.items(), key=lambda kv: -len(kv[0]))
        ]

        # Unidades de peso/volumen y longitud
        cont_units = sorted(self.contenido_map.keys(), key=len, reverse=True)
        long_units = sorted(self.longitud_map.keys(), key=len, reverse=True)
        all_mv = "|".join(re.escape(x) for x in cont_units)
        all_lv = "|".join(re.escape(x) for x in long_units)
        cu_list = sorted(set(norm_text(x) for x in u["conteo_unidades"] if norm_text(x)), key=len, reverse=True)
        cu_pat = "|".join(re.escape(x) for x in cu_list)

        num = r"(\d+(?:\.\d+)?)"
        self.re_mult = re.compile(rf"\b(\d+)\s*x\s*{num}\s*({all_mv})\b")
        self.re_mult_rev = re.compile(rf"\b{num}\s*({all_mv})\s*x\s*(\d+)\s*(?:(?:{cu_pat})\b|\b)")
        self.re_x_glued_content = re.compile(rf"\bx(\d+(?:\.\d+)?)\s*({all_mv})\b")
        self.re_content = re.compile(rf"\b{num}\s*({all_mv})\b")
        self.re_longitud = re.compile(rf"\b{num}\s*({all_lv})\b") if long_units else None
        self.re_count = re.compile(rf"(?:\b|\bx\s*)(\d+)\s*({cu_pat})\b")
        self.re_packn = re.compile(
            r"\b(?:pack|paquete)\s*(?:x\s*|de\s+)?(\d+)\b|\b(\d+)\s*pack\b|\bx\s*(\d+)\b"
        )
        self.re_al_peso = [re.compile(p) for p in u.get("al_peso_patrones", [])]
        self.no_es_unidad = frozenset(norm_text(x) for x in u.get("no_es_unidad", []))
        self.combo_palabras = frozenset(norm_text(x) for x in u.get("combo_palabras", []))

        # Envases
        self.envase_patterns: list[tuple[str, re.Pattern[str], set[str]]] = []
        self.envase_tokens: set[str] = set()
        for cls_name, words in e["clases"].items():
            norm_words = [norm_text(w) for w in words if norm_text(w)]
            pat = re.compile(r"\b(?:" + "|".join(re.escape(w) for w in sorted(norm_words, key=len, reverse=True)) + r")\b")
            toks = {t for w in norm_words for t in w.split()}
            self.envase_patterns.append((cls_name, pat, toks))
            self.envase_tokens.update(toks)
        self.envase_genericos = frozenset(norm_text(w) for w in e.get("genericos", []))

        # Marcas
        self.marcas_genericas = frozenset(brand_key_norm(w) for w in m.get("genericas", []))
        self.marcas_alias: dict[str, str] = {brand_key_norm(k): brand_key_norm(v) for k, v in m.get("alias", {}).items()}
        self.marcas_submarcas: dict[str, str] = {brand_key_norm(k): brand_key_norm(v) for k, v in m.get("submarcas", {}).items()}
        self.madre_to_submarcas: dict[str, set[str]] = {}
        for sub_k, madre_v in self.marcas_submarcas.items():
            self.madre_to_submarcas.setdefault(madre_v, set()).add(sub_k)
        self.marcas_propias: frozenset[str] = frozenset(brand_key_norm(w) for w in m.get("marcas_propias", []))

        # Stopwords y variantes
        self.stopwords = frozenset(norm_text(w) for w in bundle.stopwords if norm_text(w))
        self.sinonimos_token: dict[str, str] = {
            norm_text(k): norm_text(val) for k, val in v.get("sinonimos_token", {}).items()
        }
        self.variantes_criticas = frozenset(norm_text(w) for w in v.get("variantes_criticas", []))

        # Palabras clave que indican peso total (bolsitas, cápsulas, galletas en pack)
        self.total_hint_tokens = frozenset({
            "te", "infusion", "infusiones", "manzanilla", "anis", "hierba",
            "filtrante", "filtrantes", "sobre", "sobres", "bolsita", "bolsitas",
            "tableta", "tabletas", "capsula", "capsulas", "gomita", "gomitas",
            "caramelo", "caramelos", "chupetin", "chupetines", "galleta", "galletas",
            "panal", "panales", "toallita", "toallitas", "sachet", "sachets",
        })
        self.each_hint_envases = frozenset({"botella", "lata", "frasco", "pote", "vaso", "barra", "tubo"})


def _detect_combo(raw_name: str, name_plus: str, name_norm: str, compiled: CompiledRules) -> bool:
    """Detecta si el nombre junta productos distintos (combo)."""
    if re.search(r"\bcombo\b", name_norm):
        return True
    # Quitar falsos positivos de '+' pegado (FPS50+, Advance+, NAD+, 50+)
    cleaned = _RE_FPS_PLUS.sub(" ", name_plus)
    # '+' como separador de artículos (espacio antes y después, o antes y palabra)
    if "+" in cleaned:
        # Verificar que hay contenido alfanumérico significativo a ambos lados del '+'
        parts = [p.strip() for p in cleaned.split("+") if p.strip()]
        if len(parts) >= 2:
            # Evitar falsos positivos de '+' pegado...
            # En entrenamiento RN371 "Bolsa 15Kg + 1.5Kg" FUE etiquetado combo=True, y "+ regalo", "+ esponja", "+ 1 repuesto" también.
            # Evitar solo si '+' era sufijo sin nada tras él (ya filtrado por len(parts)>=2)
            # Evitar "3+" o "50+" cuando el '+' estaba pegado a un dígito/letra y no precedido por espacio
            if re.search(r"\s\+\s|\s\+[a-z0-9]", cleaned):
                return True
    # "Pack Shampoo y Acondicionador" / "Kit ... Shampoo ... Acondicionador"
    if re.search(r"\b(?:pack|kit)\b", name_norm):
        if re.search(r"\bshampoo\b.*\bacondicionador\b|\bacondicionador\b.*\bshampoo\b", name_norm):
            return True
        if re.search(r"\b(?:regalo|gratis|shaker|pastillero|portabolsas)\b", name_norm):
            return True
    if re.search(r"\b(?:regalo|gratis)\b", name_norm) and re.search(r"\b(?:pastillero|shaker|esponja|vaso|copa|taza)\b", name_norm):
        return True
    # Dos productos con sus propias medidas unidos por " y " (ej. "CHANCA PIEDRA 500MG Y MACA NEGRA 500MG")
    if re.search(r"\d+\s*(?:mg|g|gr|kg|ml|l)\s+y\s+[a-z]+.*\d+\s*(?:mg|g|gr|kg|ml|l)", name_norm):
        return True
    return False


def _detect_al_peso(name_norm: str, measurement_unit: str | None, has_packaged_weight: bool, compiled: CompiledRules) -> bool:
    for pat in compiled.re_al_peso:
        if pat.search(name_norm):
            # Si trae además un peso empaquetado explícito en el nombre (ej. "Pavo xKg De 10Kg Hasta 11Kg"), no tratarlo como puro al_peso sin contenido
            if has_packaged_weight and re.search(r"\b(?:de|hasta)\s+\d+(?:\.\d+)?\s*(?:kg|g)\b", name_norm):
                return False
            return True
    # Solo usar measurement_unit == 'kg' si el nombre dice explicitamente venta por peso o es fruta/verdura/carne fresca sin marca/empaque
    # (RN067 "Queso Andino LA MATILDE" tenía measurement_unit='kg' en catálogo pero se etiquetó al_peso=False)
    if (measurement_unit or "").strip().lower() == "kg" and not has_packaged_weight:
        if re.search(r"\b(?:x\s*kg|kg|kilo|granel|peso)\b", name_norm):
            return True
    return False


def _dedupe_repeated_title(name_norm: str) -> str:
    """Algunos títulos de Plaza Vea repiten el texto dos veces seguidas; evita duplicar medidas."""
    toks = name_norm.split()
    n = len(toks)
    if n >= 6 and n % 2 == 0 and toks[: n // 2] == toks[n // 2 :]:
        return " ".join(toks[: n // 2])
    return name_norm


def extract_record_v1(
    raw_name: str | None,
    brand: str | None,
    measurement_unit: str | None = None,
    compiled: CompiledRules | None = None,
    orig_attrs: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Extrae atributos estructurados, estados y cobertura léxica de un producto."""
    if compiled is None:
        compiled = CompiledRules(load_rules())

    raw_s = raw_name or ""
    nn_raw = norm_text(raw_s)
    nn = _dedupe_repeated_title(nn_raw)
    n_plus = norm_text_with_plus(raw_s)
    bn = norm_text(brand)
    bk_raw = bn.replace(" ", "")

    # 1. Marca
    if not bk_raw or bk_raw in compiled.marcas_genericas:
        # Intento conservador de rescate de marca cuando el catálogo dice "GENÉRICO" y el nombre trae " - MARCA" al final
        rescued = None
        m_suffix = re.search(r"\s[-–—]\s([A-Za-zÁÉÍÓÚÑáéíóúñ0-9& ]{2,25})\s*$", raw_s.strip())
        if m_suffix:
            cand = norm_text(m_suffix.group(1))
            cand_k = cand.replace(" ", "")
            if cand_k and cand_k not in compiled.marcas_genericas and not cand_k.isdigit() and len(cand.split()) <= 2:
                # evitar colores/tallas sueltos como "MORADO" o "NEGRO"
                if cand not in compiled.variantes_criticas:
                    rescued = cand_k
        if rescued:
            marca_norm = compiled.marcas_alias.get(rescued, rescued)
            marca_estado = "ok"
        else:
            marca_norm = None
            marca_estado = "desconocido"
    else:
        marca_norm = compiled.marcas_alias.get(bk_raw, bk_raw)
        marca_estado = "ok"

    marca_madre = compiled.marcas_submarcas.get(marca_norm, marca_norm) if marca_norm else None

    # 2. Combo
    is_combo = _detect_combo(raw_s, n_plus, nn, compiled)

    # 3. Limpiar dimensiones físicas (30x45cm, 99x99x99mm) antes de extraer contenido y pack
    nn_nodim = _RE_DIM_3D.sub(" ", nn)
    nn_nodim = _RE_DIM_MM.sub(" ", nn_nodim)
    # También ignorar "18 cm" o longitudes sueltas salvo en contextos de longitud válida (hilo dental, papel aluminio, etc.)
    allow_longitud = any(ctx in nn for ctx in compiled.contextos_longitud)
    if not allow_longitud and compiled.re_longitud is not None:
        nn_nodim = compiled.re_longitud.sub(" ", nn_nodim)
    nn_nodim = compiled.re_x_glued_content.sub(r"x \1 \2", nn_nodim)

    # Descartar "7 oz" cuando el producto es un vaso/taza/termo (capacidad del recipiente, no contenido neto)
    descartar_oz = any(re.search(rf"\b{re.escape(w)}\b", nn) for w in compiled.contextos_descartar_oz)

    # 4. Envase (clases finas)
    envase: str | None = None
    for cls_name, pat, _ in compiled.envase_patterns:
        if pat.search(nn):
            envase = cls_name
            break
    envase_estado = "ok" if envase is not None else "desconocido"

    # 5. Contenido (peso/volumen o longitud válida)
    explained_spans: list[str] = []
    mult_matches = list(compiled.re_mult.finditer(nn_nodim))
    # Filtrar oz si es menaje/vasos
    if descartar_oz:
        mult_matches = [m for m in mult_matches if compiled.contenido_map[m.group(3)][0] != "oz"]

    nn_after_mult = nn_nodim
    for m in mult_matches:
        explained_spans.append(m.group(0))
    if mult_matches:
        nn_after_mult = compiled.re_mult.sub(" ", nn_nodim)

    cont_matches = list(compiled.re_content.finditer(nn_after_mult))
    if descartar_oz:
        cont_matches = [m for m in cont_matches if compiled.contenido_map[m.group(2)][0] != "oz"]

    long_matches = []
    if allow_longitud and not mult_matches and not cont_matches and compiled.re_longitud is not None:
        long_matches = list(compiled.re_longitud.finditer(nn_after_mult))

    # Evaluar si hay peso envasado para detectar al_peso
    has_packaged_weight = bool(mult_matches or cont_matches)
    is_al_peso = (not is_combo) and _detect_al_peso(nn, measurement_unit, has_packaged_weight, compiled)

    # 6. Unidades y contenido estructurado
    contenido_valor: float | None = None
    contenido_unidad: str | None = None
    contenido_unidad_base: str | None = None
    contenido_es: str | None = None
    contenido_total: float | None = None
    contenido_estado = "desconocido"

    unidades: int | None = None
    unidades_estado = "desconocido"

    if not is_combo and not is_al_peso:
        # 6a. Conteo explícito (ej. "12un", "100 und", "4 uds")
        cnt_matches = list(compiled.re_count.finditer(nn_after_mult))
        cnt_val: int | None = None
        for cm in cnt_matches:
            # evitar falsos positivos si la palabra de unidad fue "u" pegada a un código/EAN o si es 0
            v_int = int(cm.group(1))
            if 1 <= v_int <= 5000:
                cnt_val = v_int
                explained_spans.append(cm.group(0))
                break

        # 6b. Palabras de pack ("twopack", "sixpack", "twelvepack", "docena")
        pack_word_val: int | None = None
        for pat, pval, wtxt in compiled.pack_palabras_re:
            if pat.search(nn_nodim):
                pack_word_val = pval
                explained_spans.append(wtxt)
                break

        # 6c. "pack x2", "paquete de 6", "x 4"
        nn_rest_for_pack = compiled.re_count.sub(" ", compiled.re_content.sub(" ", nn_after_mult))
        # Remover patrones tipo "3x poder" o "2x1" que no son pack de unidades
        nn_rest_for_pack = re.sub(r"\b\d+\s*x\s*poder\b", " ", nn_rest_for_pack)
        packn_val: int | None = None
        m_pn = compiled.re_packn.search(nn_rest_for_pack)
        if m_pn:
            for gi in (1, 2, 3):
                if m_pn.group(gi):
                    cand_p = int(m_pn.group(gi))
                    if 1 <= cand_p <= 500:
                        packn_val = cand_p
                        explained_spans.append(m_pn.group(0))
                        break

        # Resolver prioridad de unidades:
        valid_mults = []
        pet_promo_kg: tuple[int, str] | None = None
        is_pet_context = bool(
            _RE_TYPO_G_PET_DRY.search(nn)
            or re.search(r"\b(?:alimento|comida|perros?|gatos?|mascotas?)\b", nn)
        )
        for m_cand in mult_matches:
            u_c = int(m_cand.group(1))
            v_c = float(m_cand.group(2))
            u_raw_c = m_cand.group(3)
            _, u_fac_c = compiled.contenido_map[u_raw_c]
            if (
                is_pet_context
                and u_raw_c in ("kg", "k", "kilo", "kilos")
                and v_c == int(v_c)
                and 1 <= v_c <= 20
                and u_c > v_c
                and u_c <= v_c + 5
            ):
                pet_promo_kg = (u_c, u_raw_c)
                continue
            if 1 <= u_c <= 5000 and 0 < v_c < 1_000_000 and (v_c * u_fac_c * u_c) < 10_000_000:
                valid_mults.append(m_cand)

        rev_matches = []
        if not valid_mults and pet_promo_kg is None:
            for mr in compiled.re_mult_rev.finditer(nn_nodim):
                v_r = float(mr.group(1))
                u_raw_r = mr.group(2)
                u_r = int(mr.group(3))
                u_base_r, u_fac_r = compiled.contenido_map[u_raw_r]
                if descartar_oz and u_base_r == "oz":
                    continue
                if 2 <= u_r <= 5000 and 0 < v_r < 1_000_000 and (v_r * u_fac_r * u_r) < 10_000_000:
                    rev_matches.append(mr)

        if pet_promo_kg is not None:
            kg_val, kg_raw = pet_promo_kg
            unidades = 1
            unidades_estado = "ok"
            contenido_valor = float(kg_val)
            contenido_unidad = kg_raw
            contenido_unidad_base = "g"
            contenido_es = "unidad"
            contenido_total = round(float(kg_val) * 1000.0, 3)
            contenido_estado = "ok"
        elif valid_mults:
            m0 = valid_mults[0]
            unidades = int(m0.group(1))
            unidades_estado = "ok"
            val_num = float(m0.group(2))
            u_raw = m0.group(3)
            u_base, u_fac = compiled.contenido_map[u_raw]
            contenido_valor = val_num
            contenido_unidad = u_raw
            contenido_unidad_base = u_base
            contenido_es = "unidad"
            contenido_total = round(val_num * u_fac * unidades, 3)
            contenido_estado = "ok"
        elif rev_matches:
            mr0 = rev_matches[0]
            val_num = float(mr0.group(1))
            u_raw = mr0.group(2)
            unidades = int(mr0.group(3))
            unidades_estado = "ok"
            u_base, u_fac = compiled.contenido_map[u_raw]
            contenido_valor = val_num
            contenido_unidad = u_raw
            contenido_unidad_base = u_base
            contenido_es = "unidad"
            contenido_total = round(val_num * u_fac * unidades, 3)
            contenido_estado = "ok"
        else:
            if (
                packn_val is not None
                and pack_word_val is not None
                and packn_val >= 2
                and pack_word_val >= 2
                and packn_val != pack_word_val
                and (packn_val * pack_word_val) <= 144
            ):
                unidades = packn_val * pack_word_val
                unidades_estado = "ok"
            elif packn_val is not None:
                unidades = packn_val
                unidades_estado = "ok"
            elif pack_word_val is not None:
                unidades = pack_word_val
                unidades_estado = "ok"
            elif cnt_val is not None:
                unidades = cnt_val
                unidades_estado = "ok"
            else:
                # Producto regular sin conteo explícito ni pack -> 1 unidad
                unidades = 1
                unidades_estado = "ok"

            # Resolver contenido desde cont_matches o long_matches
            if cont_matches:
                # Convertir todos los matches válidos a unidad base (descartando códigos/fechas pegados a talla L/G y dosis mg)
                has_count_units = unidades is not None and unidades > 1
                parsed_conts: list[tuple[float, str, str, float]] = []
                valid_cont_matches = []
                for cm in cont_matches:
                    v_num = float(cm.group(1))
                    u_raw = cm.group(2)
                    u_base, u_fac = compiled.contenido_map[u_raw]
                    v_base = round(v_num * u_fac, 3)
                    if v_num <= 0 or v_num >= 1_000_000 or v_base >= 10_000_000:
                        continue
                    explained_spans.append(cm.group(0))
                    if _is_dosage_mg(nn, u_raw, v_base, has_count_units):
                        continue
                    parsed_conts.append((v_num, u_raw, u_base, v_base))
                    valid_cont_matches.append(cm)

                if parsed_conts:
                    cont_matches = valid_cont_matches
                    unique_base = {(ub, vb) for _, _, ub, vb in parsed_conts}
                    if len(unique_base) > 1:
                        # Hay dos medidas distintas en el nombre (ej. título concatenado "400g ... 900g")
                        # Tomamos el último solo como referencia informativa pero marcamos estado "ambiguo"
                        v_num, u_raw, u_base, v_base = parsed_conts[-1]
                        contenido_valor = v_num
                        contenido_unidad = u_raw
                        contenido_unidad_base = u_base
                        contenido_estado = "ambiguo"
                        contenido_total = None
                        contenido_es = None
                    else:
                        v_num, u_raw, u_base, v_base = parsed_conts[0]
                        contenido_valor = v_num
                        contenido_unidad = u_raw
                        contenido_unidad_base = u_base
                        contenido_estado = "ok"
                        if unidades is not None and unidades > 1:
                            # Decidir si v_base es por unidad ("unidad") o del total ("total")
                            toks_set = set(nn.split())
                            has_total_hint = bool(toks_set & compiled.total_hint_tokens)
                            per_unit_if_total = v_base / float(unidades)
                            is_each_envase = envase in compiled.each_hint_envases
                            pos_cont = cont_matches[0].start()
                            pos_pack = None
                            if pack_word_val is not None:
                                for pat, _pval, _ in compiled.pack_palabras_re:
                                    mp = pat.search(nn_nodim)
                                    if mp:
                                        pos_pack = mp.start()
                                        break
                            elif cnt_matches:
                                pos_pack = cnt_matches[0].start()

                            if (
                                _RE_EACH_UNIT_HINT.search(nn)
                                or re.search(rf"\bsobre\s+(?:de\s+)?{re.escape(cont_matches[0].group(0))}\b", nn)
                                or ("paquete" in nn and "display" in nn)
                                or (packn_val is not None and per_unit_if_total < 5.0)
                            ):
                                contenido_es = "unidad"
                                contenido_total = round(v_base * float(unidades), 3)
                            elif has_total_hint and (pos_pack is not None and pos_pack < pos_cont):
                                if u_base == "g" and ("galleta" in nn or "display" in nn) and per_unit_if_total < 20.0:
                                    contenido_es = "unidad"
                                    contenido_total = round(v_base * float(unidades), 3)
                                else:
                                    contenido_es = "total"
                                    contenido_total = v_base
                            elif has_total_hint and unidades >= 10 and per_unit_if_total <= 25.0:
                                if pos_pack is not None and pos_cont < pos_pack and "galleta" in nn and v_base <= 120.0:
                                    contenido_es = "unidad"
                                    contenido_total = round(v_base * float(unidades), 3)
                                else:
                                    contenido_es = "total"
                                    contenido_total = v_base
                            elif not is_each_envase and pos_pack is not None and pos_pack < pos_cont and (
                                (u_base == "g" and 20.0 <= per_unit_if_total <= 120.0 and unidades in (2, 3, 4, 6, 8, 12) and "galleta" in nn)
                                or (u_base == "ml" and per_unit_if_total <= 75.0 and "crema dental" in nn)
                                or (pack_word_val == 12 and u_base == "g" and v_base >= 400.0 and "galleta" in nn)
                            ):
                                contenido_es = "total"
                                contenido_total = v_base
                            elif pack_word_val is not None and not is_each_envase and (
                                u_base == "g" and per_unit_if_total >= 30.0 and "galleta" in nn and v_base >= 180.0
                            ):
                                contenido_es = "total"
                                contenido_total = v_base
                            else:
                                contenido_es = "unidad"
                                contenido_total = round(v_base * float(unidades), 3)
                        else:
                            contenido_es = "unidad"
                            contenido_total = v_base
                        if (
                            contenido_estado == "ok"
                            and contenido_total is not None
                            and _is_implausible_retailer_unit_typo(nn, u_base, contenido_total)
                        ):
                            contenido_estado = "ambiguo"
                            contenido_total = None
                            contenido_es = None
            elif long_matches:
                lm = long_matches[0]
                v_num = float(lm.group(1))
                u_raw = lm.group(2)
                u_base, u_fac = compiled.longitud_map[u_raw]
                v_base = round(v_num * u_fac, 3)
                explained_spans.append(lm.group(0))
                contenido_valor = v_num
                contenido_unidad = u_raw
                contenido_unidad_base = u_base
                contenido_es = "unidad"
                contenido_total = round(v_base * float(unidades or 1), 3)
                contenido_estado = "ok"

    # 6.5 Respaldo conservador con atributos estructurados de Bronze (solo si el título los omitió)
    if orig_attrs and not is_combo and not is_al_peso:
        if envase is None and orig_attrs.get("orig_presentacion"):
            pres_norm = norm_text(orig_attrs.get("orig_presentacion"))
            for cls_name, pat, _ in compiled.envase_patterns:
                if pat.search(pres_norm):
                    envase = cls_name
                    envase_estado = "ok"
                    break

        if (
            unidades == 1
            and unidades_estado == "ok"
            and orig_attrs.get("orig_unidades_pack") is not None
            and packn_val is None
            and pack_word_val is None
            and cnt_val is None
            and not valid_mults
            and not rev_matches
        ):
            m_up = re.search(r"\b(\d+)\b", str(orig_attrs.get("orig_unidades_pack")))
            if m_up:
                up_val = int(m_up.group(1))
                if 2 <= up_val <= 500:
                    unidades = up_val
                    if (
                        contenido_estado == "ok"
                        and contenido_es == "unidad"
                        and contenido_valor is not None
                        and contenido_unidad in compiled.contenido_map
                    ):
                        _, u_fac_fb = compiled.contenido_map[contenido_unidad]
                        contenido_total = round(float(contenido_valor) * u_fac_fb * unidades, 3)

        if contenido_estado == "desconocido" and orig_attrs.get("orig_contenido_neto"):
            cn_norm = norm_text(orig_attrs.get("orig_contenido_neto"))
            m_cn = compiled.re_content.search(cn_norm)
            if m_cn:
                v_cn = float(m_cn.group(1))
                u_cn = m_cn.group(2)
                u_base_cn, u_fac_cn = compiled.contenido_map[u_cn]
                v_base_cn = round(v_cn * u_fac_cn, 3)
                has_cu = unidades is not None and unidades > 1
                if (
                    0 < v_cn < 1_000_000
                    and v_base_cn < 10_000_000
                    and not _is_dosage_mg(nn, u_cn, v_base_cn, has_cu)
                    and not _is_implausible_retailer_unit_typo(nn, u_base_cn, v_base_cn)
                ):
                    contenido_valor = v_cn
                    contenido_unidad = u_cn
                    contenido_unidad_base = u_base_cn
                    contenido_es = "unidad"
                    contenido_total = round(v_base_cn * float(unidades or 1), 3)
                    contenido_estado = "ok"

    # 7. Medida base y factor para precio unitario (kg, L o u)
    medida_base: str | None = None
    factor_base: float | None = None
    if is_al_peso:
        medida_base = "kg"
        factor_base = 1.0
    elif not is_combo:
        if contenido_estado == "ok" and contenido_total is not None and contenido_total > 0:
            if contenido_unidad_base == "g":
                medida_base = "kg"
                factor_base = round(contenido_total / 1000.0, 6)
            elif contenido_unidad_base == "ml":
                medida_base = "L"
                factor_base = round(contenido_total / 1000.0, 6)
        if medida_base is None and contenido_estado != "ambiguo" and unidades_estado == "ok" and unidades is not None and unidades > 0:
            medida_base = "u"
            factor_base = float(unidades)

    # 8. Cobertura léxica: clasificar cada token del nombre
    # Quitar los spans explicados de cantidad/pack/longitud/dimensión
    nn_for_tokens = _RE_DIM_3D.sub(" ", nn)
    nn_for_tokens = _RE_DIM_MM.sub(" ", nn_for_tokens)
    nn_for_tokens = compiled.re_x_glued_content.sub(r"x \1 \2", nn_for_tokens)
    nn_for_tokens = compiled.re_mult.sub(" ", nn_for_tokens)
    nn_for_tokens = compiled.re_mult_rev.sub(" ", nn_for_tokens)
    nn_for_tokens = compiled.re_content.sub(" ", nn_for_tokens)
    nn_for_tokens = compiled.re_count.sub(" ", nn_for_tokens)
    if compiled.re_longitud is not None:
        nn_for_tokens = compiled.re_longitud.sub(" ", nn_for_tokens)

    brand_toks = set(bn.split()) if bn else set()
    if marca_norm:
        brand_toks.add(marca_norm)
    if marca_madre:
        brand_toks.add(marca_madre)
        brand_toks.update(compiled.madre_to_submarcas.get(marca_madre, ()))

    pack_word_toks = {t for w in compiled.pack_palabras for t in w.split()}

    tokens_variante: set[str] = set()
    tokens_sin_explicar: set[str] = set()
    tokens_contenido: set[str] = set()
    for raw_tok in nn_for_tokens.split():
        tok = compiled.sinonimos_token.get(raw_tok, raw_tok)
        if not tok or tok in compiled.stopwords:
            continue
        if tok == "con":
            continue
        if tok in brand_toks or tok.replace(" ", "") in brand_toks:
            continue
        if tok in compiled.envase_tokens or tok in compiled.envase_genericos:
            continue
        if tok in pack_word_toks:
            continue
        if tok in compiled.no_es_unidad:
            continue
        if tok in compiled.variantes_criticas:
            tokens_variante.add(tok)
            tokens_contenido.add(tok)
        else:
            # Número suelto restante o palabra desconocida
            tokens_sin_explicar.add(tok)
            tokens_contenido.add(tok)

    core_tokens = sorted(tokens_contenido)
    core_key = " ".join(core_tokens)
    canon = f"{marca_norm or ''} {core_key}".strip()
    m_head = re.match(r"^([a-z]+)", nn)
    head = compiled.sinonimos_token.get(m_head.group(1), m_head.group(1)) if m_head else None

    return {
        "name_norm": nn,
        "brand_norm": bn,
        "marca_norm": marca_norm,
        "marca_madre": marca_madre,
        "marca_estado": marca_estado,
        "es_marca_propia": bool(marca_madre and marca_madre in compiled.marcas_propias),
        "combo": is_combo,
        "al_peso": is_al_peso,
        "unidades": unidades,
        "unidades_estado": unidades_estado,
        "contenido_valor": contenido_valor,
        "contenido_unidad": contenido_unidad,
        "contenido_unidad_base": contenido_unidad_base,
        "contenido_es": contenido_es,
        "contenido_total": contenido_total,
        "contenido_estado": contenido_estado,
        "medida_base": medida_base,
        "factor_base": factor_base,
        "envase": envase,
        "envase_estado": envase_estado,
        "tokens_variante": sorted(tokens_variante),
        "tokens_sin_explicar": sorted(tokens_sin_explicar),
        "core_tokens": core_tokens,
        "core_key": core_key,
        "canon": canon,
        "head": head,
        "version_reglas": compiled.bundle.version,
    }


def extract_v1(df: pl.DataFrame, rules: RulesBundle | None = None) -> pl.DataFrame:
    """Aplica extract_record_v1 sobre un DataFrame de productos y añade las columnas de ficha."""
    bundle = rules if rules is not None else load_rules()
    compiled = CompiledRules(bundle)

    raw_names = df["raw_name"].to_list() if "raw_name" in df.columns else [""] * df.height
    brands = df["brand"].to_list() if "brand" in df.columns else [None] * df.height
    mus = df["measurement_unit"].to_list() if "measurement_unit" in df.columns else [None] * df.height

    records = [
        extract_record_v1(rn, br, mu, compiled)
        for rn, br, mu in zip(raw_names, brands, mus, strict=True)
    ]

    schema: dict[str, Any] = {
        "name_norm": pl.String,
        "brand_norm": pl.String,
        "marca_norm": pl.String,
        "marca_madre": pl.String,
        "marca_estado": pl.String,
        "es_marca_propia": pl.Boolean,
        "combo": pl.Boolean,
        "al_peso": pl.Boolean,
        "unidades": pl.Int64,
        "unidades_estado": pl.String,
        "contenido_valor": pl.Float64,
        "contenido_unidad": pl.String,
        "contenido_unidad_base": pl.String,
        "contenido_es": pl.String,
        "contenido_total": pl.Float64,
        "contenido_estado": pl.String,
        "medida_base": pl.String,
        "factor_base": pl.Float64,
        "envase": pl.String,
        "envase_estado": pl.String,
        "tokens_variante": pl.List(pl.String),
        "tokens_sin_explicar": pl.List(pl.String),
        "core_tokens": pl.List(pl.String),
        "core_key": pl.String,
        "canon": pl.String,
        "head": pl.String,
        "version_reglas": pl.String,
    }
    ext_df = pl.DataFrame(records, schema=schema)
    return pl.concat([df, ext_df], how="horizontal")
