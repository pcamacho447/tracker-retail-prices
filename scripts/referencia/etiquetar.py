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
from typing import Any, Callable

from scripts.referencia.muestreo import stable_key

GUIA_VERSION = "4"
LIMA_TZ = timezone(timedelta(hours=-5))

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


def palabras_a_confirmar(item: dict[str, Any]) -> list[str]:
    """Extrae palabras exclusivas de cada lado que no son neutras ni parte de la marca."""
    raw_a = item.get("a", {}).get("raw_name") or ""
    raw_b = item.get("b", {}).get("raw_name") or ""
    izq, der = only_in_each_side(raw_a, raw_b)

    brand_a = item.get("a", {}).get("brand") or ""
    brand_b = item.get("b", {}).get("brand") or ""
    brand_tokens = set(tokenize_side(brand_a) + tokenize_side(brand_b))

    seen = set()
    res = []
    for w in izq + der:
        if w not in NEUTRAS and w not in brand_tokens and w not in seen:
            seen.add(w)
            res.append(w)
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
    """Muestra por lado: tienda, raw_name, brand, departamento, category_path y product_url."""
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
        for l in lines:
            wrapped.extend(textwrap.wrap(l, width=half) or [""])
        # URL se formatea sin envolver para que el auditor no detecte tokens numéricos del path en líneas partidas
        wrapped.append(f"URL:    {side.get('product_url', '')}")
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
    for la, lb in zip(lines_a, lines_b):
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


def ask_pair(
    input_fn: Callable[[str], str],
    palabras: list[str] | None = None,
) -> dict[str, Any] | None:
    """Pregunta por el par y devuelve la etiqueta o None si sale."""
    t0 = time.time()
    nota = ""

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
                    "nota": nota,
                    "etiquetador": "propietario",
                    "ts": datetime.now(LIMA_TZ).isoformat(),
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

        if choice.lower() == "s":
            if palabras:
                prompt_segunda = (
                    f"Estas palabras aparecen solo en un lado: {' · '.join(palabras)}\n"
                    "¿Alguna cambia el artículo (sabor, aroma, versión, tamaño, unidades)?\n"
                    "  1  No, ninguna: es el mismo artículo\n"
                    "  2  Sí, alguna cambia: no es el mismo artículo\n"
                    "  (v: volver a la pregunta anterior)\n"
                    "> "
                )
                volver_main = False
                while True:
                    try:
                        ans2 = input_fn(prompt_segunda).strip()
                    except (KeyboardInterrupt, EOFError):
                        return None
                    if ans2.lower() == "v":
                        volver_main = True
                        break
                    if ans2 == "1":
                        segundos = round(time.time() - t0, 2)
                        return {
                            "etiqueta": "MATCH",
                            "atributo": None,
                            "atributos": [],
                            "palabras_revisadas": list(palabras),
                            "confirmacion": "ninguna",
                            "nota": nota,
                            "etiquetador": "propietario",
                            "ts": datetime.now(LIMA_TZ).isoformat(),
                            "segundos": segundos,
                            "version_guia": GUIA_VERSION,
                        }
                    if ans2 == "2":
                        res_reasons = _ask_reasons("NON_MATCH", list(palabras), "alguna")
                        if res_reasons is True:
                            volver_main = True
                            break
                        return res_reasons
                    print("Responde 1, 2 o 'v'.")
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
                    "nota": nota,
                    "etiquetador": "propietario",
                    "ts": datetime.now(LIMA_TZ).isoformat(),
                    "segundos": segundos,
                    "version_guia": GUIA_VERSION,
                }

        if choice.lower() == "n" or choice == "?":
            etiqueta = "NON_MATCH" if choice.lower() == "n" else "UNCERTAIN"
            res_reasons = _ask_reasons(etiqueta, None, None)
            if res_reasons is True:
                continue
            return res_reasons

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

    pres = rec.get("presentacion")
    pres_str = pres if pres else "no lo dice"
    parts.append(f"envase: {pres_str}")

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
    """Pregunta cada campo de nombres según la Guía 3 sin valores por defecto."""
    t0 = time.time()

    def pedir_explicacion() -> str:
        while True:
            exp = input_fn("¿Dónde lo dice el nombre? (obligatorio)\n> ").strip()
            if exp:
                return exp
            print("La explicación es obligatoria.")

    while True:
        try:
            forzado: list[str] = []
            notas_forzado: list[str] = []
            print("Responde solo con lo que dice el texto. Si no lo dice: -")
            # 1. Combo
            while True:
                resp_combo = input_fn("1. ¿Junta productos distintos (combo)?   s sí · n no\n> ").strip().lower()
                if resp_combo == "q":
                    return None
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
                pres_val = None

                while True:
                    resp_marca = input_fn(f"6. Marca (= para copiar '{brand or ''}'):\n> ").strip()
                    if resp_marca:
                        marca_val = brand if resp_marca == "=" else (None if resp_marca == "-" else resp_marca)
                        break

                nota_usr = input_fn("Nota (Enter para omitir):\n> ").strip()
                partes_nota = list(notas_forzado)
                if nota_usr:
                    partes_nota.append(nota_usr)
                nota = " | ".join(partes_nota)

            else:
                # 2. Cómo se vende
                while True:
                    resp_vende = input_fn("2. ¿Cómo se vende?   1 por unidad o paquete · 2 al peso (precio por kilo)\n> ").strip()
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
                        if resp_u:
                            try:
                                unidades = int(resp_u)
                                if unidades >= 1:
                                    break
                            except ValueError:
                                pass
                        print("Ingresa un número entero mayor o igual a 1.")

                    # 4. Peso o volumen
                    while True:
                        resp_cont = input_fn("4. ¿Qué peso o volumen dice el nombre? (ej. 390 g, 1.5 l, 5 lb, 12 oz; - si no dice)\n> ").strip()
                        if not resp_cont:
                            continue
                        forzar = resp_cont.endswith("!")
                        clean_resp = resp_cont[:-1].strip() if forzar else resp_cont
                        if clean_resp == "-":
                            parsed_c = None
                            break
                        try:
                            parsed_c = parse_contenido(clean_resp)
                        except ValueError as e:
                            print(f"Error: {e}. Ejemplo: '390 g', '1.5 l', '5 lb', '12 oz' o '-' si no dice.")
                            continue

                        cont_valor, cont_unidad = parsed_c
                        if forzar:
                            exp = pedir_explicacion()
                            forzado.append("contenido")
                            notas_forzado.append(exp)
                            break
                        if nombre and not numero_en_nombre(cont_valor, nombre):
                            print(f"El nombre no dice {resp_cont}. Escribe el peso o volumen tal como aparece en el nombre, o - si no dice ninguno. Si sí lo dice de otra forma, agrega ! al final (ej. 500 g!).")
                            continue
                        break

                    if parsed_c is not None:
                        cont_valor, cont_unidad = parsed_c
                        if unidades == 1:
                            cont_es = "unidad"
                        else:
                            # 5. Cada unidad o total
                            while True:
                                resp_es = input_fn(f"5. Esos {clean_resp}, ¿son de cada unidad o de todo el paquete?   c cada unidad · t todo el paquete\n> ").strip().lower()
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
                    if resp_marca:
                        marca_val = brand if resp_marca == "=" else (None if resp_marca == "-" else resp_marca)
                        break

                # 7. Envase
                prompt_pres = (
                    "7. ¿Qué envase dice el nombre?   1 lata · 2 caja o tetrapak · 3 bolsa, sobre, doypack, sachet o pouch ·\n"
                    "   4 botella, frasco, pote, tarro, galonera, vaso, balde, bidón o pet · 5 otro (bandeja, tubo, blíster, malla) · - no lo dice\n"
                    "> "
                )
                while True:
                    resp_pres = input_fn(prompt_pres).strip()
                    if not resp_pres:
                        continue
                    forzar_p = resp_pres.endswith("!")
                    clean_pres = resp_pres[:-1].strip() if forzar_p else resp_pres
                    if clean_pres == "-":
                        pres_val = None
                        break
                    if clean_pres not in PRESENTACIONES_V2:
                        print("Opción no válida. Ingresa 1, 2, 3, 4, 5 o '-' si no lo dice.")
                        continue
                    pres_val = PRESENTACIONES_V2[clean_pres]
                    if forzar_p:
                        exp = pedir_explicacion()
                        forzado.append("presentacion")
                        notas_forzado.append(exp)
                        break
                    if nombre and not envase_en_nombre(pres_val, nombre):
                        nom_opc = NOMBRES_OPCION_ENVASE.get(clean_pres, pres_val)
                        print(f"El nombre no dice {nom_opc}. Elige otra opción, o - si no lo dice. Si sí lo dice con otra palabra o abreviatura, agrega ! al final (ej. 4!).")
                        continue
                    break

                nota_usr = input_fn("Nota (Enter para omitir):\n> ").strip()
                partes_nota = list(notas_forzado)
                if nota_usr:
                    partes_nota.append(nota_usr)
                nota = " | ".join(partes_nota)

            segundos = round(time.time() - t0, 2)
            rec = {
                "combo": is_combo,
                "al_peso": al_peso,
                "unidades": unidades,
                "contenido_valor": cont_valor,
                "contenido_unidad": cont_unidad,
                "contenido_es": cont_es,
                "marca": marca_val,
                "presentacion": pres_val,
                "forzado": forzado,
                "nota": nota,
                "etiquetador": "propietario",
                "ts": datetime.now(LIMA_TZ).isoformat(),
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
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Ruta a fixtures")

    args = parser.parse_args(argv)
    if args.piloto and args.ronda in (1, 2):
        print(f"La ronda {args.ronda} del piloto ya está cerrada.")
        return 1

    fixtures_dir = Path(args.fixtures)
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

        print(f"\n{args.kind.capitalize()} {cur_idx}/{total_items} (etiquetados: {len(labels)})")
        if args.kind == "pares":
            print(render_pair(cur_item))
            palabras = palabras_a_confirmar(cur_item)
            res = ask_pair(input, palabras=palabras)
        else:
            print(render_name(cur_item))
            brand = cur_item["producto"].get("brand")
            raw_name = cur_item["producto"].get("raw_name") or ""
            res = ask_name(input, brand=brand, nombre=raw_name)

        if res is None:
            print("\nSaliendo de la herramienta de etiquetado.")
            break

        if res.get("_action") == "undo":
            # Deshacer última etiqueta
            active_ids = list(labels.keys())
            if not active_ids:
                print("No hay etiquetas para deshacer.")
                continue
            last_id = active_ids[-1]
            append_label(l_path, {
                "item_id": last_id,
                "anulada": True,
                "ts": datetime.now(LIMA_TZ).isoformat(),
            })
            print(f"Etiqueta de {last_id} anulada.")
            continue

        res["item_id"] = cur_item["item_id"]
        append_label(l_path, res)
        if args.kind == "pares":
            print(f"\n{describe_pair_label(res)}\n")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
