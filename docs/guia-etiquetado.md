# Guía de etiquetado del conjunto de referencia (versión 6)

Tus respuestas son la verdad contra la que se mide todo el sistema. Responde lo que es cierto, no lo que crees que el sistema diría. La herramienta no te muestra lo que piensa el sistema, a propósito.

Cada respuesta se guarda al momento y puedes parar cuando quieras (`q`). Si te equivocas, `u` deshace la última. Después de 50 respuestas seguidas, la herramienta se detiene y no te deja seguir hasta media hora después de la última: es a propósito, porque con cansancio se responde por reflejo. Cuentan como seguidas las respuestas sin una pausa de media hora entre ellas.

## Pares: ¿es exactamente el mismo artículo?

Es el mismo artículo si, al comprar cualquiera de los dos, recibes exactamente lo mismo: misma marca, mismo tipo de producto, misma variante (sabor, aroma, versión), mismo peso o volumen, mismas unidades por paquete y mismo envase.

No importan la redacción, el orden, las mayúsculas, las tildes ni las abreviaturas ("Frasco 370ml" y "370 ml").

**Las respuestas**
- `s`: sí, es el mismo artículo.
- `n`: no, son artículos distintos. Luego marcas todo lo que cambia, separado por espacios (por ejemplo `2 3`):
  1. el tipo de producto (shampoo / acondicionador);
  2. la variante (sabor, aroma, versión: palta / coco, "Zero" / normal);
  3. el peso o volumen (1.5 l / 3 l);
  4. las unidades del paquete (una lata / sixpack, "Twopack", "Pack x 3");
  5. el envase (bolsa / caja, lata / botella);
  6. la marca;
  7. otra cosa (un combo frente al producto suelto).
- `?`: no puedes decidirlo. Luego marcas, con la misma lista, los datos que no pudiste confirmar. **`?` es una respuesta correcta: es mejor que adivinar.**
- `l`: muestra los enlaces de las dos tiendas. Ábrelos solo si dudas, para ver la foto y la descripción. **No decidas por el precio.** Queda anotado que los viste.

**Mismo producto, otra variante o tamaño:** es `n`, y marcas qué cambia. Así queda registrado que son parecidos pero no iguales.

**Si un dato falta en un lado:** que no lo diga no prueba que sean iguales ni que sean distintos. Si lo sabes del producto, o lo ves en los enlaces (`l`), decide con eso. Si no, responde `?` y marca ese dato.

**Las palabras "solo en la izquierda / solo en la derecha"** salen del texto, no del sistema. Revisa cada una: ¿cambia el artículo (palta / coco, twopack) o es solo otra forma de escribirlo, o un dato que un lado no dice ("frasco")?

**La segunda pregunta.** Si respondes `s` y quedan palabras de un solo lado que no son de unidades, medida ni marca, la herramienta te muestra las de cada lado y pregunta si alguna cambia el artículo. El envase también aparece cuando cada lado dice uno distinto (botella / caja).
- `n`: alguna cambia; no es el mismo artículo. Luego marcas qué cambia.
- `?`: no puedes saberlo. Luego marcas qué datos no pudiste confirmar.
- Si ninguna cambia el artículo, escribe las palabras que te pide la herramienta: una de cada lado, la que más probablemente cambie el artículo (por ejemplo `jasmine jazmin`). Puedes escribirlas en cualquier orden, sin tildes ni mayúsculas. Si al escribirlas ves que dicen cosas distintas, responde `n`.

Léela palabra por palabra, no solo las que te pide escribir: es la pregunta que atrapa los cambios de una sola palabra (multifrutas / mora, fresa / naranja, shampoo / acondicionador, twopack).

## Segunda revisión de pares

Vas a volver a ver algunos pares sin tu respuesta anterior: unos porque los respondiste muy rápido o con la segunda pregunta, y otros elegidos al azar. No sabrás cuál es cuál. Respóndelos como si fueran nuevos.

Si tus respuestas no coinciden, lo decides al final (ver «Decisión final»).

## Tercera revisión de pares

Vas a ver otra vez, sin tus respuestas anteriores, todos los pares que alguna vez respondiste "es el mismo" mientras la herramienta mostraba palabras de un solo lado. Son los que más se equivocan cuando se responde rápido. Respóndelos como si fueran nuevos.

## Decisión final

Al terminar la tercera revisión, la herramienta te muestra los pares donde tus respuestas no coinciden, con todas tus respuestas en palabras. También te muestra los pares que te aparecieron dos veces sin que lo supieras y respondiste distinto. Decides cuál vale y escribes por qué. Ninguna respuesta se borra: todas quedan guardadas.

## Nombres: ¿qué dice el texto?

Responde **solo con lo que dice el texto de la pantalla** (nombre, marca y categoría), aunque sepas más del producto. La pantalla no muestra el enlace, a propósito. Si el texto no lo dice, responde `-`.

1. **¿Junta productos distintos (combo)?** `s` o `n`. Ejemplos: "Shampoo + Acondicionador", "Whey + Creatina + Scoop", "Ron + Vaso". Si es combo, solo se pregunta la marca.
2. **¿Cómo se vende?**
   - `1` por unidad o por paquete;
   - `2` al peso: el precio es por kilo ("Corazón de Pollo x kg"). Si se vende al peso, no se preguntan unidades ni peso.
3. **¿Cuántas unidades iguales trae lo que compras?** Si es uno solo, `1`. Las piezas o porciones de un mismo producto no son unidades: "Medio pollo en 4 piezas" y "Torta 10 porciones" son `1`.
4. **¿Qué peso o volumen dice el nombre?** Escríbelo tal como viene, sin convertir: `390 g`, `1.5 l`, `750 ml`, `5 lb`, `12 oz`. Si no dice peso ni volumen, `-`. Si el nombre da dos pesos distintos unidos con "+" ("Hot Dog 400 g + 200 g"), responde `-` y explícalo en la nota.
5. **Si trae más de una unidad y escribiste un peso o volumen: ¿es de cada unidad o del total?**
   - `c`: de cada unidad ("Botella 750ml Paquete 6un": cada botella tiene 750 ml);
   - `t`: del total ("Té Pack 100 Und 120 g": los 120 g son de las 100 bolsitas juntas).
6. **Marca:** `=` copia el campo marca. Si ese campo está vacío o equivocado, escribe la marca que aparece en el nombre.

**El envase ya no se pregunta en nombres:** la herramienta lo lee sola del nombre. En los pares sí cuenta, y ahí puedes usar lo que sabes del producto.

**La herramienta revisa las unidades y el peso.** Si escribes un número de unidades o un peso que no aparece en el nombre, te avisa y vuelve a preguntar. Las unidades también valen si el nombre las dice con palabras: twopack o dúo (2), tripack o trío (3), six pack (6), docena (12). Si el nombre lo dice de otra forma (por ejemplo "1/2 kg"), responde `-` y explícalo en la nota.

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
| Pollo al Horno Bolsa 800 g / Medio pollo en 4 Piezas | 1 | 800 g | (no se pregunta) |
| Pack Hot Dog 400 g + 200 g | 1 | - (y una nota) | (no se pregunta) |
| Corazón de Pollo x kg | (al peso) | | |
