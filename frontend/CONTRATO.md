# Contrato entre apariencia y lógica del frontend

El frontend está separado en dos capas para que el diseño se pueda rehacer sin romper el funcionamiento.

| Archivo | Capa | ¿Se puede cambiar libremente? |
|---|---|---|
| `index.html` | Estructura del tablero | Sí, respetando los **id** de abajo |
| `app.css`, `comun.css` | Estilos | Sí, todo |
| `vistas.js` | Plantillas HTML de cada pieza | Sí, respetando los **ganchos** de abajo |
| `app.js` | Lógica del tablero (API, reglas, estado) | No: es la lógica |
| `comun.js` | Lógica compartida (API, catálogo, selector de producto) | No: es la lógica |
| `pruebas.html` (modo demo, en `/demo`) | Para recorrer la app cambiando fecha e IA | Sí; lo puede usar el jurado |
| `revision.html` | Herramienta del equipo (medir la lectura de fechas) | Baja prioridad de diseño |
| `entrar.html` (`/entrar`) | Pantalla de clave (solo si el local define `ALTIRO_CLAVE`) | Sí; mantener `#formEntrar`, `#clave`, `#estado`, `#entrar` |

Orden de carga en cada página: `comun.js` → `vistas.js` → `app.js`.

## 1. Id que usa la lógica (index.html)

Se pueden mover, envolver en otros elementos o restilizar. **No renombrar ni borrar.**

| Pestaña | Id | Qué es |
|---|---|---|
| Navegación | `nav a[data-vista]`, `section[data-vista]` | Pestañas por `#hoy`, `#cargar`, `#resultados`, `#catalogo`. La pestaña activa recibe la clase `activa` |
| Hoy | `#vista-hoy` | Contenedor: la lógica escucha los clics aquí |
| Hoy | `#bienvenida` | Primera vez: los 4 pasos para dejar la app lista (`Vistas.bienvenida`); `hidden` cuando se oculta |
| Hoy | `#estado` | Estado de la tienda de un vistazo (`Vistas.estadoTienda`: barra por situación + frase) |
| Hoy | `#semana` | Gráfico "Lo que vence esta semana" (`Vistas.semana`); tocar un día llena `.js-dia-detalle` |
| Hoy | `#guiaResumen`, `#guia` | **La guía del día**: cuántas tareas quedan y la tarea actual, una a la vez (ver 2.g) |
| Hoy | `#lista`, `#listaTitulo` | Las mismas tareas en lista, plegadas |
| Hoy | `#retirar` | (dentro de `#lista`) Lotes vencidos; se oculta con `hidden` si no hay |
| Hoy | `#lotes` | (dentro de `#lista`) Lotes en riesgo (rojo y amarillo) |
| Hoy | `#inventario`, `#inventarioTitulo`, `#inventarioTabla` | Todo lo que hay en la tienda |
| Resultados | `#enJuego` | Medidor: qué parte de la pérdida posible evitan las acciones (`Vistas.enJuego`) |
| Resultados | `#resHeroe`, `#resGrafico`, `#resGraficoCat` | Cifra principal, gráfico de lo botado por día y barras por categoría (las tablas `#resSerie` y `#resCategorias` quedan en "Ver como tabla") |
| Resultados | `#kpis` | Lo que está en juego hoy: pérdida estimada y cuánto evitan las acciones (lo llena `Vistas.kpis`) |
| Cargar | `.modos [data-modo]` (`recibir` / `vender`), `#modoRecibir`, `#modoVender` | Pestaña "Recibir y vender": la lógica muestra un modo con `hidden` y marca su botón con `aria-selected` |
| Cargar (vender) | `#ventaCaja`, `#ventaCajaSelector`, `#ventaCajaUnidades`, `#ventaCajaGuardar` | Venta: producto por foto del código o por nombre (selector de `comun.js`) y unidades |
| Cargar (vender) | `#ventaCajaEstado`, `#ventasHoy` | Resultado de la venta (`Vistas.ventaRegistrada`) y ventas de hoy (`Vistas.ventasHoy`); botones `data-accion="deshacer-venta"` con `data-id` y `data-registrado` |
| Cargar | `#paso1`, `#paso2`, `#paso3` | Pasos; reciben la clase `listo` al completarse |
| Cargar | `#selector` | Selector de producto (lo arma `comun.js`) |
| Cargar | `#fotoFecha` (input file), `#fechaInicio`, `#aMano`, `#fechaLectura`, `#fechaCampo`, `#fechaAvisos`, `#fechaEtiqueta`, `#fechaFinal` (input date), `#otraFoto` | Paso de la fecha |
| Cargar | `#cantidad` (input number) | Unidades |
| Cargar | `#falta`, `#btnCrear` | "Falta: …" y botón Crear lote |
| Cargar | `#resultadoCarga` | Confirmación del lote creado |
| Resultados | `#resDias` (select: 7 o 28 días) | Período; al cambiarlo se recalcula |
| Resultados | `#resKpis`, `#resSerie`, `#resCategorias`, `#resRetiros`, `#resNotas` | Totales, merma por día, por categoría, lotes retirados y notas sobre qué es medido y qué es estimado |
| Catálogo | `#localNombre`, `#localGuardar`, `#localEstado` | Nombre del local (sale en carteles y mensajes) |
| Catálogo | `#catResumen`, `#catBuscar`, `#catTabla`, `#archivoCatalogo` (input file), `#importacion` | Catálogo e importación |
| Catálogo | `#ventas`, `#ventasEstado` | Tarjeta "Ventas del local" y qué ventas tiene el motor (`Vistas.ventasEstado`) |
| Catálogo | `#archivoVentas` (input file), `#importacionVentas` | Planilla de la caja: vista previa (`Vistas.vistaPreviaVentas`) con `data-accion="importar-ventas"` y `"cancelar-ventas"` |
| Catálogo | `#ventaSelector`, `#ventaUnidades`, `#ventaFecha`, `#ventaGuardar`, `#ventaEstado` | Venta anotada a mano (dentro de `details.venta-manual`) |

Reglas de estado que la lógica controla (el diseño debe mostrarlas, no reemplazarlas):
- `hidden` se usa para mostrar y ocultar: `comun.css` tiene `[hidden]{display:none!important}`. **No quitarla.**
- `#btnCrear` está `disabled` hasta que hay producto, fecha y unidades; `#falta` dice qué falta.
- `#fechaFinal.pendiente`: hay que escribir la fecha mirando el envase (la IA dudó). Debe verse claramente.

## 2. Ganchos dentro de las plantillas (vistas.js)

Las plantillas pueden cambiar todo su HTML, pero deben conservar:

**a) Los `data-*` que identifican de qué se trata:**
- `data-lote="..."` en el elemento que envuelve cada lote (tarjeta o fila).
- `data-tipo="..."` en cada acción sugerida (clase `acc`) y `data-decision="aprobada|descartada"` en sus botones.
- `data-id="..."` en cada opción del selector de producto.

**b) Los `data-accion="..."` de cada botón (qué hace al tocarlo):**

| data-accion | Dónde | Qué hace |
|---|---|---|
| `contar` | lote en riesgo y fila de inventario | Abre el formulario "Quedan…" |
| `guardar-conteo`, `cancelar-conteo` | formulario de conteo | Guarda o cierra el conteo |
| `retirar`, `ya-no-quedaban` | lote vencido | Cierra el lote (retirado con merma / agotado) |
| `ampliar` | foto de la fecha | Abre la foto en grande |
| `otro-lote` | lote creado | Limpia para cargar otro |
| `saltar` | tarea de la guía | La deja para más tarde (pasa al final) |
| `revisado` | tarea sin acción sugerida | La marca como lista |
| `siguiente-tarea` | pantalla "Ahora haz esto" | Pasa a la tarea siguiente |
| `retomar` | final de la guía | Vuelve a mostrar las tareas dejadas para más tarde |
| `cerrar-bienvenida` | bienvenida | La oculta (queda oculta en ese navegador) |
| `ver-dia` (con `data-id` = fecha) | columna del gráfico semanal | Muestra los productos que vencen ese día |
| `importar`, `cancelar-importar` | vista previa del catálogo | Confirma o cancela |
| `importar-ventas`, `cancelar-ventas` | vista previa de la planilla de ventas | Guarda las ventas o cancela |
| `elegir-producto`, `cambiar-producto`, `agregar-producto` | selector de producto | Elige, cambia o agrega |

**c) Las clases `js-*`** (son ganchos de la lógica, no de estilo; se les puede agregar cualquier otra clase):

| Clase | Dónde | Qué es |
|---|---|---|
| `js-salida` | dentro de cada lote | Donde aparecen mensajes, el cartel y el WhatsApp |
| `js-conteo` | dentro de cada lote | Donde se abre el formulario "Quedan…" |
| `js-cantidad` | formulario de conteo | Input con las unidades contadas |
| `js-botadas`, `js-donadas` | lote vencido | Inputs de merma real (lo botado y, si el comercio donó por su cuenta, lo donado) |
| `js-elegido`, `js-buscar`, `js-estado`, `js-q`, `js-opciones`, `js-nuevo`, `js-foto-codigo`, `js-n-nombre`, `js-n-cat`, `js-n-cod` | selector de producto | Partes del selector |

**d) Cartel imprimible:** `cartel.html` (servido en `/cartel?lote=…&tipo=descuento|pack`) busca la decisión aprobada y
la dibuja con `Vistas.cartelImprimible`. Su diseño (tamaños, colores, logo) es libre; debe seguir mostrando el precio
de antes, el de hoy y el % real, que vienen calculados. Los enlaces de WhatsApp se arman con `enlaceWhatsApp()`
(comun.js): abren WhatsApp con el texto listo y la persona elige a quién enviarlo.

**e) Datos para gráficos:** `GET /api/resultados?hoy=AAAA-MM-DD&dias=28` trae `serie` (un elemento por día:
`botadas`, `donadas`, `costo_botado`, `acciones_aprobadas`) y `por_categoria`. Se muestran como gráficos
(`Vistas.resGraficoDias`, `Vistas.resGraficoCategorias`) y como tablas plegadas (`Vistas.resSerie`, `Vistas.resCategorias`).
Regla de honestidad: lo **medido** (merma real) y lo **estimado** (lo que evitarían las acciones, con su supuesto
en `resumen.supuesto` de `/api/riesgo`) deben verse distintos. No quitar la palabra "estimado" ni el supuesto.

**f) Seguridad:** todo texto que viene de datos, del catálogo o de la IA pasa por `esc()`. Nunca insertarlo sin `esc()`.
El servidor envía una política de contenido (CSP): scripts, estilos, imágenes y fuentes solo desde la propia app.
Si el diseño necesita una fuente o imagen externa (ej. Google Fonts), hay que guardarla en `frontend/` o pedir
que se agregue ese dominio a `CSP` en `backend/app/seguridad.py`; si no, el navegador la bloquea.
Con clave activada, las páginas sin sesión redirigen a `/entrar`; `entrar.html` solo puede cargar `comun.css`,
`comun.js` y `vistas.js` (lo demás exige sesión).

**h) Gráficos:** son HTML simple (sin librerías, por la política de contenido). Los colores de datos están en
`app.css` (`--s-vende`, `--s-salva`, `--s-bota`) y se validaron para daltonismo: si se cambian, hay que volver a
validarlos. Reglas: un gráfico responde una pregunta; el color nunca va solo (siempre leyenda o texto); todo lo
que muestra un gráfico también está en texto o en una tabla; `data-tip` es el texto del globo al pasar el dedo.

**g) La guía del día** (`#guia`): muestra **una** tarea a la vez, en este orden: retirar lo vencido y después
decidir qué hacer con lo que está en riesgo. La lógica (`app.js`) decide cuál toca y qué pantalla va:
`Vistas.guiaAvance` (Tarea X de N), `Vistas.tareaRetirar`, `Vistas.tareaDecidir` (con `Vistas.recomendacion`: una sola
opción recomendada, de clase `acc recomendada`; las demás en `details.otras`), `Vistas.siguientePaso` ("Ahora haz
esto" después de aprobar) y `Vistas.guiaFin`. El diseño de cada una es libre, pero cada pantalla debe tener **un solo
botón principal** y decir siempre qué viene después: es lo que hace que la app se entienda sin explicación.

**i) Historial de ejemplo:** si `resultados.historial_ejemplo` es verdadero, `Vistas.resHeroe` antepone un aviso
"Historial de ejemplo (sintético)". El diseño puede cambiar su forma, **no quitarlo**: sin él, las cifras de la demo
se leerían como resultados medidos.

**j) Recorrido guiado** (`recorrido.js`, solo se ofrece en modo demo; lo abre `#btnRecorrido`, arriba a la derecha,
que app.js muestra solo en modo demo): 18 pasos en capítulos (Introducción, Hoy,
Recibir y vender, Resultados, Mi local, Listo). `Vistas.recorrido` arma la tarjeta, con botones
`data-recorrido="atras" | "siguiente" | "salir"`; también se avanza deslizándola. Lo iluminado se elige con estos
selectores: `#guiaResumen`, `#guia .tarea-info`, `#guia .fichas`, `#guia .base`, `#guia .base .btn-principal`,
`#estado`, `#semana`, `#paso1`, `#paso2`, `#ventaCaja`, `#resHeroe`, `.card:has(#enJuego)`,
`.card:has(#resGraficoCat)`, `#ventas` y `.card:has(#catTabla)`. Si se renombran, el paso se muestra al centro sin
iluminar nada. Estilos en `app.css` (`.recorrido-foco`, `.recorrido-globo`, `.rc-*`).

## 3. Cómo comprobar que el rediseño no rompió nada

1. `cd backend && pytest -q` (prueba la API y las reglas).
2. Abrir `http://localhost:8000/demo` y recorrer los **casos**: cada caso dice qué debería pasar.
   Con la IA **simulada** no se gasta cuota y sirve cualquier foto.

## 4. Marca

- Los colores de la marca se definen **solo** en `comun.css` (`:root`): `--marca` (#037248, botón principal,
  pestaña activa, progreso), `--marca-hover`, `--marca-profundo` (#0A3A2A, panel de la decisión, menú y globos) y
  `--marca-acento` (#79CB58). Fondo, cabecera y tarjetas en blanco neutro (#FFFFFF); líneas en gris neutro (#E5E5E5).
  Sin tonos crema ni beige.
- Rojo, ámbar y verde de estado (`--rojo`, `--amarillo`, `--verde` y sus fondos) indican urgencia: no se cambian por marca.
- La pegatina de oferta es amarilla (`--pegatina`) y su letra se mide con `--peg`, para no cruzar el punteado.
- El logo es `/static/marca/logo.svg`, sin deformar, a 32 px de alto y con `alt="AlTiro"`. En `/entrar` va incrustado,
  porque esa página se abre sin sesión.
- Portada (`#portada`; `#portadaEntrar` = el logo y `#portadaBoton` = «Entrar», los dos entran), con su lógica en
  `portada.js`, que va justo después de ella, y sus estilos en `portada.css`. Se muestra una vez por sesión del
  navegador y no con `?recorrido=1`. Al entrar, el logo vuela a la cabecera. La letra redondeada (Nunito, SIL OFL)
  está en `fuentes/` y se usa solo en la portada.
- En PC (≥ 1024 px) el panel de la decisión va plegado abajo a la derecha: `#panelAsa` lo abre y lo cierra.
- En celular, «Te recomiendo» se puede bajar: `.base-asa` (`data-accion="plegar-base"`) o deslizar hacia abajo pone
  `body.base-plegada` y deja solo `.rec-corto`; tocarla o deslizar hacia arriba la sube. Se recuerda en la sesión.
- Resultados: los gráficos crecen y las cifras grandes cuentan hasta su valor cuando aparecen en pantalla (app.js,
  `animarAlVer`). Las columnas y barras llevan `--i` (su orden) para la cascada. Sin movimiento si el sistema lo pide.
- Escáner en vivo (`escaner.js`, estilos al final de `comun.css`): el botón «Escanear código de barras» del selector
  (`.js-escanear`) abre la cámara y reconoce el código solo; «Tomar foto» usa el camino de siempre
  (`/api/codigo-barras` con foto). El código leído en vivo se busca con `GET /api/codigo-barras/{codigo}`.
  Lector: el del navegador o zxing en WebAssembly (`lector/`, MIT). Sin https o sin permiso, el botón saca una foto.
