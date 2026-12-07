# AlTiro · perecibles que se venden a tiempo
Primer Hackathon del Comercio 2026 · Desafío **D07 Perecibles que no esperan**
Equipo: Martín Sáez · Pablo Martínez · Felipe Oregón · Benjamín Velásquez

Un minimarket bota lácteos, pan, carnes y verduras porque se da cuenta tarde de que no alcanzará a venderlos. **AlTiro** le dice cada mañana qué lotes no se venderán antes de vencer y cuál es el descuento **mínimo** para venderlos a tiempo, sin bajar del costo. El encargado aprueba con un toque y queda listo el cartel para imprimir y el WhatsApp para sus clientes suscritos.

<img src="captura_tablero.png" alt="Tablero de AlTiro: resumen del día y lotes en riesgo con su acción sugerida" width="380">

## Cómo se usa
La app guía paso a paso: cada pantalla muestra una sola cosa por hacer y dice qué viene después.
1. **La primera vez**, una bienvenida con 4 pasos: el nombre del local, la lista de productos, las ventas y el primer producto registrado.
2. **Recibir y vender**, una pestaña con dos modos:
   - **Llegó mercadería:** el producto (código de barras o búsqueda), una foto de la fecha de vencimiento (la lee la IA) y las unidades.
   - **Registrar venta:** el producto se elige con una foto del código de barras (cámara del celular) o buscándolo por nombre. Cada venta baja el stock al tiro, del lote que vence primero (FIFO), y se puede deshacer. Abajo, lo vendido hoy.
3. **Hoy**, cada mañana, las tareas del día **una a la vez** ("Tarea 2 de 7", con barra de avance):
   - **Primero, lo vencido:** sacarlo de la góndola y anotar cuánto se botó. Nunca se ofrece con descuento.
   - **Después, lo que está en riesgo:** qué pasa ("quedan unas 49, se venden unas 9 al día, vence mañana") y **una** recomendación: descuento, pack con un producto complementario o aviso a clientes suscritos. Las otras opciones quedan a un toque.
   - **Al aprobar**, los pasos concretos: imprimir el cartel, cobrar el precio nuevo y, si se quiere, enviar el WhatsApp. Nada se envía ni cambia de precio solo.
   - Cada tarea se puede dejar para más tarde. Al terminar: "Listo por hoy" y qué sigue.
4. **Resultados:** lo que está en juego hoy y lo que de verdad se botó (a costo), por día y por categoría, las acciones aprobadas y cuánto toma registrar un producto.

## Cómo decide el motor
Es deliberadamente simple, para que el encargado entienda cada sugerencia:
1. **Venta esperada:** promedio del mismo día de la semana en las últimas 4 semanas.
2. **Stock por lote:** la cantidad de ingreso menos la venta de cada día, repartida en orden de vencimiento (FIFO: el que vence antes se vende primero). Las ventas de hoy registradas en «Recibir y vender» se restan al momento. Un conteo reemplaza la estimación.
3. **Riesgo:** lo que no alcanza a venderse antes de vencer.
4. **Descuento:** se prueba 10 %, 20 %… y se elige el **menor** que vende el lote, sin bajar del costo (el último día, hasta el 60 % del costo). El precio se redondea **hacia abajo** a uno terminado en 90, y el cartel muestra el porcentaje real.
5. **Solo si conviene:** un descuento se sugiere si deja más plata que no hacer nada. La cuenta descuenta lo que se deja de cobrar a las unidades que igual se habrían vendido a precio normal; rebajar 20 unidades para salvar 2 no conviene, y el motor no lo propone.
6. Si el descuento no alcanza: pack con un producto complementario y aviso a los clientes suscritos a esa categoría. Lo que igual sobre al vencer se retira, y el comercio decide qué hacer con eso.

**Productos sin historial** (recién importados, sin precio o sin ventas): no se inventan ventas ni descuentos; se avisa por cercanía del vencimiento según su vida útil (un yogur se marca antes que una conserva).

**Cifras sin inflar.** El tablero muestra a costo lo que se perdería sin hacer nada y cuánto de eso evitan los descuentos sugeridos, junto con el supuesto con que se calcula: cuánto sube la venta por cada 1 % de descuento, por categoría (`CONFIG["elasticidad"]` en `riesgo.py`), aún sin medir en un local real.

## La IA solo lee; la persona confirma
La IA (Gemini 3.5 Flash-Lite) lee la fecha de vencimiento de la foto. No decide precios ni redacta mensajes: esos salen de plantillas con el precio aprobado.
- Al elegir el producto, la fecha se revisa contra su vida útil: ya vencida, demasiado lejana, fecha de elaboración confundida con la de vencimiento, día y mes posiblemente invertidos, o lectura poco segura.
- **Sin alertas,** la fecha viene escrita para compararla con el envase. **Con alertas,** viene **vacía** y la persona la escribe; así no se confirma por costumbre.
- Si la etiqueta solo trae mes y año, se usa el último día del mes. **Nunca se guarda una fecha inventada:** si la IA no puede leer, se escribe a mano.
- El código de barras lo lee un lector local, en menos de 1 s y sin IA. Si la foto está borrosa, la IA lee los dígitos y solo se aceptan si el dígito verificador cuadra.

**Precisión medida.** Cada confirmación guarda por separado lo que leyó la IA y lo que confirmó la persona, así que la precisión se mide sola en uso real (`GET /api/metricas-lectura`). En 20 fotos del conjunto público ExpDate, la lectura acertó 20 de 20 (la versión anterior del prompt, 16). Para medir con muchas fotos a la vez está `/revision`, que además inserta fechas alteradas a propósito para comprobar que la revisión se hace con atención.

**Costo.** Medido con una foto real: unos US$0,0008 por lectura en plan pagado (menos de 1 peso chileno). El plan gratuito, de unas 500 lecturas diarias, alcanza para un local.

## Catálogo del local
Se sube la lista que ya tienen, en Excel (`.xlsx`, `.xls`, `.ods`) o CSV, con cualquier separador. La app reconoce las columnas por su nombre y muestra una vista previa antes de importar. Solo el nombre es obligatorio: la categoría se deduce del nombre y la vida útil toma un valor típico por categoría. Si un código de barras no está en la lista, se sugiere el nombre desde [Open Food Facts](https://world.openfoodfacts.org), una base abierta con cobertura parcial de productos chilenos.

Ejemplo: [`backend/data/ejemplos/catalogo_almacen_ejemplo.xlsx`](backend/data/ejemplos/catalogo_almacen_ejemplo.xlsx), con 26 productos reales fotografiados por el equipo.

## Ventas del local
El motor necesita saber cuánto se vende de cada producto cada día. En **Mi local › Ventas del local** hay dos formas:
- **Planilla de la caja** (Excel o CSV), tal como la exporta el punto de venta: una fila por boleta o por día. Se reconocen las columnas de fecha, producto (nombre o código de barras) y cantidad; las fechas pueden venir como `31-12-2026`, `31/12/2026` o `2026-12-31`. Se suman por producto y día y se muestra una vista previa (qué columnas se reconocieron, cuántos días y productos, qué productos no están en la lista) antes de guardar. Volver a subir la misma planilla no duplica: para un mismo día y producto manda la última.
- **A mano**, para quien no tiene caja con exportación: "hoy vendí 12 de este producto".

Ejemplo: [`backend/data/ejemplos/ventas_caja_ejemplo.csv`](backend/data/ejemplos/ventas_caja_ejemplo.csv), 4 semanas de boletas del minimarket de la demo.

## Probarlo
```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                 # y pegar la clave de Gemini (GEMINI_API_KEY)
pytest -q                                            # pruebas automáticas
uvicorn app.main:app                                 # http://localhost:8000
```
Sin clave, la app funciona igual y la lectura de fotos responde con un ejemplo. Para usarla desde el celular, en la misma red wifi: `uvicorn app.main:app --host 0.0.0.0` y abrir `http://<IP-del-computador>:8000`; el botón de foto abre la cámara.

**Modo demo** (`/demo`): el minimarket de la demo es sintético (productos, 8 semanas de ventas y lotes) y todo se calcula con la fecha real del momento: las fechas de sus ventas y lotes se corren solas para quedar al día de hoy (los CSV están generados para el 4 de diciembre de 2026 y la app los desplaza al cargarlos). En el modo demo se puede:
- usar la IA real o una simulada que no gasta cuota y responde según un escenario (fecha clara, vencida, solo mes y año, elaboración confundida, sin fecha, IA caída…);
- volver a cero;
- recorrer 19 casos, cada uno con lo que debería pasar;
- abrir el **recorrido guiado** de 3 minutos (botón «Recorrido guiado» arriba a la derecha y en `/demo`), que explica para qué sirve AlTiro e ilumina una parte de cada pantalla con una explicación corta, para mostrar AlTiro a quien no lo conoce.

**Historial de ejemplo.** Para que «Resultados» no se vea vacío en la demo, el modo demo carga 4 semanas **sintéticas** de lotes retirados, acciones aprobadas y tiempos de carga. No simula ninguna mejora a propósito: no hay tendencia, porque eso sería inventar un resultado. La pantalla lo avisa en un recuadro y se quita desde `/demo`. En un local real (`MODO_PRUEBAS=0`) no se carga, y tampoco se usan los productos, ventas ni lotes de la demo: el local parte vacío con sus propios datos.

Una franja arriba de cada pantalla indica la fecha y el modo de la IA. En un local real se apaga con `MODO_PRUEBAS=0`.

## Robustez
- **Cuota de la IA:** fotos repetidas se responden desde caché, hay un tope propio (`LLM_MAX_DIARIO`, 400 por defecto) y los archivos que no son fotos o pesan más de 8 MB se rechazan antes de llamar a la IA. El tablero no gasta cuota.
- **Si la IA falla:** reintenta sola ante caídas pasajeras y ante el límite por minuto del plan gratis, esperando lo que indica Gemini (tope de 40 s). Si se acabó la cuota del día, no reintenta y lo dice.
- **Nada se pierde al reiniciar:** lotes, lecturas pendientes, conteos, cierres y decisiones quedan en disco. Confirmar dos veces la misma foto no crea dos lotes.
- **Archivos a prueba de cortes:** si se corta la luz a mitad de una escritura, la línea dañada se ignora y el tablero sigue funcionando; los archivos que se reescriben completos nunca quedan a medias.
- **Pruebas automáticas** (`pytest`, 160 casos) en cada subida a GitHub, con Python 3.10 y 3.12.

## Seguridad
La app se atacó a propósito (de forma local) y cada ataque que funcionó quedó corregido y con una prueba automática que lo repite (`tests/test_seguridad.py`):

| Ataque | Defensa |
|---|---|
| Entrar sin permiso y ver costos del negocio | Clave del local (`ALTIRO_CLAVE`), sesión firmada de 12 h (HttpOnly, SameSite=Strict). Cambiar la clave cierra todas las sesiones |
| Adivinar la clave | 10 intentos por minuto por dirección, 30 fallos en 5 min en total, 1 s de espera por fallo |
| Un sitio ajeno que aprueba o borra datos usando el navegador del encargado (CSRF, CORS) | Sin CORS; lo que modifica datos exige venir de la propia app |
| Una página maliciosa que apunta su dominio a este servidor (DNS rebinding) | Solo se aceptan localhost, direcciones IP y los nombres de `ALTIRO_HOSTS` |
| Avalancha de pedidos y gasto de la cuota de IA | Límite por dirección (fotos: 30/min; resto: 600/min) y análisis en caché mientras no cambien los datos |
| Conexiones lentas que ocupan todos los cupos (slowloris) | 10 s para mandar las cabeceras, 120 s para el cuerpo, máximo 30 conexiones por dirección |
| Envíos gigantes | Se cortan sin leerlos enteros (fotos 9 MB, planillas 6 MB, el resto 64 KB); textos con largo máximo |
| Imagen o Excel "bomba" (pocos KB que ocupan gigas al abrirse) | Se mide antes de abrir: más de 50 millones de píxeles o un Excel que descomprimido pase de 40 MB se rechaza |
| Fecha absurda que cuelga el servidor | La fecha de prueba solo puede estar a ±3 años de hoy; en un local real se usa siempre la fecha de hoy |
| Dos confirmaciones simultáneas de la misma foto | Se procesan de a una: se crea un solo lote |
| Fórmulas en la planilla exportada (`=HYPERLINK(...)`) | Toda celda que empieza con = + - @ se guarda como texto |
| Ver código, claves o detalles internos | Sin acceso fuera de `frontend/`; errores sin detalles; `/docs` solo en modo demo; cabeceras de seguridad (CSP, sin iframes, sin caché de datos) |

**Para un local real** (en `backend/.env`, ver `.env.example`):
```bash
MODO_PRUEBAS=0                 # apaga el modo demo
ALTIRO_CLAVE=una-clave-larga   # obligatoria si se abre a la red
python iniciar.py --red        # servidor endurecido + vigilante que lo reinicia si se cae o se cuelga
```
Para publicarlo en internet: detrás de un proxy con HTTPS (Caddy, nginx o Cloudflare Tunnel) con `ALTIRO_PROXY=1` y el dominio en `ALTIRO_HOSTS`.

**Lo que no cubre:** un ataque distribuido desde miles de direcciones (eso se resuelve en el proxy o en un servicio como Cloudflare), ni quien ya tiene la clave o acceso al computador. La clave viaja cifrada solo si hay HTTPS. Muchos intentos fallidos bloquean el ingreso de cualquiera por 5 minutos (las sesiones abiertas siguen funcionando).

## Ética y datos
- Solo datos sintéticos; los clientes se identifican con un código, sin datos personales.
- Los precios solo bajan y nunca bajo el piso. Toda acción requiere aprobación humana y queda registrada.
- Los avisos van solo a clientes que aceptaron recibirlos, con opción BAJA.
- Ninguna fecha leída por la IA se guarda sin confirmación humana.
- En el plan gratuito de Gemini, Google puede usar lo enviado para mejorar sus productos: por eso solo se envían fotos de productos, sin personas ni datos personales.

## Límites conocidos
- La respuesta de la venta al descuento (elasticidad) es un supuesto por categoría; hay que calibrarla en un piloto.
- No modela feriados, clima ni que dos lotes del mismo producto se quiten venta entre sí.
- Aún no hay línea base: para afirmar cuánto baja la merma hay que registrar un par de semanas antes de usar las sugerencias.

## Estructura
```
backend/app/
  riesgo.py        motor: venta esperada, riesgo por lote, descuento mínimo que conviene, pack y aviso
  inventario.py    stock por lote (venta FIFO, conteos) y cierre de lotes (agotado o retirado)
  decisiones.py    decisiones del encargado, guardadas y mostradas en el tablero
  resultados.py    merma registrada, acciones aprobadas y tiempo de carga
  lecturas.py      alertas de fecha, confirmación humana y precisión medida
  llm.py           IA de visión: fecha de vencimiento y dígitos del código de barras; plantillas de mensajes
  barras.py        código de barras: lector local, respaldo con IA validado, sugerencia de nombre
  catalogo.py      catálogo del local: importación desde Excel o CSV, búsqueda, vida útil por categoría
  local.py         nombre del local (carteles y mensajes)
  ventas.py        ventas del local: planilla de la caja (vista previa) o a mano
  pruebas.py       modo demo: IA simulada por escenario, historial de ejemplo y vuelta a cero
  main.py          API FastAPI (documentación interactiva en /docs, solo en modo demo)
  seguridad.py     barrera: host, mismo origen, límites, clave, tamaños y cabeceras
  servidor.py      uvicorn con defensas contra conexiones lentas o abusivas
  archivos.py      lectura y escritura de datos a prueba de cortes de luz
backend/iniciar.py inicio para un local real, con reinicio automático
backend/data/      datos sintéticos de la demo y catálogo de ejemplo
backend/tests/     pruebas automáticas
frontend/          tablero (index.html), recorrido guiado, cartel imprimible, entrada con clave, modo demo y revisión en lote
                   CONTRATO.md: qué puede cambiar el diseño sin romper la lógica
```
