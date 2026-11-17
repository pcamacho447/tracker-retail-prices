# Guía de etiquetado del conjunto de referencia (versión 2)

Tus respuestas son la verdad contra la que se mide todo el sistema. Responde lo que es cierto, no lo que crees que el sistema diría. La herramienta no te muestra lo que piensa el sistema, a propósito.

Cada respuesta se guarda al momento y puedes parar cuando quieras (`q`). Si te equivocas, `u` deshace la última.

## Pares: ¿es exactamente el mismo artículo?

Es el mismo artículo si, al comprar cualquiera de los dos, recibes exactamente lo mismo: misma marca, mismo tipo de producto, misma variante (sabor, aroma, versión), mismo peso o volumen, mismas unidades por paquete y mismo envase.

No importan la redacción, el orden, las mayúsculas, las tildes ni las abreviaturas ("Frasco 370ml" y "370 ml").

**Las respuestas**
- `s`: sí, es el mismo artículo.
- `n`: no, son artículos distintos. Luego eliges qué cambia. Si cambian varias cosas, elige la primera de la lista:
  1. el tipo de producto (shampoo / acondicionador);
  2. la variante (sabor, aroma, versión: palta / coco, "Zero" / normal);
  3. el peso o volumen (1.5 l / 3 l);
  4. las unidades del paquete (una lata / sixpack);
  5. el envase (bolsa / caja, lata / botella);
  6. la marca;
  7. otra cosa (un combo frente al producto suelto).
- `?`: no puedes decidirlo. Luego eliges, con la misma lista, qué dato no pudiste confirmar.

**Mismo producto, otra variante o tamaño:** es `n`, y el motivo dice qué cambia. Así queda registrado que son parecidos pero no iguales.

**Si un dato falta en un lado:** que no lo diga no prueba que sean iguales ni que sean distintos. Si lo sabes del producto, o lo ves en los enlaces, decide con eso. Si no, responde `?` y marca ese dato.

**Las palabras "solo en la izquierda / solo en la derecha"** salen del texto, no del sistema. Revisa cada una: ¿cambia el artículo (palta / coco) o es solo otra forma de escribirlo, o un dato que un lado no dice ("frasco")?

## Nombres: ¿qué dice el texto?

Responde **solo con lo que dicen el nombre, la marca y la categoría**, aunque sepas más del producto. Si el texto no lo dice, responde `-`.

1. **¿Junta productos distintos (combo)?** `s` o `n`. Ejemplos: "Shampoo + Acondicionador", "Whey + Creatina + Scoop", "Ron + Vaso". Si es combo, solo se pregunta la marca.
2. **¿Cómo se vende?**
   - `1` por unidad o por paquete;
   - `2` al peso: el precio es por kilo ("Corazón de Pollo x kg"). Si se vende al peso, no se preguntan unidades ni peso.
3. **¿Cuántas unidades iguales trae lo que compras?** Si es uno solo, `1`.
4. **¿Qué peso o volumen dice el texto?** Escríbelo tal como viene, sin convertir: `390 g`, `1.5 l`, `750 ml`, `5 lb`, `12 oz`. Si no dice peso ni volumen, `-`.
5. **Si trae más de una unidad y escribiste un peso o volumen: ¿es de cada unidad o del total?**
   - `c`: de cada unidad ("Botella 750ml Paquete 6un": cada botella tiene 750 ml);
   - `t`: del total ("Té Pack 100 Und 120 g": los 120 g son de las 100 bolsitas juntas).
6. **Marca:** `=` copia el campo marca. Si ese campo está vacío o equivocado, escribe la marca que aparece en el nombre.
7. **¿Qué envase dice el texto?**
   - `1` lata;
   - `2` caja o tetrapak;
   - `3` bolsa, sobre, doypack, sachet o pouch;
   - `4` botella, frasco, pote, tarro, galonera, vaso, balde o bidón;
   - `5` otro (bandeja, tubo, blíster, malla);
   - `-` no lo dice ("Envase" y "Empaque" tampoco lo dicen).

Antes de guardar, la herramienta te muestra un resumen. Enter guarda y `r` vuelve a empezar ese producto.

| Texto | Unidades | Peso o volumen | ¿Cada una o total? |
|---|---|---|---|
| Agua sin Gas SAN LUIS Botella 750ml Paquete 6un | 6 | 750 ml | cada una |
| Jabón de Tocador Pack 3x110g | 3 | 110 g | cada una |
| Té Negro Pack 100 Und 120 g | 100 | 120 g | total |
| Mini Alfajores Caja 40un | 40 | - | (no se pregunta) |
| Tortilla de Maíz 10un | 10 | - | (no se pregunta) |
| Tallarín Espiga de Oro 500g | 1 | 500 g | (no se pregunta) |
| Proteína Whey Pro 5 LB Chocolate | 1 | 5 lb | (no se pregunta) |
| Corazón de Pollo x kg | (al peso) | | |
