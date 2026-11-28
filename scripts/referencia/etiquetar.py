"""Herramienta interactiva de etiquetado a ciegas."""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
import re
import sys
import textwrap
import time
import unicodedata
from typing import Any
from collections.abc import Callable

from scripts.referencia.muestreo import stable_key

GUIA_VERSION = "6"
LIMITE_BLOQUE = 50
PAUSA_MINUTOS = 30
LIMA_TZ = timezone(timedelta(hours=-5))


def ahora() -> datetime:
    """Devuelve la fecha/hora actual en hora de Lima."""
    return datetime.now(LIMA_TZ)

STOP_WORDS = {"de", "del", "la", "las", "el", "los", "con", "para", "en", "y", "a"}

RAZONES_PARES = {
    "1": "tipo",
    "2": "variante",
    "3": "contenido",
    "4": "pack",
    "5": "presentacion",
    "6": "marca",
    "7": "otro",
}

DESC_ATRIBUTO = {
    "tipo": "el tipo de producto",
    "variante": "la variante",
    "contenido": "el peso o volumen",
    "pack": "las unidades del paquete",
    "presentacion": "el envase",
    "marca": "la marca",
    "otro": "otra cosa",
}

NEUTRAS = frozenset("""
lata latas caja cajas tetrapak tetra pak bolsa bolsas bolsita bolsitas sobre sobres doypack sachet sachets pouch
botella botellas frasco frascos pote potes tarro tarros galonera galoneras vaso vasos balde baldes bidon bidones pet
bandeja bandejas tubo tubos blister blisters malla mallas envase empaque paquete sabor
un und unid unids unidad unidades x
g gr grs gramo gramos kg kilo kilos mg ml cc l lt lts litro litros oz onza onzas lb lbs libra libras
""".split())

ATRIBUTOS = {
    "t": "tipo",
    "v": "variante",
    "c": "contenido",
    "p": "pack",
    "e": "presentacion",
    "k": "marca",
    "o": "otro",
}

UNIDAD_ALIAS = {
    "g": "g", "gr": "g", "grs": "g", "gramos": "g", "gramo": "g",
    "kg": "kg", "kilo": "kg", "kilos": "kg", "kilogramos": "kg", "kilogramo": "kg",
    "mg": "mg",
    "ml": "ml", "cc": "cc",
    "l": "l", "lt": "l", "lts": "l", "litro": "l", "litros": "l",
    "oz": "oz", "onza": "oz", "onzas": "oz",
    "lb": "lb", "lbs": "lb", "libra": "lb", "libras": "lb",
    "m": "m", "cm": "cm",
}

PRESENTACIONES_V2 = {
    "1": "lata",
    "2": "caja",
    "3": "flexible",
    "4": "rigido",
    "5": "otro",
    "-": None,
}

PALABRAS_ENVASE = {
    "lata": {"lata", "latas"},
    "caja": {"caja", "cajas", "tetrapak", "tetra"},
    "flexible": {"bolsa", "bolsas", "bolsita", "bolsitas", "sobre", "sobres", "doypack", "sachet", "sachets", "pouch"},
    "rigido": {
        "botella", "botellas", "frasco", "frascos", "pote", "potes", "tarro", "tarros", "galonera", "galoneras",
        "vaso", "vasos", "balde", "baldes", "bidon", "bidones", "pet",
    },
    "otro": {"bandeja", "bandejas", "tubo", "tubos", "blister", "blisters", "malla", "mallas"},
}


def parse_contenido(texto: str) -> tuple[float, str] | None:
    """Acepta número más unidad (con . o ,), con o sin espacio.

    Las unidades se normalizan a {g, kg, mg, ml, l, cc, oz, lb, m, cm}.
    '-' -> None. Lanza ValueError si es inválido.
    """
    texto = texto.strip()
    if texto == "-":
        return None

    # Normalizar coma a punto
    texto = texto.replace(",", ".")
    m = re.match(r"^(\d+(?:\.\d+)?)\s*([a-zA-Z]+)$", texto)
    if not m:
        raise ValueError(f"Formato de contenido inválido: '{texto}'")

    val = float(m.group(1))
    raw_unit = m.group(2).lower()
    if raw_unit not in UNIDAD_ALIAS:
        raise ValueError(f"Unidad de contenido no reconocida: '{raw_unit}'")

    return val, UNIDAD_ALIAS[raw_unit]


def labels_path(fixtures: Path, kind: str, piloto: bool, ronda: int = 3) -> Path:
    if piloto:
        prefix = f"etiquetas_piloto{ronda}_"
    else:
        prefix = "etiquetas_"
    p = fixtures / f"{prefix}{kind}.jsonl"
    if not p.exists():
        p.touch()
    return p


def load_queue(fixtures: Path, kind: str, piloto: bool = False, ronda: int = 3) -> list[dict[str, Any]]:
    """Carga la cola de ítems a etiquetar."""
    items = []
    if piloto:
        p = fixtures / f"{kind}_piloto.jsonl"
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        items.append(json.loads(line))
        items.sort(key=lambda x: stable_key(f"ronda{ronda}|{x['item_id']}"))
    else:
        for div in ("entrenamiento", "calibracion", "test"):
            p = fixtures / f"{kind}_{div}.jsonl"
            if p.exists():
                with p.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            items.append(json.loads(line))
        items.sort(key=lambda x: x.get("orden", 0))

    return items


def load_labels(path: Path) -> dict[str, dict[str, Any]]:
    """Carga las etiquetas del archivo. La última línea gana. Anulada borra."""
    labels: dict[str, dict[str, Any]] = {}
    if not path.exists():
        return labels

    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            item_id = rec.get("item_id")
            if not item_id:
                continue
            if rec.get("anulada"):
                labels.pop(item_id, None)
            else:
                labels[item_id] = rec
    return labels


def respuestas_seguidas(fixtures: Path, momento: datetime) -> tuple[int, datetime | None]:
    """Calcula cuántas respuestas seguidas (sin pausa >= 30 min) se han guardado."""
    archivos = (
        "etiquetas_pares.jsonl",
        "etiquetas_pares_revision.jsonl",
        "etiquetas_pares_tercera.jsonl",
        "etiquetas_pares_adjudicacion.jsonl",
        "etiquetas_nombres.jsonl",
    )
    timestamps: set[datetime] = set()
    for nom in archivos:
        p = fixtures / nom
        if not p.exists():
            continue
        with p.open("r", encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                if rec.get("anulada"):
                    continue
                ts_str = rec.get("ts")
                if ts_str:
                    try:
                        ts_dt = datetime.fromisoformat(ts_str)
                        if ts_dt.tzinfo is None:
                            ts_dt = ts_dt.replace(tzinfo=LIMA_TZ)
                        else:
                            ts_dt = ts_dt.astimezone(LIMA_TZ)
                        timestamps.add(ts_dt)
                    except Exception:
                        pass

    if not timestamps:
        return 0, None

    sorted_ts = sorted(timestamps)
    ultimo = sorted_ts[-1]

    # Si momento está a 30 min o más del último, devuelve (0, último)
    if (momento - ultimo) >= timedelta(minutes=PAUSA_MINUTOS):
        return 0, ultimo

    # Cuenta hacia atrás desde el último mientras la distancia entre dos consecutivos sea menor de 30 min
    cuenta = 1
    for i in range(len(sorted_ts) - 1, 0, -1):
        if (sorted_ts[i] - sorted_ts[i - 1]) < timedelta(minutes=PAUSA_MINUTOS):
            cuenta += 1
        else:
            break

    return cuenta, ultimo


def append_label(path: Path, record: dict[str, Any]) -> None:
    """Agrega una línea JSON y hace flush + os.fsync."""
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8") as f:
        f.write(line)
        f.flush()
        os.fsync(f.fileno())


def strip_accents(text: str) -> str:
    """Elimina tildes y diacríticos."""
    return "".join(
        c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn"
    )


def tokenize_side(text: str) -> list[str]:
    """Tokeniza el nombre para resaltar diferencias."""
    t = strip_accents(text.lower())
    t = re.sub(r"(\d+),(\d+)", r"\1.\2", t)
    t = re.sub(r"(\d+(?:\.\d+)?)([a-z]+)", r"\1 \2", t)
    t = re.sub(r"([a-z]+)(\d+)", r"\1 \2", t)
    tokens = re.findall(r"[a-z0-9]+(?:\.[a-z0-9]+)*", t)
    res = []
    seen = set()
    for tok in tokens:
        if tok not in STOP_WORDS and tok not in seen:
            res.append(tok)
            seen.add(tok)
    return res


def only_in_each_side(left: str, right: str) -> tuple[list[str], list[str]]:
    """Calcula palabras que aparecen solo en un lado."""
    l_tokens = tokenize_side(left)
    r_tokens = tokenize_side(right)
    l_set = set(r_tokens)
    r_set = set(l_tokens)
    izq = [tok for tok in l_tokens if tok not in l_set]
    der = [tok for tok in r_tokens if tok not in r_set]
    return izq, der


def _format_motivos_list(descs: list[str]) -> str:
    if not descs:
        return ""
    if len(descs) == 1:
        return descs[0]
    return f"{', '.join(descs[:-1])} y {descs[-1]}"


def describe_pair_label(rec: dict[str, Any]) -> str:
    """Genera la confirmación tras guardar un par."""
    etq = rec.get("etiqueta")
    if etq == "MATCH":
        return "✔ Guardado: SÍ es el mismo artículo."
    attrs = rec.get("atributos") or ([rec["atributo"]] if rec.get("atributo") else [])
    descs = [DESC_ATRIBUTO.get(a, a) for a in attrs]
    joined = _format_motivos_list(descs)
    if etq == "NON_MATCH":
        return f"✔ Guardado: NO es el mismo artículo — cambia {joined}."
    return f"✔ Guardado: NO DECIDIDO — falta confirmar {joined}."


def resumen_respuesta(rec: dict[str, Any]) -> str:
    """Devuelve un resumen legible en español de una respuesta."""
    etq = rec.get("etiqueta")
    if etq == "MATCH":
        return "es el mismo artículo"
    attrs = rec.get("atributos") or ([rec["atributo"]] if rec.get("atributo") else [])
    descs = [DESC_ATRIBUTO.get(a, a) for a in attrs]
    joined = _format_motivos_list(descs)
    if etq == "NON_MATCH":
        return f"no es el mismo artículo (cambia {joined})"
    if etq == "UNCERTAIN":
        return f"no lo pudiste decidir (falta confirmar {joined})"
    return ""


def palabras_por_lado(item: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Devuelve las palabras de un solo lado que hay que confirmar, separadas en izquierda y derecha."""
    raw_a = item.get("a", {}).get("raw_name") or ""
    raw_b = item.get("b", {}).get("raw_name") or ""
    tokens_a = tokenize_side(raw_a)
    tokens_b = tokenize_side(raw_b)

    cat_a = {cat for cat, words in PALABRAS_ENVASE.items() if any(w in words for w in tokens_a)}
    cat_b = {cat for cat, words in PALABRAS_ENVASE.items() if any(w in words for w in tokens_b)}

    envase_words_a: set[str] = set()
    envase_words_b: set[str] = set()
    if cat_a and cat_b and cat_a != cat_b:
        diff_a = cat_a - cat_b
        diff_b = cat_b - cat_a
        envase_words_a = {w for w in tokens_a if any(w in PALABRAS_ENVASE[c] for c in diff_a)}
        envase_words_b = {w for w in tokens_b if any(w in PALABRAS_ENVASE[c] for c in diff_b)}

    izq, der = only_in_each_side(raw_a, raw_b)

    brand_a = item.get("a", {}).get("brand") or ""
    brand_b = item.get("b", {}).get("brand") or ""
    brand_tokens = set(tokenize_side(brand_a) + tokenize_side(brand_b))

    res_izq = []
    seen_izq = set()
    for w in izq:
        if (w not in NEUTRAS or w in envase_words_a) and w not in brand_tokens and w not in seen_izq:
            seen_izq.add(w)
            res_izq.append(w)

    res_der = []
    seen_der = set()
    for w in der:
        if (w not in NEUTRAS or w in envase_words_b) and w not in brand_tokens and w not in seen_der:
            seen_der.add(w)
            res_der.append(w)

    return res_izq, res_der


def palabras_a_confirmar(item: dict[str, Any]) -> list[str]:
    """Extrae palabras exclusivas de cada lado que no son neutras ni parte de la marca."""
    izq, der = palabras_por_lado(item)
    seen = set()
    res = []
    for w in izq + der:
        if w not in seen:
            seen.add(w)
            res.append(w)
    return res


def _matches_4(w: str, other_words: list[str]) -> bool:
    if len(w) < 4:
        return False
    pref = w[:4]
    return any(len(u) >= 4 and u[:4] == pref for u in other_words)


def _pick_word(words: list[str], other_words: list[str]) -> str:
    filtered = [w for w in words if not _matches_4(w, other_words)]
    cands = filtered if filtered else list(words)
    with_digit_or_pack = [w for w in cands if any(c.isdigit() for c in w) or "pack" in w]
    if with_digit_or_pack:
        return with_digit_or_pack[0]
    return max(cands, key=len)


def palabras_para_escribir(izq: list[str], der: list[str]) -> list[str]:
    """Elige una palabra de cada lado para que el usuario confirme."""
    res = []
    if izq:
        res.append(_pick_word(izq, der))
    if der:
        res.append(_pick_word(der, izq))
    return res


def parse_razones(texto: str) -> list[str] | None:
    """Parsea opciones 1-7 separadas por espacios o comas. Devuelve lista de atributos ordenados por número."""
    parts = texto.replace(",", " ").split()
    if not parts:
        return None
    for p in parts:
        if p not in RAZONES_PARES:
            return None
    sorted_digits = sorted(set(parts), key=int)
    return [RAZONES_PARES[d] for d in sorted_digits]


def render_pair(item: dict[str, Any], width: int = 100) -> str:
    """Muestra por lado: tienda, raw_name, brand, departamento y category_path."""
    half = (width - 3) // 2

    def format_side(side: dict[str, Any]) -> list[str]:
        cat = side.get("category_path") or ""
        lines = [
            f"Tienda: {side.get('retailer', '')}",
            f"Marca:  {side.get('brand', '')}",
            f"Nombre: {side.get('raw_name', '')}",
            f"Depto:  {side.get('departamento', '')}",
            f"Cat:    {cat}",
        ]
        wrapped = []
        for line_txt in lines:
            wrapped.extend(textwrap.wrap(line_txt, width=half) or [""])
        return wrapped

    lines_a = format_side(item["a"])
    lines_b = format_side(item["b"])

    max_lines = max(len(lines_a), len(lines_b))
    lines_a.extend([""] * (max_lines - len(lines_a)))
    lines_b.extend([""] * (max_lines - len(lines_b)))

    out = []
    out.append("=" * width)
    out.append(f"Par: {item.get('item_id', '')}")
    out.append("-" * width)
    for la, lb in zip(lines_a, lines_b, strict=True):
        out.append(f"{la:<{half}} | {lb:<{half}}")
    out.append("-" * width)
    izq, der = only_in_each_side(item["a"].get("raw_name") or "", item["b"].get("raw_name") or "")
    out.append(f"Solo en la izquierda:  {', '.join(izq) if izq else '(ninguna)'}")
    out.append(f"Solo en la derecha:    {', '.join(der) if der else '(ninguna)'}")
    out.append("=" * width)
    return "\n".join(out)


def render_name(item: dict[str, Any], width: int = 100) -> str:
    """Renderiza el producto para etiquetado de nombres."""
    prod = item["producto"]
    cat = prod.get("category_path") or ""

    lines = [
        "=" * width,
        f"Producto: {item.get('item_id', '')}",
        "-" * width,
        f"Tienda: {prod.get('retailer', '')}",
        f"Marca:  {prod.get('brand', '')}",
        f"Nombre: {prod.get('raw_name', '')}",
        f"Depto:  {prod.get('departamento', '')}",
        f"Cat:    {cat}",
        "=" * width,
    ]
    return "\n".join(lines)


NOMBRES_OPCION_ENVASE = {
    "1": "lata",
    "2": "caja o tetrapak",
    "3": "bolsa, sobre, doypack, sachet o pouch",
    "4": "botella, frasco, pote, tarro, galonera, vaso, balde, bidón o pet",
    "5": "otro (bandeja, tubo, blíster, malla)",
}


def numero_en_nombre(valor: float, nombre: str) -> bool:
    """Verifica si el valor numérico aparece en el nombre."""
    t = strip_accents(nombre.lower())
    t = re.sub(r"(\d+),(\d+)", r"\1.\2", t)
    nums = re.findall(r"\d+(?:\.\d+)?", t)
    for n_str in nums:
        try:
            if float(n_str) == valor:
                return True
        except ValueError:
            pass
    return False


def envase_en_nombre(opcion: str, nombre: str) -> bool:
    """Verifica si alguna palabra del tipo de envase aparece como palabra completa en el nombre."""
    palabras = PALABRAS_ENVASE.get(opcion, set())
    if not palabras:
        return False
    tokens = set(tokenize_side(nombre))
    return bool(palabras & tokens)


PALABRAS_UNIDADES = {"twopack": 2, "duo": 2, "tripack": 3, "trio": 3, "sixpack": 6, "six": 6, "docena": 12}


def unidades_en_nombre(n: int, nombre: str) -> bool:
    """Verifica si el número de unidades aparece explícito o con palabras en el nombre."""
    if n == 1:
        return True
    if numero_en_nombre(float(n), nombre):
        return True
    tokens = set(tokenize_side(nombre))
    for tok in tokens:
        if PALABRAS_UNIDADES.get(tok) == n:
            return True
    return False


def ask_pair(
    input_fn: Callable[[str], str],
    palabras_izq: list[str] | None = None,
    palabras_der: list[str] | None = None,
    links: tuple[str, str] | None = None,
    *,
    palabras: list[str] | None = None,
) -> dict[str, Any] | None:
    """Pregunta por el par y devuelve la etiqueta o None si sale."""
    t0 = time.time()
    nota = ""
    vio_links = False

    if palabras is not None and palabras_izq is None and palabras_der is None:
        palabras_izq = list(palabras)
        palabras_der = []

    pal_izq = palabras_izq or []
    pal_der = palabras_der or []

    seen = set()
    palabras_revisadas: list[str] = []
    for w in pal_izq + pal_der:
        if w not in seen:
            seen.add(w)
            palabras_revisadas.append(w)

    def _ask_reasons(
        etiqueta: str, pal_rev: list[str] | None, conf: str | None
    ) -> dict[str, Any] | None | bool:
        pregunta_motivo = (
            "¿Qué cambia entre los dos? Marca todo lo que cambie, separado por espacios (ej.: 2 3)"
            if etiqueta == "NON_MATCH"
            else "¿Qué datos no pudiste confirmar? Márcalos todos, separados por espacios (ej.: 2 3)"
        )
        prompt_razon = (
            f"{pregunta_motivo}\n"
            "  1  El tipo de producto        (shampoo / acondicionador)\n"
            "  2  La variante                (sabor, aroma, versión: palta / coco)\n"
            "  3  El peso o volumen          (370 ml / 750 ml)\n"
            "  4  Las unidades del paquete   (1 lata / sixpack)\n"
            "  5  El envase                  (bolsa / caja, lata / botella)\n"
            "  6  La marca\n"
            "  7  Otra cosa                  (combo frente a producto suelto)\n"
            "  (v: volver a la pregunta anterior)\n"
            "> "
        )
        while True:
            try:
                r_choice = input_fn(prompt_razon).strip()
            except (KeyboardInterrupt, EOFError):
                return None
            if r_choice.lower() == "v":
                return True
            parsed = parse_razones(r_choice)
            if parsed:
                segundos = round(time.time() - t0, 2)
                return {
                    "etiqueta": etiqueta,
                    "atributo": parsed[0],
                    "atributos": parsed,
                    "palabras_revisadas": pal_rev,
                    "confirmacion": conf,
                    "palabras_escritas": None,
                    "vio_links": vio_links,
                    "nota": nota,
                    "etiquetador": "propietario",
                    "ts": ahora().isoformat(),
                    "segundos": segundos,
                    "version_guia": GUIA_VERSION,
                }
            print("Opción no válida. Escribe uno o más números del 1 al 7, separados por espacios, o 'v' para volver.")

    while True:
        prompt_main = (
            "¿Es exactamente el mismo artículo? (lo mismo que recibirías al comprar cualquiera de los dos)\n"
            "  s  Sí, es el mismo artículo\n"
            "  n  No, son artículos distintos\n"
            "  ?  No puedo decidirlo con lo que veo\n"
            "  l  Ver los enlaces de las dos tiendas (solo si dudas; decide por la foto y la descripción, no por el precio)\n"
            "  (a: agregar nota · u: deshacer el anterior · q: salir)\n"
            "> "
        )
        try:
            choice = input_fn(prompt_main).strip()
        except (KeyboardInterrupt, EOFError):
            return None

        if choice.lower() == "q":
            return None
        if choice.lower() == "u":
            return {"_action": "undo"}
        if choice.lower() == "a":
            try:
                nota = input_fn("Nota: ").strip()
            except (KeyboardInterrupt, EOFError):
                return None
            continue
        if choice.lower() == "l":
            vio_links = True
            url_a = links[0] if links and len(links) > 0 else ""
            url_b = links[1] if links and len(links) > 1 else ""
            print(
                "Enlaces (ábrelos solo si dudas; no decidas por el precio):\n"
                f"  Izquierda: {url_a}\n"
                f"  Derecha:   {url_b}"
            )
            continue

        if choice.lower() == "s":
            if palabras_revisadas:
                izq_str = " · ".join(pal_izq) if pal_izq else "(ninguna)"
                der_str = " · ".join(pal_der) if pal_der else "(ninguna)"
                pal_pedidas = palabras_para_escribir(pal_izq, pal_der)
                pedidas_str = " ".join(pal_pedidas)
                prompt_segunda = (
                    "Estas palabras aparecen solo en un lado:\n"
                    f"  Solo en la izquierda: {izq_str}\n"
                    f"  Solo en la derecha:   {der_str}\n"
                    "¿Alguna cambia el artículo (sabor, aroma, versión, tamaño, unidades, envase)?\n"
                    "  n  Sí, alguna cambia: no es el mismo artículo\n"
                    "  ?  No puedo saberlo\n"
                    f"  Si ninguna cambia, escribe: {pedidas_str}\n"
                    "  (v: volver a la pregunta anterior)"
                )
                volver_main = False
                while True:
                    print(prompt_segunda)
                    try:
                        ans2 = input_fn("> ").strip()
                    except (KeyboardInterrupt, EOFError):
                        return None
                    if ans2.lower() == "v":
                        volver_main = True
                        break
                    tokens_ans = set(tokenize_side(ans2))
                    tokens_ped = set(tokenize_side(pedidas_str))
                    if tokens_ans == tokens_ped and len(tokens_ans) > 0:
                        segundos = round(time.time() - t0, 2)
                        return {
                            "etiqueta": "MATCH",
                            "atributo": None,
                            "atributos": [],
                            "palabras_revisadas": list(palabras_revisadas),
                            "confirmacion": "escrita",
                            "palabras_escritas": list(pal_pedidas),
                            "vio_links": vio_links,
                            "nota": nota,
                            "etiquetador": "propietario",
                            "ts": ahora().isoformat(),
                            "segundos": segundos,
                            "version_guia": GUIA_VERSION,
                        }
                    if ans2.lower() == "n":
                        res_reasons = _ask_reasons("NON_MATCH", list(palabras_revisadas), "alguna")
                        if res_reasons is True:
                            volver_main = True
                            break
                        return res_reasons or None
                    if ans2 == "?":
                        res_reasons = _ask_reasons("UNCERTAIN", list(palabras_revisadas), "duda")
                        if res_reasons is True:
                            volver_main = True
                            break
                        return res_reasons or None
                    print(f"Para decir que es el mismo, escribe: {pedidas_str}. Si alguna cambia el artículo, responde n; si no sabes, ?.")
                if volver_main:
                    continue
            else:
                segundos = round(time.time() - t0, 2)
                return {
                    "etiqueta": "MATCH",
                    "atributo": None,
                    "atributos": [],
                    "palabras_revisadas": None,
                    "confirmacion": None,
                    "palabras_escritas": None,
                    "vio_links": vio_links,
                    "nota": nota,
                    "etiquetador": "propietario",
                    "ts": ahora().isoformat(),
                    "segundos": segundos,
                    "version_guia": GUIA_VERSION,
                }

        if choice.lower() == "n" or choice == "?":
            etiqueta = "NON_MATCH" if choice.lower() == "n" else "UNCERTAIN"
            res_reasons = _ask_reasons(etiqueta, None, None)
            if res_reasons is True:
                continue
            return res_reasons or None

        print("Opción no válida.")


def describe_name_label(rec: dict[str, Any]) -> str:
    """Genera el resumen legible de lo etiquetado en un nombre."""
    if rec.get("combo"):
        marca = rec.get("marca") or "-"
        return f"combo · marca: {marca}"

    parts = []
    if rec.get("al_peso"):
        parts.append("al peso")
    else:
        u = rec.get("unidades")
        if u is not None:
            parts.append(f"{u} unidades" if u != 1 else "1 unidad")

        cv = rec.get("contenido_valor")
        cu = rec.get("contenido_unidad")
        ces = rec.get("contenido_es")
        if cv is not None and cu:
            val_str = f"{cv:g}"
            if ces == "total":
                parts.append(f"{val_str} {cu} en total")
            elif ces == "unidad":
                parts.append(f"{val_str} {cu} por unidad")
            else:
                parts.append(f"{val_str} {cu}")

    marca = rec.get("marca") or "-"
    parts.append(f"marca: {marca}")

    if not rec.get("al_peso") and not rec.get("combo"):
        parts.append("no es combo")

    return " · ".join(parts)


def ask_name(
    input_fn: Callable[[str], str],
    brand: str | None = None,
    nombre: str = "",
) -> dict[str, Any] | None:
    """Pregunta cada campo de nombres según la Guía 4 sin valores por defecto."""
    t0 = time.time()

    while True:
        try:
            print("Responde solo con lo que dice el texto. Si no lo dice: -")
            # 1. Combo
            while True:
                resp_combo = input_fn("1. ¿Junta productos distintos (combo)?   s sí · n no\n> ").strip().lower()
                if resp_combo == "q":
                    return None
                if resp_combo.endswith("!"):
                    print("Ya no se usa !. Si el nombre no lo dice, responde -.")
                    continue
                if resp_combo in ("s", "n"):
                    is_combo = (resp_combo == "s")
                    break
                print("Responde 's' o 'n'.")

            if is_combo:
                # Si es combo, solo se pregunta la marca
                al_peso = None
                unidades = None
                cont_valor = None
                cont_unidad = None
                cont_es = None

                while True:
                    resp_marca = input_fn(f"6. Marca (= para copiar '{brand or ''}'):\n> ").strip()
                    if resp_marca.endswith("!"):
                        print("Ya no se usa !. Si el nombre no lo dice, responde -.")
                        continue
                    if resp_marca:
                        marca_val = brand if resp_marca == "=" else (None if resp_marca == "-" else resp_marca)
                        break

                nota = input_fn("Nota (Enter para omitir):\n> ").strip()

            else:
                # 2. Cómo se vende
                while True:
                    resp_vende = input_fn("2. ¿Cómo se vende?   1 por unidad o paquete · 2 al peso (precio por kilo)\n> ").strip()
                    if resp_vende.endswith("!"):
                        print("Ya no se usa !. Si el nombre no lo dice, responde -.")
                        continue
                    if resp_vende in ("1", "2"):
                        al_peso = (resp_vende == "2")
                        break
                    print("Responde '1' o '2'.")

                if al_peso:
                    unidades = None
                    cont_valor = None
                    cont_unidad = None
                    cont_es = None
                else:
                    # 3. Unidades
                    while True:
                        resp_u = input_fn("3. ¿Cuántas unidades iguales trae lo que compras? (1 si es uno solo)\n> ").strip()
                        if resp_u.endswith("!"):
                            print("Ya no se usa !. Si el nombre no lo dice, responde -.")
                            continue
                        if resp_u:
                            try:
                                unidades = int(resp_u)
                                if unidades >= 1:
                                    if nombre and not unidades_en_nombre(unidades, nombre):
                                        print(f"El nombre no dice {unidades} unidades. Escribe las unidades que dice el nombre, o 1 si es uno solo.")
                                        continue
                                    break
                            except ValueError:
                                pass
                        print("Ingresa un número entero mayor o igual a 1.")

                    # 4. Peso o volumen
                    while True:
                        resp_cont = input_fn("4. ¿Qué peso o volumen dice el nombre? (ej. 390 g, 1.5 l, 5 lb, 12 oz; - si no dice)\n> ").strip()
                        if not resp_cont:
                            continue
                        if resp_cont.endswith("!"):
                            print("Ya no se usa !. Si el nombre no lo dice, responde -.")
                            continue
                        if resp_cont == "-":
                            parsed_c = None
                            break
                        try:
                            parsed_c = parse_contenido(resp_cont)
                        except ValueError as e:
                            print(f"Error: {e}. Ejemplo: '390 g', '1.5 l', '5 lb', '12 oz' o '-' si no dice.")
                            continue

                        if parsed_c is None:
                            continue
                        cont_valor, cont_unidad = parsed_c
                        if nombre and not numero_en_nombre(cont_valor, nombre):
                            print(f"El nombre no dice {resp_cont}. Escribe el peso o volumen tal como aparece en el nombre, o - si no dice ninguno. Si lo dice de otra forma (por ejemplo 1/2 kg), responde - y explícalo en la nota.")
                            continue
                        break

                    if parsed_c is not None:
                        cont_valor, cont_unidad = parsed_c
                        if unidades == 1:
                            cont_es = "unidad"
                        else:
                            # 5. Cada unidad o total
                            while True:
                                resp_es = input_fn(f"5. Esos {resp_cont}, ¿son de cada unidad o de todo el paquete?   c cada unidad · t todo el paquete\n> ").strip().lower()
                                if resp_es.endswith("!"):
                                    print("Ya no se usa !. Si el nombre no lo dice, responde -.")
                                    continue
                                if resp_es in ("c", "t"):
                                    cont_es = "unidad" if resp_es == "c" else "total"
                                    break
                                print("Responde 'c' para cada unidad o 't' para todo el paquete.")
                    else:
                        cont_valor = None
                        cont_unidad = None
                        cont_es = None

                # 6. Marca
                while True:
                    resp_marca = input_fn(f"6. Marca (= para copiar '{brand or ''}'):\n> ").strip()
                    if resp_marca.endswith("!"):
                        print("Ya no se usa !. Si el nombre no lo dice, responde -.")
                        continue
                    if resp_marca:
                        marca_val = brand if resp_marca == "=" else (None if resp_marca == "-" else resp_marca)
                        break

                nota = input_fn("Nota (Enter para omitir):\n> ").strip()

            segundos = round(time.time() - t0, 2)
            rec = {
                "combo": is_combo,
                "al_peso": al_peso,
                "unidades": unidades,
                "contenido_valor": cont_valor,
                "contenido_unidad": cont_unidad,
                "contenido_es": cont_es,
                "marca": marca_val,
                "nota": nota,
                "etiquetador": "propietario",
                "ts": ahora().isoformat(),
                "segundos": segundos,
                "version_guia": GUIA_VERSION,
            }

            resumen_str = describe_name_label(rec)
            action = input_fn(f"\nResumen: {resumen_str}\nEnter guarda · r repite este producto\n> ").strip().lower()
            if action == "r":
                print("\nReiniciando etiquetado de este producto...\n")
                continue

            return rec

        except (KeyboardInterrupt, EOFError):
            return None


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(errors="replace")
    parser = argparse.ArgumentParser(description="Herramienta interactiva de etiquetado.")
    parser.add_argument("kind", choices=["pares", "nombres"], help="Tipo de etiquetado")
    parser.add_argument("--piloto", action="store_true", help="Etiquetar muestra piloto")
    parser.add_argument("--ronda", type=int, default=3, help="Ronda del piloto (1, 2, 3)")
    parser.add_argument("--revision", action="store_true", help="Modo de segunda revisión a ciegas")
    parser.add_argument("--tercera", action="store_true", help="Modo de tercera revisión a ciegas")
    parser.add_argument("--adjudicar", action="store_true", help="Modo de adjudicación de desacuerdos")
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Ruta a fixtures")

    args = parser.parse_args(argv)
    if (args.revision or args.tercera) and args.kind == "nombres":
        print("La revisión es solo de pares.")
        return 1
    if args.adjudicar and args.kind == "nombres":
        print("La adjudicación es solo de pares.")
        return 1

    if args.piloto:
        print("El piloto terminó. Para el etiquetado completo usa: make etiquetar-pares o make etiquetar-nombres.")
        return 1

    fixtures_dir = Path(args.fixtures)
    labels_rev = load_labels(fixtures_dir / "etiquetas_pares_revision.jsonl")

    if args.adjudicar:
        rev_path = fixtures_dir / "revision_pares.json"
        ter_path = fixtures_dir / "tercera_pares.json"
        if not rev_path.exists() or not ter_path.exists():
            print("Primero termina la tercera revisión: make tercera-revision.")
            return 1

        rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
        ter_data = json.loads(ter_path.read_text(encoding="utf-8"))
        labels_rev = load_labels(fixtures_dir / "etiquetas_pares_revision.jsonl")
        labels_ter = load_labels(fixtures_dir / "etiquetas_pares_tercera.jsonl")

        missing_rev = [it["item_id"] for it in rev_data.get("items", []) if it["item_id"] not in labels_rev]
        missing_ter = [it["item_id"] for it in ter_data.get("items", []) if it["item_id"] not in labels_ter]
        if missing_rev or missing_ter:
            print("Primero termina la tercera revisión: make tercera-revision.")
            return 1

        from scripts.referencia.consolidar import grupos_y_respuestas

        grupos = grupos_y_respuestas(fixtures_dir)
        disagreements = []
        for orig, g in grupos.items():
            resps = g["respuestas"]
            etiquetas_set = {r["etiqueta"] for r in resps}
            if len(etiquetas_set) > 1:
                disagreements.append(orig)

        disagreements.sort(key=lambda orig: stable_key(f"decision|{orig}"))
        if not disagreements:
            print("No hay desacuerdos por adjudicar.")
            return 0

        all_items: dict[str, dict[str, Any]] = {}
        for div in ("entrenamiento", "calibracion", "test"):
            p = fixtures_dir / f"pares_{div}.jsonl"
            if p.exists():
                with p.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            it = json.loads(line)
                            all_items[it["item_id"]] = it
        queue = [all_items[orig] for orig in disagreements if orig in all_items]
        l_path = fixtures_dir / "etiquetas_pares_adjudicacion.jsonl"
    elif args.revision:
        rev_path = fixtures_dir / "revision_pares.json"
        if not rev_path.exists():
            print(f"No existe {rev_path}.")
            return 1
        rev_data = json.loads(rev_path.read_text(encoding="utf-8"))
        all_items = {}
        for div in ("entrenamiento", "calibracion", "test"):
            p = fixtures_dir / f"pares_{div}.jsonl"
            if p.exists():
                with p.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            it = json.loads(line)
                            all_items[it["item_id"]] = it
        queue = [all_items[it["item_id"]] for it in rev_data["items"] if it["item_id"] in all_items]
        l_path = fixtures_dir / "etiquetas_pares_revision.jsonl"
    elif args.tercera:
        ter_path = fixtures_dir / "tercera_pares.json"
        if not ter_path.exists():
            print(f"No existe {ter_path}.")
            return 1
        ter_data = json.loads(ter_path.read_text(encoding="utf-8"))
        all_items = {}
        for div in ("entrenamiento", "calibracion", "test"):
            p = fixtures_dir / f"pares_{div}.jsonl"
            if p.exists():
                with p.open("r", encoding="utf-8") as f:
                    for line in f:
                        if line.strip():
                            it = json.loads(line)
                            all_items[it["item_id"]] = it
        queue = [all_items[it["item_id"]] for it in ter_data["items"] if it["item_id"] in all_items]
        l_path = fixtures_dir / "etiquetas_pares_tercera.jsonl"
    else:
        l_path = labels_path(fixtures_dir, args.kind, args.piloto, ronda=args.ronda)
        queue = load_queue(fixtures_dir, args.kind, args.piloto, ronda=args.ronda)

    if not queue:
        print(f"No hay cola de {args.kind} disponible.")
        return 1

    total_items = len(queue)

    while True:
        labels = load_labels(l_path)
        # Buscar primer item sin etiquetar
        cur_item = None
        cur_idx = 0
        for idx, it in enumerate(queue, 1):
            if it["item_id"] not in labels:
                cur_item = it
                cur_idx = idx
                break

        if not cur_item:
            print(f"¡Etiquetado de {args.kind} completado ({len(labels)}/{total_items})!")
            break

        cuenta, ultimo = respuestas_seguidas(fixtures_dir, ahora())
        if cuenta >= LIMITE_BLOQUE and ultimo is not None:
            reanudacion = (ultimo + timedelta(minutes=PAUSA_MINUTOS)).astimezone(LIMA_TZ).strftime("%H:%M")
            print(f"Ya respondiste {LIMITE_BLOQUE} seguidas. Descansa media hora: todo quedó guardado. Puedes seguir desde las {reanudacion}.")
            return 0

        if args.adjudicar:
            print(f"\nDecisión {cur_idx}/{total_items}")
            print(render_pair(cur_item))
            grp = grupos[cur_item["item_id"]]
            print("Tus respuestas a este par no coinciden:")
            for r_idx, r in enumerate(grp["respuestas"], 1):
                print(f"  {r_idx}. {resumen_respuesta(r)}")
            if len(grp["ids"]) > 1:
                print("Este par te apareció dos veces sin que lo supieras.")
            print("Decide cuál vale.\n")
            izq, der = palabras_por_lado(cur_item)
            url_a = cur_item.get("a", {}).get("product_url") or ""
            url_b = cur_item.get("b", {}).get("product_url") or ""
            links = (url_a, url_b)
            res = ask_pair(input, palabras_izq=izq, palabras_der=der, links=links)
        elif args.revision:
            print(f"\nRevisión {cur_idx}/{total_items} (etiquetados: {len(labels)})")
            print(render_pair(cur_item))
            izq, der = palabras_por_lado(cur_item)
            url_a = cur_item.get("a", {}).get("product_url") or ""
            url_b = cur_item.get("b", {}).get("product_url") or ""
            links = (url_a, url_b)
            res = ask_pair(input, palabras_izq=izq, palabras_der=der, links=links)
        elif args.tercera:
            print(f"\nTercera revisión {cur_idx}/{total_items} (etiquetados: {len(labels)})")
            print(render_pair(cur_item))
            izq, der = palabras_por_lado(cur_item)
            url_a = cur_item.get("a", {}).get("product_url") or ""
            url_b = cur_item.get("b", {}).get("product_url") or ""
            links = (url_a, url_b)
            res = ask_pair(input, palabras_izq=izq, palabras_der=der, links=links)
        else:
            print(f"\n{args.kind.capitalize()} {cur_idx}/{total_items} (etiquetados: {len(labels)})")
            if args.kind == "pares":
                print(render_pair(cur_item))
                izq, der = palabras_por_lado(cur_item)
                url_a = cur_item.get("a", {}).get("product_url") or ""
                url_b = cur_item.get("b", {}).get("product_url") or ""
                links = (url_a, url_b)
                res = ask_pair(input, palabras_izq=izq, palabras_der=der, links=links)
            else:
                print(render_name(cur_item))
                brand = cur_item["producto"].get("brand")
                raw_name = cur_item["producto"].get("raw_name") or ""
                res = ask_name(input, brand=brand, nombre=raw_name)

        if res is None:
            print("\nSaliendo de la herramienta de etiquetado.")
            break

        if res.get("_action") == "undo":
            if args.adjudicar:
                ultimo_grupo = None
                if l_path.exists():
                    with l_path.open("r", encoding="utf-8") as f:
                        for line in f:
                            if line.strip():
                                try:
                                    rec = json.loads(line)
                                except Exception:
                                    continue
                                if not rec.get("anulada") and rec.get("item_id") in labels:
                                    ultimo_grupo = rec.get("grupo")
                if not ultimo_grupo:
                    print("No hay etiquetas para deshacer.")
                    continue
                now_ts = ahora().isoformat()
                for gid in ultimo_grupo:
                    append_label(l_path, {
                        "item_id": gid,
                        "anulada": True,
                        "ts": now_ts,
                    })
                print(f"Decisión del grupo {ultimo_grupo} anulada.")
                continue
            else:
                active_ids = list(labels.keys())
                if not active_ids:
                    print("No hay etiquetas para deshacer.")
                    continue
                last_id = active_ids[-1]
                append_label(l_path, {
                    "item_id": last_id,
                    "anulada": True,
                    "ts": ahora().isoformat(),
                })
                print(f"Etiqueta de {last_id} anulada.")
                continue

        if args.adjudicar:
            while True:
                try:
                    nota_adj = input("¿Por qué? Escribe una nota corta (obligatoria):\n> ").strip()
                except (KeyboardInterrupt, EOFError):
                    print("\nSaliendo de la herramienta de etiquetado.")
                    return 0
                if nota_adj:
                    break
                print("La nota es obligatoria.")

            nota_a = (res.get("nota") or "").strip()
            if nota_a:
                res["nota"] = f"{nota_a} · {nota_adj}"
            else:
                res["nota"] = nota_adj

            ts_decision = ahora().isoformat()
            res["ts"] = ts_decision
            grp = grupos[cur_item["item_id"]]
            res["grupo"] = list(grp["ids"])
            res["respuestas"] = [
                {"pasada": r["pasada"], "item_id": r["item_id"], "etiqueta": r["etiqueta"]}
                for r in grp["respuestas"]
            ]
            for gid in grp["ids"]:
                rec_gid = dict(res)
                rec_gid["item_id"] = gid
                append_label(l_path, rec_gid)
            print(f"\n{describe_pair_label(res)}\n")
        else:
            res["item_id"] = cur_item["item_id"]
            append_label(l_path, res)
            if args.kind == "pares":
                print(f"\n{describe_pair_label(res)}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
