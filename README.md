# AlTiro · perecibles que se venden a tiempo
Primer Hackathon del Comercio 2026 · Desafío **D07 Perecibles que no esperan**
Equipo: Martín Sáez · Pablo Martínez · Felipe Oregón · Benjamín Velásquez

Copiloto anti-merma para minimarkets. Cada mañana indica qué lotes no se alcanzarán a vender antes de vencer y sugiere qué hacer (descuento mínimo, pack, aviso a suscritos o donación). El encargado aprueba con un toque y recibe el cartel y el mensaje de WhatsApp listos.

## Correr en local
```bash
cd backend
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python data/generar_datos.py --hoy 2026-12-04       # datos sintéticos
python -m app.riesgo --hoy 2026-12-04               # motor en la terminal
pytest -q
uvicorn app.main:app --reload                       # http://localhost:8000  (docs en /docs)
```
IA real: `LLM_PROVIDER=anthropic` + `ANTHROPIC_API_KEY`, o `LLM_PROVIDER=bedrock` + credenciales AWS + `LLM_MODEL=<model id de Bedrock>`. Gratis: `LLM_PROVIDER=gemini` + `GEMINI_API_KEY` + `LLM_MODEL`, o `LLM_PROVIDER=groq` + `GROQ_API_KEY`. Sin variables corre en modo `mock` (plantillas), útil como respaldo en la demo.

**Probar desde el celular** (misma red wifi que el computador): `uvicorn app.main:app --host 0.0.0.0` y abrir `http://<IP-del-computador>:8000` en el celular. El botón de foto abre la cámara.

### Cuota gratuita de Gemini
La IA solo se usa para leer fotos de etiquetas (el tablero y el motor no gastan cuota). Fotos repetidas se responden desde caché, hay un tope propio `LLM_MAX_DIARIO` (400 por defecto) y los archivos que no son fotos o pesan más de 8 MB se rechazan antes de llamar a la IA. `GET /api/uso-ia` muestra cuántas llamadas van. Usen un proyecto de Google para desarrollo y otro para la versión que prueba el jurado, así sus pruebas no consumen la cuota de la evaluación. `LLM_REDACCION=ia` activa la redacción con IA (gasta cuota).

Si la IA falla, la app reintenta sola ante caídas pasajeras y, si aun así no puede, responde `ok: false` con un mensaje claro. **Nunca devuelve una fecha inventada.**

## Cargar un lote: la IA lee la fecha, la persona identifica el producto
1. **Foto de la fecha de vencimiento.** La IA empieza a leerla de inmediato (4 a 9 s en nuestras pruebas).
2. **Producto, mientras la IA lee:**
   - foto del **código de barras**: un lector local lo decodifica en menos de 1 s, sin IA ni costo. Si la foto está borrosa, la IA lee los dígitos y se aceptan solo si el dígito verificador cuadra;
   - o **búsqueda por nombre** en el catálogo (los usados recientemente aparecen primero);
   - o **producto nuevo**. Si el código no está en el catálogo, se sugiere el nombre desde [Open Food Facts](https://world.openfoodfacts.org) (base abierta; su cobertura de productos chilenos es parcial).
3. **Revisión de la fecha según el producto elegido:** fecha ya pasada, más lejana de lo normal para su vida útil, elaboración posterior al vencimiento, etiqueta en inglés con día y mes que podrían estar invertidos, o confianza no alta. Si la etiqueta solo trae mes y año, se usa el último día del mes (la IA no inventa el día).
   - **Sin alertas:** la fecha viene escrita y la persona la compara con el envase.
   - **Con alertas:** la fecha viene **vacía** y la persona la escribe. Así se evita confirmar por costumbre.
4. Al confirmar se crea el lote, que entra al análisis de riesgo. Si la IA no pudo leer la foto, la fecha se escribe a mano.

Cada confirmación guarda **por separado** lo que leyó la IA y lo que confirmó la persona. Con eso la precisión se mide sola, en uso real: `GET /api/metricas-lectura` (total, por confianza y errores de la IA que no venían marcados) y `GET /api/lecturas.csv` (planilla).

**Revisión en lote** (`/revision`): para medir con muchas fotos a la vez. La IA lee 3 fotos en paralelo y cada resultado aparece apenas está listo; el equipo confirma o corrige la fecha viendo la imagen. Opcionalmente se alteran 3 fechas a propósito para comprobar que la revisión se hace con atención; se revelan al final junto con el resultado.

## Catálogo del local
Cada comercio sube su lista como la tenga: Excel (`.xlsx`, `.xls`, `.ods`) o CSV, con cualquier separador y codificación. La app reconoce las columnas por su nombre (producto/descripción, código/EAN, precio, costo, categoría/familia, vida útil) y muestra una vista previa antes de importar. **Solo el nombre es obligatorio:** si falta la categoría, se deduce del nombre; si falta la vida útil, se usa un valor típico por categoría que el local puede ajustar.

Los productos sin precio, costo o historial de ventas se evalúan solo por cercanía del vencimiento: sin datos no se estiman ventas ni se inventan descuentos.

Ejemplo: [`backend/data/ejemplos/catalogo_almacen_ejemplo.xlsx`](backend/data/ejemplos/catalogo_almacen_ejemplo.xlsx), con 26 productos reales fotografiados por el equipo (sin precios).

### Costo de la IA
Medido con una foto real: 1.454 tokens de entrada y 156 de salida, es decir, **unos US$0,0008 por foto** con Gemini 3.5 Flash-Lite en plan pagado (menos de 1 peso chileno). Un almacén que recibe 50 lotes al día gastaría del orden de $1.200 al mes, menos que un solo producto botado. El plan gratuito (unas 500 lecturas diarias) alcanza para un local. El costo real es el tiempo de la persona, por eso el flujo apunta a confirmar cada lote en segundos.

## Panel de pruebas
En `http://localhost:8000/pruebas` se prueba la app con control, sin editar archivos:
- **Fecha de prueba:** toda la app calcula como si hoy fuera esa fecha (los datos de demostración están armados para el 4 de diciembre de 2026).
- **IA real o simulada:** la simulada no lee la foto ni gasta cuota; responde según un escenario (fecha clara, vencida, absurda, solo mes y año, elaboración confundida, confianza baja, sin fecha, IA caída). Las lecturas simuladas no cuentan en la precisión medida.
- **Volver a cero:** borra lotes cargados, lecturas, decisiones o el catálogo importado. Los datos base de la demo no se tocan.
- **Guion de pruebas:** 15 casos con pasos y resultado esperado; "Preparar y abrir" deja la fecha y la IA listas para cada caso.

Mientras se prueba, una franja arriba de cada pantalla indica la fecha y el modo de la IA. En un local real se apaga con `MODO_PRUEBAS=0`.

## Estructura
```
backend/
  data/generar_datos.py   productos, 8 semanas de ventas, lotes con vencimiento, clientes opt-in (todo sintético)
  data/ejemplos/          catálogo de ejemplo en Excel
  app/riesgo.py           pronóstico por día de semana + FIFO por lote + escalera de descuentos con piso
  app/llm.py              visión (foto -> fecha de vencimiento, dígitos de código de barras) y redacción con control de precios
  app/catalogo.py         catálogo del local: importación desde Excel/CSV, búsqueda, productos nuevos, vida útil por categoría
  app/barras.py           código de barras: lector local, respaldo con IA validado, sugerencia desde Open Food Facts
  app/lecturas.py         alertas de fecha, confirmación humana, lotes desde foto y métricas de precisión
  app/pruebas.py          panel de pruebas: IA simulada por escenario y vuelta a cero
  app/main.py             API FastAPI (documentación interactiva en /docs)
  tests/                  precios, IA (reintentos, sin fechas inventadas), catálogo, código de barras, confirmación
frontend/index.html       tablero + carga de lote (vanilla JS), servido en /
frontend/revision.html    revisión en lote de lecturas, servida en /revision
frontend/pruebas.html     panel de pruebas con guion de casos, servido en /pruebas
```

## Cómo decide el motor (explicable al encargado)
1. Venta esperada por producto = promedio del mismo día de la semana en las últimas 4 semanas.
2. Los lotes se venden en orden de vencimiento (FIFO). Lo que no alcanza a salir antes de vencer = unidades en riesgo.
3. Descuento: se prueba 10 %, 20 %... y se elige el **menor** que vende el lote, sin bajar del piso (costo; el último día, 60 % del costo). El precio se redondea **hacia abajo** a uno terminado en 90, así que el descuento real nunca es menor al anunciado; el cartel muestra el porcentaje real.
4. Si ni así alcanza: pack con producto complementario, aviso a clientes suscritos a esa categoría y, a 1 día, donación.

**Supuestos a calibrar en piloto:** elasticidad por categoría (`CONFIG["elasticidad"]`). Simplificaciones conocidas: no modela canibalización entre lotes del mismo producto ni feriados/clima.

## Reparto propuesto
| Persona | Foco | Entregable para el jueves |
|---|---|---|
| Martín | Producto, entrevistas, ficha y pitch | 3 entrevistas a minimarkets, ficha v1 |
| Pablo | Motor de riesgo y datos | Feriados/clima, canibalización simple, métrica "$ rescatado" histórica |
| Felipe | IA (visión + redacción) | Flujo foto → lote con confirmación, probado con 20 fotos de etiquetas reales (sin datos personales) |
| Benjamín | Frontend móvil + deploy | Tablero pulido para celular, pantalla "cargar con foto", deploy público para el piloto |

## Ética y datos
Solo datos sintéticos. Clientes con código, sin datos personales. Precios solo bajan y nunca bajo el piso. Toda acción requiere aprobación humana y queda registrada. La IA no puede introducir precios distintos a los aprobados (se valida y se reemplaza por plantilla). Avisos solo a clientes con opt-in, con opción BAJA. Ninguna fecha leída por la IA se guarda sin confirmación humana, y las lecturas dudosas obligan a escribir la fecha. En el plan gratuito de Gemini, Google puede usar lo enviado para mejorar sus productos: por eso solo se envían fotos de productos, sin personas ni datos personales.
