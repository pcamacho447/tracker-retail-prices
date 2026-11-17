# Guía de etiquetado del conjunto de referencia (versión 1)

Tus respuestas son la verdad contra la que se mide todo el sistema. Responde lo que es cierto, no lo que crees que el sistema diría. La herramienta no te muestra lo que piensa el sistema, a propósito.

Puedes parar cuando quieras: cada respuesta se guarda al momento. Si te equivocas, `u` deshace la última.

## Pares: ¿es el mismo artículo?

**La regla de la ausencia.** Que un dato falte en un lado no prueba que sean iguales ni que sean distintos. Para decidir, cuenta lo que dice el otro texto, lo que sabes del producto y lo que muestran las páginas de los enlaces.

**MATCH (`m`):** la evidencia muestra que, si compras cualquiera de los dos, recibes exactamente lo mismo: misma marca, tipo, variante (sabor, aroma, versión), contenido, unidades por paquete y presentación.
- Las diferencias de redacción, orden, mayúsculas, tildes o abreviaturas no importan ("Frasco 370ml" y "370 ml").
- Si un lado no dice un dato, la evidencia tiene que confirmarlo. Ejemplo: "Acondicionador Dove Óleo Nutrición Frasco 370ml" y "Acondicionador Dove Óleo Nutrición 370ml". Si sabes, o ves en la página, que ese producto solo viene en frasco, es MATCH.

**NON_MATCH (`n`) y el atributo:** la evidencia muestra una diferencia. Si hay varias, marca la primera en este orden:
- `t` tipo: shampoo y acondicionador.
- `v` variante: "Cuidado Total" y "Cuidado Total Zero"; sabor naranja y piña.
- `c` contenido: 1.5 L y 3 L.
- `p` pack: una lata y un sixpack.
- `e` presentación: bolsa y caja, o lata y botella, con el mismo contenido.
- `k` marca.
- `o` otro: por ejemplo, un combo frente al producto suelto.

**UNCERTAIN (`?`) y el atributo:** la evidencia no alcanza para decidir. Marca qué atributo quedó sin resolver, con las mismas teclas. Es mejor un UNCERTAIN que una adivinanza.

## Nombres: ¿qué dice el texto?

Responde lo que dicen el nombre, la marca y la categoría. Si no lo dicen, responde `-` (desconocido). No completes con lo que sabes del producto, salvo en la marca.

- **marca:** la marca comercial (Doritos, no Frito Lay). `=` copia el campo marca tal como viene.
- **contenido:** el contenido de UNA unidad: `390 g`, `1.5 l`, `21 ml`. Si se vende al peso ("x kg"), responde `-`. En "Pack 3x110g", el contenido es `110 g`.
- **pack:** cuántas unidades iguales vienen juntas. Sixpack: 6. "Botella 625ml Paquete 6un": 6. Producto suelto: 1.
- **piezas:** el conteo cuando no hay contenido en peso o volumen. "Tortillas 10un": 10. "Esponja 3un": 3. Si hay contenido en g o ml, responde `-`.
- **presentación:**
  - `l` lata;
  - `c` caja (incluye tetrapak);
  - `f` flexible (bolsa, sobre, doypack, sachet, pouch);
  - `r` rígido (botella, frasco, pote, tarro, galonera, vaso, bidón);
  - `o` otro (bandeja, tubo, blíster);
  - `-` no lo dice. "Envase" y "Empaque" no dicen cuál es.
- **combo:** `s` si junta productos distintos ("Shampoo + Acondicionador", "Tabla de piqueo + Vino"); `n` si no.
