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

GUIA_VERSION = "2"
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

ATRIBUTOS = {
    "t": "tipo",
    "v": "variante",
    "c": "contenido",
    "p": "pack",
    "e": "presentacion",
    "k": "marca",
    "o": "otro",
}

PRESENTACIONES = {
    "l": "lata",
    "c": "caja",
    "f": "flexible",
    "r": "rigido",
    "o": "otro",
    "-": None,
}


def parse_contenido(texto: str) -> tuple[float, str] | None:
    """Acepta '390 g', '1,5 l', '1.5L' y '21ml', con unidad en {g, kg, ml, l, m, cm, oz};

    devuelve None para '-'; lanza ValueError en cualquier otro caso.
    """
    texto = texto.strip()
    if texto == "-":
        return None

    # Normalizar coma a punto
    texto = texto.replace(",", ".")
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(g|kg|ml|l|m|cm|oz)$", texto, re.IGNORECASE)
    if not m:
        raise ValueError(f"Formato de contenido inválido: '{texto}'")

    val = float(m.group(1))
    unit = m.group(2).lower()
    return val, unit


def labels_path(fixtures: Path, kind: str, piloto: bool) -> Path:
    prefix = "etiquetas_piloto_" if piloto else "etiquetas_"
    return fixtures / f"{prefix}{kind}.jsonl"


def load_queue(fixtures: Path, kind: str, piloto: bool = False) -> list[dict[str, Any]]:
    """Carga la cola de ítems a etiquetar."""
    items = []
    if piloto:
        p = fixtures / f"{kind}_piloto.jsonl"
        if p.exists():
            with p.open("r", encoding="utf-8") as f:
                for line in f:
                    if line.strip():
                        items.append(json.loads(line))
        # Ordenar por stable_key(item_id) para piloto
        import hashlib
        items.sort(key=lambda x: hashlib.sha256(f"20261116:{x['item_id']}".encode()).hexdigest())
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


def describe_pair_label(rec: dict[str, Any]) -> str:
    """Genera la confirmación tras guardar un par."""
    etq = rec.get("etiqueta")
    if etq == "MATCH":
        return "✔ Guardado: SÍ es el mismo artículo."
    attr = rec.get("atributo")
    attr_desc = DESC_ATRIBUTO.get(attr, attr or "")
    if etq == "NON_MATCH":
        return f"✔ Guardado: NO es el mismo artículo — cambia {attr_desc}."
    return f"✔ Guardado: NO DECIDIDO — falta confirmar {attr_desc}."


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
            f"URL:    {side.get('product_url', '')}",
        ]
        wrapped = []
        for l in lines:
            wrapped.extend(textwrap.wrap(l, width=half) or [""])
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
        f"URL:    {prod.get('product_url', '')}",
        "=" * width,
    ]
    return "\n".join(lines)


def ask_pair(input_fn: Callable[[str], str]) -> dict[str, Any] | None:
    """Pregunta por el par y devuelve la etiqueta o None si sale."""
    t0 = time.time()
    nota = ""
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
            segundos = round(time.time() - t0, 2)
            return {
                "etiqueta": "MATCH",
                "atributo": None,
                "nota": nota,
                "etiquetador": "propietario",
                "ts": datetime.now(LIMA_TZ).isoformat(),
                "segundos": segundos,
                "version_guia": GUIA_VERSION,
            }

        if choice.lower() == "n" or choice == "?":
            etiqueta = "NON_MATCH" if choice.lower() == "n" else "UNCERTAIN"
            pregunta_motivo = (
                "¿Qué cambia entre los dos? (si cambian varias cosas, elige la primera de la lista)"
                if etiqueta == "NON_MATCH"
                else "¿Qué dato no pudiste confirmar?"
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

            volver = False
            while True:
                try:
                    r_choice = input_fn(prompt_razon).strip()
                except (KeyboardInterrupt, EOFError):
                    return None

                if r_choice.lower() == "v":
                    volver = True
                    break
                if r_choice in RAZONES_PARES:
                    segundos = round(time.time() - t0, 2)
                    return {
                        "etiqueta": etiqueta,
                        "atributo": RAZONES_PARES[r_choice],
                        "nota": nota,
                        "etiquetador": "propietario",
                        "ts": datetime.now(LIMA_TZ).isoformat(),
                        "segundos": segundos,
                        "version_guia": GUIA_VERSION,
                    }
                print("Opción no válida. Ingresa un número del 1 al 7 o 'v' para volver.")

            if volver:
                continue

        print("Opción no válida.")


def ask_name(input_fn: Callable[[str], str], brand: str | None = None) -> dict[str, Any] | None:
    """Pregunta cada campo de nombres en orden sin valores por defecto."""
    t0 = time.time()
    try:
        # Marca
        while True:
            resp_marca = input_fn(f"Marca (o '=' para '{brand or ''}'): ").strip()
            if resp_marca:
                marca_val = brand if resp_marca == "=" else (None if resp_marca == "-" else resp_marca)
                break

        # Contenido
        while True:
            resp_cont = input_fn("Contenido (ej. '390 g', '1.5 l', '-' si desconocido): ").strip()
            if resp_cont:
                try:
                    cont_tuple = parse_contenido(resp_cont)
                    break
                except ValueError as e:
                    print(f"Error: {e}")

        # Pack
        while True:
            resp_pack = input_fn("Pack (unidades iguales juntas, '-' si desc): ").strip()
            if resp_pack:
                if resp_pack == "-":
                    pack_val = None
                    break
                try:
                    pack_val = int(resp_pack)
                    break
                except ValueError:
                    print("Debe ser un número entero o '-'")

        # Piezas
        while True:
            resp_piezas = input_fn("Piezas (si no hay peso/volumen, '-' si desc): ").strip()
            if resp_piezas:
                if resp_piezas == "-":
                    piezas_val = None
                    break
                try:
                    piezas_val = int(resp_piezas)
                    break
                except ValueError:
                    print("Debe ser un número entero o '-'")

        # Presentación: l, c, f, r, o, -
        while True:
            resp_pres = input_fn("Presentación [l:lata, c:caja, f:flexible, r:rígido, o:otro, -:desc]: ").strip().lower()
            if resp_pres in PRESENTACIONES:
                pres_val = PRESENTACIONES[resp_pres]
                break
            print("Opción no válida.")

        # Combo: s / n
        while True:
            resp_combo = input_fn("Combo (junta productos distintos) [s/n]: ").strip().lower()
            if resp_combo in ("s", "n"):
                combo_val = (resp_combo == "s")
                break
            print("Responde 's' o 'n'.")

        # Nota
        resp_nota = input_fn("Nota (opcional, Enter para omitir): ").strip()

    except (KeyboardInterrupt, EOFError):
        return None

    segundos = round(time.time() - t0, 2)
    return {
        "marca": marca_val,
        "contenido_valor": cont_tuple[0] if cont_tuple else None,
        "contenido_unidad": cont_tuple[1] if cont_tuple else None,
        "pack": pack_val,
        "piezas": piezas_val,
        "presentacion": pres_val,
        "combo": combo_val,
        "nota": resp_nota,
        "etiquetador": "propietario",
        "ts": datetime.now(LIMA_TZ).isoformat(),
        "segundos": segundos,
        "version_guia": GUIA_VERSION,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Herramienta interactiva de etiquetado.")
    parser.add_argument("kind", choices=["pares", "nombres"], help="Tipo de etiquetado")
    parser.add_argument("--piloto", action="store_true", help="Etiquetar muestra piloto")
    parser.add_argument("--fixtures", default="tests/fixtures/matching", help="Ruta a fixtures")

    args = parser.parse_args(argv)
    fixtures_dir = Path(args.fixtures)
    l_path = labels_path(fixtures_dir, args.kind, args.piloto)

    queue = load_queue(fixtures_dir, args.kind, args.piloto)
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
            res = ask_pair(input)
        else:
            print(render_name(cur_item))
            brand = cur_item["producto"].get("brand")
            res = ask_name(input, brand=brand)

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
