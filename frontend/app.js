// ============================================================================================================
// LÓGICA del tablero de AlTiro: llamadas a la API, reglas y estado. No arma HTML: eso es de vistas.js.
// Encuentra los elementos por los id de index.html y por los data-accion / js-* de las vistas (ver CONTRATO.md).
// ============================================================================================================

const hoy = diaPrueba;   // fecha de análisis: la real o la fijada en el panel de pruebas
franjaPrueba();

// ================================================== navegación por pestañas
function mostrarVista() {
  const vista = (location.hash || "#hoy").slice(1);
  document.querySelectorAll("main > section[data-vista]").forEach(s => (s.hidden = s.dataset.vista !== vista));
  document.querySelectorAll("nav a").forEach(a => a.classList.toggle("activa", a.dataset.vista === vista));
  moverPildora();
  if (vista === "hoy") { cargarTablero(); pintarBienvenida(); }
  if (vista === "catalogo") { pintarCatalogo(); cargarLocal(); pintarRecetas(); pintarVentas(); }
  if (vista === "resultados") { cargarTablero(); pintarResultados(); }
  if (vista === "cargar" && !$("#modoVender").hidden) pintarVentasHoy();
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", mostrarVista);

// Botón «Recorrido guiado» de arriba: solo en modo demo, como el recorrido
api("/api/uso-ia").then(ia => { if (ia.panel_pruebas) $("#btnRecorrido").hidden = false; }).catch(() => {});
$("#btnRecorrido").addEventListener("click", () => Recorrido.iniciar(0));

// La pastilla verde del menú de abajo: una sola, que se desliza con resorte hasta la pestaña elegida (app.css)
let pildora = null;
function moverPildora() {
  const ic = $("nav a.activa .ic"), nav = $("nav");
  if (!ic || !nav) return;
  const primera = !pildora;
  if (primera) {
    pildora = document.createElement("span");
    pildora.className = "nav-pildora sin-animar";
    pildora.setAttribute("aria-hidden", "true");
    nav.prepend(pildora);
  }
  const n = nav.getBoundingClientRect(), r = ic.getBoundingClientRect();
  pildora.style.width = r.width + "px";
  pildora.style.transform = `translate(${r.left - n.left}px, ${r.top - n.top}px)`;
  if (primera) requestAnimationFrame(() => requestAnimationFrame(() => pildora.classList.remove("sin-animar")));
  else vibrar(6);    // un toque mínimo al cambiar de pestaña, donde el celular lo permite
}
addEventListener("resize", () => {
  if (!pildora) return;
  pildora.classList.add("sin-animar");
  moverPildora();
  requestAnimationFrame(() => pildora.classList.remove("sin-animar"));
});

// ================================================== HOY
// Arriba, la guía: una tarea a la vez (primero retirar lo vencido, después decidir qué hacer con lo que está en
// riesgo), con el siguiente paso siempre a la vista. Abajo, las mismas tareas en lista y el inventario completo.
// lista=false: solo se repinta la guía (para no borrar lo que la persona está viendo en la lista).
async function cargarTablero({ lista = true } = {}) {
  const r = await api(`/api/riesgo?hoy=${hoy()}`);
  LOTES = Object.fromEntries(r.lotes.map(l => [l.lote_id, l]));
  $("#kpis").innerHTML = Vistas.kpis(r.resumen);
  $("#enJuego").innerHTML = Vistas.enJuego(r.resumen);
  const cuenta = { vencido:0, rojo:0, amarillo:0, verde:0 };
  r.lotes.forEach(l => cuenta[l.nivel]++);
  $("#estado").innerHTML = Vistas.estadoTienda(cuenta);
  pintarSemana(r.lotes);
  TAREAS = tareasDelDia(r.lotes);
  pintarGuia();
  if (!lista) return;
  const vencidos = r.lotes.filter(l => l.nivel === "vencido");
  const enRiesgo = r.lotes.filter(l => l.nivel === "rojo" || l.nivel === "amarillo");
  $("#retirar").hidden = !vencidos.length;
  $("#retirar").innerHTML = vencidos.length
    ? Vistas.tituloRetirar(vencidos.length) + vencidos.map(Vistas.loteVencido).join("") : "";
  $("#lotes").innerHTML = enRiesgo.length ? enRiesgo.map(Vistas.loteEnRiesgo).join("") : Vistas.sinRiesgo();
  $("#listaTitulo").textContent = Vistas.tituloLista(vencidos.length + enRiesgo.length);
  $("#inventarioTitulo").textContent = Vistas.tituloInventario(r.lotes.length);
  $("#inventarioTabla").innerHTML = r.lotes.map(Vistas.filaInventario).join("");
}
let LOTES = {}, TAREAS = [];

// Lo que vence en los próximos 7 días: unidades por día (los vencidos no: esos ya son tareas)
let SEMANA = {};
function pintarSemana(lotes) {
  const base = new Date(hoy() + "T12:00"), dias = [];
  SEMANA = {};
  for (let i = 0; i < 7; i++) {
    const f = new Date(base); f.setDate(base.getDate() + i);
    const iso = `${f.getFullYear()}-${String(f.getMonth() + 1).padStart(2, "0")}-${String(f.getDate()).padStart(2, "0")}`;
    const del_dia = lotes.filter(l => l.fecha_vencimiento === iso && l.nivel !== "vencido");
    SEMANA[iso] = del_dia;
    const etiqueta = i === 0 ? "Hoy" : i === 1 ? "Mañana" : f.toLocaleDateString("es-CL", { weekday:"short" }).replace(".", "");
    dias.push({ id:iso, etiqueta, valor:del_dia.reduce((s, l) => s + l.cantidad, 0), destacada:del_dia.some(l => l.nivel === "rojo"),
                tip:`${fechaLarga(iso)}: ${del_dia.length ? del_dia.map(l => l.nombre).slice(0, 4).join(", ") + (del_dia.length > 4 ? "…" : "") : "nada"}` });
  }
  $("#semana").innerHTML = Vistas.semana(dias);
}

// ---------------------------------------------- la guía del día
// El avance se guarda en el navegador por día (así "Tarea 3 de 7" no se pierde al recargar la página).
const Guia = {
  clave: nombre => `altiro_guia_${nombre}_${hoy()}`,
  leer(nombre) {
    try { return new Set(JSON.parse(localStorage.getItem(Guia.clave(nombre)) || "[]")); } catch { return new Set(); }
  },
  guardar(nombre, conjunto) { localStorage.setItem(Guia.clave(nombre), JSON.stringify([...conjunto])); },
  agregar(nombre, id) { const c = Guia.leer(nombre); c.add(id); Guia.guardar(nombre, c); },
  despues: null,   // tras aprobar: { piezas, lote, tipo, dia } para mostrar "Ahora haz esto"
  aviso: "",       // mensaje corto sobre la tarea recién hecha
};

// Tareas pendientes: cada lote vencido (retirarlo) y cada lote en riesgo sin una decisión vigente.
// Un lote en riesgo queda resuelto si se aprobó alguna acción, si se descartaron todas o si se marcó "Listo".
function tareasDelDia(lotes) {
  const revisados = Guia.leer("revisados"), tareas = [];
  for (const l of lotes) {
    if (l.nivel === "vencido") { tareas.push({ tipo:"retirar", lote:l }); continue; }
    if (l.nivel !== "rojo" && l.nivel !== "amarillo") continue;
    const decididas = l.acciones.filter(a => a.decision && a.decision_vigente);
    const resuelta = decididas.some(a => a.decision.decision !== "descartada")
      || (l.acciones.length > 0 && decididas.length === l.acciones.length) || revisados.has(l.lote_id);
    if (!resuelta) tareas.push({ tipo:"decidir", lote:l, descartadas:decididas.length,
                                 opciones:l.acciones.filter(a => !(a.decision && a.decision_vigente)) });
  }
  return tareas;
}

function pintarGuia() {
  const vistas = Guia.leer("vistas");                 // todas las tareas que hubo hoy (para "Tarea X de N")
  TAREAS.forEach(t => vistas.add(t.lote.lote_id));
  Guia.guardar("vistas", vistas);
  const saltadas = Guia.leer("saltadas");
  const activas = TAREAS.filter(t => !saltadas.has(t.lote.lote_id));
  const total = vistas.size, hechas = total - TAREAS.length;
  const minutos = activas.reduce((m, t) => m + (t.tipo === "retirar" ? 2 : 1), 0);
  $("#guiaResumen").innerHTML = Vistas.guiaResumen(activas.length, TAREAS.length - activas.length, minutos, hechas);

  let html = Guia.aviso ? Vistas.mensaje("ok", esc(Guia.aviso)) : "";
  Guia.aviso = "";
  if (Guia.despues) {
    const d = Guia.despues;
    html = Vistas.siguientePaso(d.piezas, d.lote, d.tipo, d.dia);
  } else if (activas.length) {
    const t = activas[0];
    html += Vistas.guiaAvance(hechas + 1, total)
      + (t.tipo === "retirar" ? Vistas.tareaRetirar(t.lote) : Vistas.tareaDecidir(t.lote, t.opciones, t.descartadas));
  } else {
    html += Vistas.guiaFin(hechas, TAREAS.length);
  }
  $("#guia").innerHTML = html;
}

const subirAGuia = () => $("#guia").scrollIntoView({ behavior:"smooth", block:"start" });

// ---------------------------------------------- bienvenida (hasta que la persona la oculte)
async function pintarBienvenida() {
  const caja = $("#bienvenida");
  if (localStorage.getItem("altiro_bienvenida") === "oculta") { caja.hidden = true; return; }
  const [local, , vtas, ia] = await Promise.all([api("/api/local").catch(() => ({})), Catalogo.cargar(true).catch(() => {}),
    api(`/api/ventas/resumen?hoy=${hoy()}`).catch(() => ({})), api("/api/uso-ia").catch(() => ({}))]);
  caja.innerHTML = Vistas.bienvenida({ nombre:local.nombre, productos:Catalogo.lista.length,
                                       ventasDias:vtas.dias || 0, demo:!!ia.panel_pruebas,
                                       primerLote:localStorage.getItem("altiro_primer_lote") === "1" });
  caja.hidden = false;
}

const salida = (cont, html) => { const s = $(".js-salida", cont); if (s) s.innerHTML = html; };

$("#vista-hoy").addEventListener("click", async e => {
  const b = e.target.closest("button[data-decision], button[data-accion]");
  if (!b) return;
  const generales = {
    "ver-dia": () => {
      $(".col.elegida")?.classList.remove("elegida");
      b.classList.add("elegida");
      $(".js-dia-detalle").innerHTML = Vistas.detalleDia(fechaLarga(b.dataset.id), SEMANA[b.dataset.id] || []);
    },
    "siguiente-tarea": async () => { Guia.despues = null; await cargarTablero(); subirAGuia(); },
    "retomar": () => { Guia.guardar("saltadas", new Set()); pintarGuia(); },
    "cerrar-bienvenida": () => { localStorage.setItem("altiro_bienvenida", "oculta"); $("#bienvenida").hidden = true; },
    "plegar-base": () => plegarBase(!document.body.classList.contains("base-plegada"), true),
  };
  if (generales[b.dataset.accion]) return generales[b.dataset.accion]();
  const cont = b.closest("[data-lote]");
  const lote = LOTES[cont?.dataset.lote];
  if (!lote) return;

  if (b.dataset.decision) return decidir(b, cont, lote);
  const acciones = {
    "saltar": () => { Guia.agregar("saltadas", lote.lote_id); Guia.aviso = `${lote.nombre}: lo dejaste para más tarde.`;
                      pintarGuia(); subirAGuia(); },
    "revisado": async () => { Guia.agregar("revisados", lote.lote_id); Guia.aviso = `✔ ${lote.nombre}: listo.`;
                              await cargarTablero(); subirAGuia(); },
    "contar": () => { $(".js-conteo", cont).innerHTML = Vistas.formConteo(lote); $(".js-cantidad", cont).focus(); },
    "cancelar-conteo": () => ($(".js-conteo", cont).innerHTML = ""),
    "guardar-conteo": () => guardarConteo(b, cont, lote),
    "retirar": () => cerrarVencido(b, cont, lote, "retirado"),
    "ya-no-quedaban": () => cerrarVencido(b, cont, lote, "agotado"),
  };
  acciones[b.dataset.accion]?.();
});

// ================================================== recomendación plegable en celular (hoja deslizable)
// "Te recomiendo" va fijo abajo, como las hojas de iPhone: se arrastra con el dedo (sigue al dedo, con resistencia
// al pasarse del tope), y al soltar se acomoda arriba o abajo según cuánto y qué tan rápido se deslizó. Bajada,
// queda una línea con lo esencial; tocarla, tocar el asa o deslizar hacia arriba la sube. Se recuerda en la sesión.
const CURVA_HOJA = "transform .5s cubic-bezier(.32,.72,0,1)";     // la curva de las hojas de iOS
const hojaBase = () => basesVisibles().find(b => b.matches(".recomendada"));
function plegarBase(plegar, animar = false) {
  const b = animar ? hojaBase() : null;
  const antes = b?.getBoundingClientRect().top;
  document.body.classList.toggle("base-plegada", plegar);
  sessionStorage.setItem("altiro_base_plegada", plegar ? "1" : "0");
  sincronizarAsas();
  if (!b || matchMedia("(prefers-reduced-motion: reduce)").matches) { if (b) b.style.transform = ""; return; }
  // FLIP: la hoja parte donde estaba (incluido lo que se arrastró) y se desliza a su nuevo tamaño
  b.style.transition = "none";
  b.style.transform = "";
  const desde = antes - b.getBoundingClientRect().top;
  b.style.transform = `translateY(${desde}px)`;
  b.getBoundingClientRect();                 // fija el punto de partida antes de animar
  b.style.transition = CURVA_HOJA;
  b.style.transform = "";
  b.addEventListener("transitionend", () => (b.style.transition = ""), { once:true });
}
function sincronizarAsas() {   // la base se vuelve a dibujar con cada tarea: su asa dice si está bajada
  const plegar = document.body.classList.contains("base-plegada");
  document.querySelectorAll(".base-asa").forEach(a => {
    a.setAttribute("aria-expanded", String(!plegar));
    a.setAttribute("aria-label", plegar ? "Subir la recomendación" : "Bajar la recomendación");
  });
}
plegarBase(sessionStorage.getItem("altiro_base_plegada") === "1");
$("#vista-hoy").addEventListener("click", e => {
  if (document.body.classList.contains("base-plegada") && e.target.closest(".base.recomendada")
      && !e.target.closest("button")) plegarBase(false, true);
});

// Arrastre con el dedo (Pointer Events + touch-action:none en la hoja, así el navegador no se queda con el gesto)
let arrastre = null, recienArrastrada = false;
$("#vista-hoy").addEventListener("pointerdown", e => {
  const b = e.target.closest(".base.recomendada");
  if (!b || e.pointerType === "mouse" && e.button !== 0 || getComputedStyle(b).position !== "fixed") return;
  arrastre = { b, id:e.pointerId, y0:e.clientY, dy:0, movio:false, puntos:[[e.timeStamp, e.clientY]] };
});
addEventListener("pointermove", e => {
  const a = arrastre;
  if (!a || e.pointerId !== a.id) return;
  const dy = e.clientY - a.y0;
  if (!a.movio) {
    if (Math.abs(dy) < 6) return;          // todavía es un toque: los botones siguen funcionando
    a.movio = true;
    a.b.setPointerCapture?.(a.id);
    a.b.style.transition = "none";
    a.b.classList.add("arrastrando");
  }
  const plegada = document.body.classList.contains("base-plegada");
  // hacia donde puede ir, sigue al dedo; hacia donde no, se resiste cada vez más (como el rebote de iOS)
  const libre = plegada ? Math.min(0, dy) : Math.max(0, dy), pasado = dy - libre;
  const resiste = Math.sign(pasado) * 18 * Math.log1p(Math.abs(pasado) / 18);
  a.dy = plegada ? libre * 0.35 + resiste : libre + resiste;   // plegada, subirla: se asoma y al soltar se abre
  a.b.style.transform = `translateY(${a.dy}px)`;
  a.puntos.push([e.timeStamp, e.clientY]);
  if (a.puntos.length > 6) a.puntos.shift();
});
function soltarHoja(e) {
  const a = arrastre;
  if (!a || e.pointerId !== a.id) return;
  arrastre = null;
  if (!a.movio) return;
  a.b.classList.remove("arrastrando");
  recienArrastrada = true;
  setTimeout(() => (recienArrastrada = false), 350);
  const [t0, y0] = a.puntos[0], vel = (e.clientY - y0) / Math.max(1, e.timeStamp - t0);   // px/ms, + hacia abajo
  const plegada = document.body.classList.contains("base-plegada");
  const bajar = !plegada && e.type === "pointerup" && (a.dy > 70 || vel > 0.45);
  const subir = plegada && e.type === "pointerup" && (a.dy < -24 || vel < -0.35);
  if (bajar || subir) return plegarBase(bajar, true);
  a.b.style.transition = CURVA_HOJA;      // no alcanzó: vuelve a su lugar
  a.b.style.transform = "";
}
addEventListener("pointerup", soltarHoja);
addEventListener("pointercancel", soltarHoja);
// después de arrastrar no cuenta como toque (no abre la hoja ni aprieta un botón)
$("#vista-hoy").addEventListener("click", e => {
  if (recienArrastrada && e.target.closest(".base.recomendada")) { e.stopImmediatePropagation(); e.preventDefault(); }
}, true);

// Aprobar / descartar / marcar hecho una acción sugerida. Una decisión por acción.
async function decidir(b, cont, lote) {
  const acc = b.closest(".acc");
  acc.querySelectorAll("button").forEach(x => (x.disabled = true));
  try {
    const r = await postJSON("/api/decisiones", { lote_id:lote.lote_id, accion_tipo:acc.dataset.tipo,
                                                  decision:b.dataset.decision, hoy:hoy() });
    if (cont.closest("#guia")) {   // en la guía: aprobar muestra "Ahora haz esto"; descartar pasa a la otra opción
      if (r.piezas) Guia.despues = { piezas:r.piezas, lote, tipo:acc.dataset.tipo, dia:r.hoy };
      else if (b.dataset.decision === "descartada") Guia.aviso = `${lote.nombre}: opción descartada.`;
      await cargarTablero();
      return subirAGuia();
    }
    salida(cont, r.piezas ? Vistas.piezas(r.piezas, lote, acc.dataset.tipo, r.hoy)
                          : Vistas.decisionRegistrada(b.dataset.decision));
    cargarTablero({ lista:false });   // la guía se pone al día sin borrar lo que se ve en la lista
  } catch (err) {
    salida(cont, Vistas.mensaje("error", esc(err.message)));
    acc.querySelectorAll("button").forEach(x => (x.disabled = false));
  }
}

// "Quedan X": el conteo reemplaza al stock estimado. 0 cierra el lote como agotado.
async function guardarConteo(b, cont, lote) {
  const valor = $(".js-cantidad", cont).value.trim();
  if (valor === "" || !Number.isInteger(+valor) || +valor < 0)
    return salida(cont, Vistas.mensaje("error", "Escribe cuántas unidades quedan (0 o más)."));
  b.disabled = true;
  try {
    await postJSON(`/api/lotes/${encodeURIComponent(lote.lote_id)}/conteo`, { cantidad:+valor, hoy:hoy() });
    await cargarTablero();
  } catch (err) {
    salida(cont, Vistas.mensaje("error", esc(err.message)));
    b.disabled = false;
  }
}

// Vencido: "Retirado" exige escribir cuántas se botaron (es la merma real); "Ya no quedaban" lo cierra sin merma.
async function cerrarVencido(b, cont, lote, motivo) {
  let botadas = 0, donadas = 0;
  if (motivo === "retirado") {
    const vb = $(".js-botadas", cont).value.trim(), vd = $(".js-donadas", cont).value.trim() || "0";
    if (vb === "") return salida(cont, Vistas.mensaje("error", "Escribe cuántas unidades se botaron (0 si ninguna)."));
    botadas = +vb; donadas = +vd;
    if (![botadas, donadas].every(n => Number.isInteger(n) && n >= 0))
      return salida(cont, Vistas.mensaje("error", "Las unidades deben ser números enteros, 0 o más."));
  }
  cont.querySelectorAll("button").forEach(x => (x.disabled = true));
  try {
    await postJSON(`/api/lotes/${encodeURIComponent(lote.lote_id)}/cierre`, { motivo, botadas, donadas, hoy:hoy() });
    Guia.aviso = `✔ ${lote.nombre}: retiro registrado.`;
    await cargarTablero();
    if (cont.closest("#guia")) subirAGuia();
  } catch (err) {
    salida(cont, Vistas.mensaje("error", esc(err.message)));
    cont.querySelectorAll("button").forEach(x => (x.disabled = false));
  }
}

// ================================================== CARGAR LOTE
// Requisitos para crear el lote: producto, fecha y unidades. El botón dice qué falta.
const W = { producto:null, via:null, lectura:null, leyendo:false, manual:false, evaluacion:null, inicio:null };
// Tiempo de carga: corre desde el primer paso (foto, producto, fecha a mano o unidades) hasta crear el lote
const empezar = () => { W.inicio ??= Date.now(); };
const segundosCarga = () => W.inicio ? (Date.now() - W.inicio) / 1000 : null;
const selector = selectorProducto($("#selector"), {
  alCambiar(p, via) {
    W.producto = p; W.via = via;
    if (p) empezar();
    $("#paso1").classList.toggle("listo", !!p);
    if (W.lectura) evaluarFecha(); else validar();
  },
});

$("#fotoFecha").addEventListener("change", async e => {
  const archivo = e.target.files[0];
  e.target.value = "";
  if (!archivo) return;
  empezar();
  Object.assign(W, { lectura:null, leyendo:true, manual:false, evaluacion:null });
  $("#fechaInicio").hidden = true; $("#fechaCampo").hidden = true;
  $("#fechaFinal").value = ""; delete $("#fechaFinal").dataset.tocada;
  $("#fechaLectura").innerHTML = Vistas.fotoLeyendo(URL.createObjectURL(archivo));
  validar();
  let r;
  try { r = await enviarFoto(`/api/etiqueta?hoy=${hoy()}`, archivo); }
  catch (err) { r = { ok:false, error:err.message }; }
  W.leyendo = false;
  const img = $("#fechaLectura img").outerHTML;
  if (!r.ok) {
    W.manual = true;
    $("#fechaLectura").innerHTML = Vistas.fotoError(img, r.error);
    mostrarCampoFecha({ alertas:[], info:[], fecha_precargada:null, revisar:true });
    return;
  }
  W.lectura = r;
  $("#fechaLectura").innerHTML = Vistas.fotoLeida(img, r);
  // Si en la foto de la fecha también se ve el código de barras, el producto se elige solo
  if (r.codigo_barras?.producto && !W.producto) {
    await Catalogo.cargar(true);
    selector.elegir(Catalogo.porId(r.codigo_barras.producto.producto_id) || r.codigo_barras.producto, "codigo");
  } else {
    evaluarFecha();
  }
});
$("#fechaLectura").addEventListener("click", e => {
  const img = e.target.closest("[data-accion=ampliar]");
  if (img) window.open(img.src);
});

async function evaluarFecha() {
  if (!W.lectura) return;
  // Las alertas dependen de la vida útil del producto: sin producto se usa la evaluación general
  let ev = W.lectura;
  if (W.producto) {
    try { ev = await api(`/api/lecturas/${W.lectura.lectura_id}/evaluar?producto_id=${W.producto.producto_id}&hoy=${hoy()}`); }
    catch (err) { ev = W.lectura; }
  }
  mostrarCampoFecha(ev);
}

// Regla clave: si hay alertas, la fecha NO se precarga (la persona la escribe mirando el envase).
function mostrarCampoFecha(ev) {
  W.evaluacion = ev;
  const campo = $("#fechaFinal");
  const escrita = campo.dataset.tocada === "1" ? campo.value : null;   // no pisar lo que la persona ya escribió
  $("#fechaAvisos").innerHTML = Vistas.avisosFecha(ev, !!W.lectura && !W.producto);
  $("#fechaEtiqueta").innerHTML = Vistas.etiquetaFecha(ev.revisar);
  campo.classList.toggle("pendiente", !!ev.revisar && !escrita);
  campo.value = escrita ?? (ev.fecha_precargada || "");
  $("#fechaCampo").hidden = false;
  validar();
}

$("#fechaFinal").addEventListener("input", e => {
  e.target.dataset.tocada = "1";
  e.target.classList.toggle("pendiente", !e.target.value);
  validar();
});
$("#aMano").addEventListener("click", () => {
  empezar();
  Object.assign(W, { lectura:null, leyendo:false, manual:true });
  $("#fechaInicio").hidden = true;
  $("#fechaLectura").innerHTML = "";
  mostrarCampoFecha({ alertas:[], info:["Sin foto: la fecha queda como la escribas."], fecha_precargada:null, revisar:true });
  $("#fechaFinal").focus();
});
$("#otraFoto").addEventListener("click", () => $("#fotoFecha").click());
$("#cantidad").addEventListener("input", () => { empezar(); validar(); });

function validar() {
  const fecha = $("#fechaFinal").value, cant = +$("#cantidad").value;
  const tieneFecha = !$("#fechaCampo").hidden && !!fecha;
  $("#paso2").classList.toggle("listo", tieneFecha);
  $("#paso3").classList.toggle("listo", cant >= 1);
  const falta = [];
  if (!W.producto) falta.push("el producto");
  if (W.leyendo) falta.push("que la IA termine de leer la fecha");
  else if (!tieneFecha) falta.push("la fecha de vencimiento");
  if (!(cant >= 1)) falta.push("las unidades");
  $("#falta").textContent = Vistas.falta(falta);
  $("#btnCrear").disabled = falta.length > 0;
}

$("#btnCrear").addEventListener("click", async () => {
  const fecha = $("#fechaFinal").value, cantidad = +$("#cantidad").value, p = W.producto;
  $("#btnCrear").disabled = true;
  try {
    const r = W.lectura
      ? await postJSON(`/api/lecturas/${W.lectura.lectura_id}/confirmar`, {
          producto_id:p.producto_id, producto_origen:W.via, fecha, fecha_mostrada:W.evaluacion?.fecha_precargada ?? null,
          origen:"app", crear_lote:true, cantidad, segundos_carga:segundosCarga(), hoy:hoy() })
      : await postJSON("/api/lotes", { producto_id:p.producto_id, fecha, cantidad, segundos_carga:segundosCarga(), hoy:hoy() });
    reiniciarCarga();
    localStorage.setItem("altiro_primer_lote", "1");
    $("#resultadoCarga").innerHTML = Vistas.loteCreado(r, p, cantidad, fecha);
    $("#resultadoCarga").scrollIntoView({ behavior:"smooth" });
    cargarTablero();
  } catch (err) {
    $("#falta").innerHTML = Vistas.errorCrear(err.message);
    $("#btnCrear").disabled = false;
  }
});
$("#resultadoCarga").addEventListener("click", e => {
  if (!e.target.closest("[data-accion=otro-lote]")) return;
  $("#resultadoCarga").innerHTML = "";
  window.scrollTo(0, 0);
});

function reiniciarCarga() {
  Object.assign(W, { lectura:null, leyendo:false, manual:false, evaluacion:null });
  selector.limpiar();
  W.inicio = null;   // después de limpiar: limpiar() avisa "sin producto" y no debe reiniciar el reloj
  $("#fechaInicio").hidden = false; $("#fechaCampo").hidden = true; $("#fechaLectura").innerHTML = "";
  $("#fechaFinal").value = ""; delete $("#fechaFinal").dataset.tocada;
  $("#cantidad").value = "";
  validar();
}

// ================================================== VENDER (en la pestaña Recibir y vender)
// Cada venta se suma a lo vendido hoy y baja el stock al tiro. El producto se elige con foto del código o por nombre.
function mostrarModo(modo) {
  const vender = modo === "vender";
  $("#modoVender").hidden = !vender;
  $("#modoRecibir").hidden = vender;
  document.querySelectorAll(".modos [data-modo]").forEach(b => b.setAttribute("aria-selected", b.dataset.modo === modo));
  localStorage.setItem("altiro_modo_cargar", modo);
  if (vender) pintarVentasHoy();
}
document.querySelector(".modos").addEventListener("click", e => {
  const b = e.target.closest("[data-modo]");
  if (!b || b.getAttribute("aria-selected") === "true") return;
  vibrar(6);
  mostrarModo(b.dataset.modo);
});

async function pintarVentasHoy() {
  try { $("#ventasHoy").innerHTML = Vistas.ventasHoy(await api(`/api/ventas/hoy?hoy=${hoy()}`)); }
  catch (err) { $("#ventasHoy").innerHTML = Vistas.mensaje("error", esc(err.message)); }
}

async function venderProducto(p, unidades) {
  if (!(unidades > 0)) {
    $("#ventaCajaEstado").innerHTML = Vistas.mensaje("error", "Escribe cuántas unidades se vendieron (1 o más).");
    return false;
  }
  try {
    const r = await postJSON("/api/ventas/caja", { producto_id:p.producto_id, unidades, hoy:hoy() });
    $("#ventaCajaEstado").innerHTML = Vistas.ventaRegistrada(r);
    pintarVentasHoy();
    return true;
  } catch (err) {
    $("#ventaCajaEstado").innerHTML = Vistas.mensaje("error", esc(err.message));
    return false;
  }
}

let productoCaja = null;
const selectorCaja = selectorProducto($("#ventaCajaSelector"), { alCambiar(p) { productoCaja = p; } });
$("#ventaCajaGuardar").addEventListener("click", async () => {
  if (!productoCaja) return ($("#ventaCajaEstado").innerHTML = Vistas.mensaje("error", "Elige el producto."));
  if (await venderProducto(productoCaja, +$("#ventaCajaUnidades").value)) {
    selectorCaja.limpiar(); productoCaja = null;
    $("#ventaCajaUnidades").value = "1";
  }
});

$("#modoVender").addEventListener("click", async e => {
  const b = e.target.closest("[data-accion=deshacer-venta]");
  if (!b) return;
  b.disabled = true;
  try {
    const r = await postJSON("/api/ventas/caja/deshacer", { producto_id:b.dataset.id, registrado:b.dataset.registrado, hoy:hoy() });
    $("#ventaCajaEstado").innerHTML = Vistas.ventaDeshecha(Catalogo.porId(b.dataset.id)?.nombre || "", r.stock);
  } catch (err) { $("#ventaCajaEstado").innerHTML = Vistas.mensaje("error", esc(err.message)); }
  pintarVentasHoy();
});
mostrarModo(localStorage.getItem("altiro_modo_cargar") === "vender" ? "vender" : "recibir");

// ================================================== DATOS DEL LOCAL (en la pestaña Catálogo)
async function cargarLocal() {
  const d = await api("/api/local").catch(() => ({}));
  $("#localNombre").value = d.nombre || "";
  $("#localEstado").innerHTML = "";
}
$("#localGuardar").addEventListener("click", async () => {
  try {
    await api("/api/local", { method:"PUT", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({ nombre:$("#localNombre").value }) });
    $("#localEstado").innerHTML = Vistas.localGuardado();
  } catch (err) { $("#localEstado").innerHTML = Vistas.mensaje("error", esc(err.message)); }
});

// ================================================== IDEAS DE RECETAS (en Mi local, opcional)
async function pintarRecetas() {
  const r = await api("/api/recetas").catch(() => null);
  if (!r) return;
  $("#recetasResumen").innerHTML = Vistas.recetasResumen(r.clasicas, r.propias.length);
  $("#recetasLista").innerHTML = Vistas.recetasPropias(r.propias);
}
$("#recetaGuardar").addEventListener("click", async () => {
  const plato = $("#recetaPlato").value.trim();
  const ingredientes = $("#recetaIngredientes").value.split(",").map(x => x.trim()).filter(Boolean);
  const error = plato.length < 3 ? "Escribe el nombre del plato."
    : !ingredientes.length ? "Anota al menos un ingrediente que vendas."
    : ingredientes.length > 8 ? "Hasta 8 ingredientes por receta."
    : ingredientes.some(x => x.length > 40) ? "Cada ingrediente, en pocas palabras (hasta 40 letras)." : "";
  if (error) { $("#recetaEstado").innerHTML = Vistas.mensaje("error", esc(error)); return; }
  try {
    await api("/api/recetas", { method:"POST", headers:{"Content-Type":"application/json"},
      body:JSON.stringify({ plato, ingredientes }) });
    $("#recetaPlato").value = $("#recetaIngredientes").value = "";
    $("#recetaEstado").innerHTML = Vistas.mensaje("ok", `Guardada: «${esc(plato)}». Se usará en los mensajes cuando calce.`);
    pintarRecetas();
  } catch (err) { $("#recetaEstado").innerHTML = Vistas.mensaje("error", esc(err.message)); }
});
$("#recetasLista").addEventListener("click", async e => {
  const b = e.target.closest("[data-borrar-receta]");
  if (!b) return;
  try {
    await api(`/api/recetas/${encodeURIComponent(b.dataset.borrarReceta)}`, { method:"DELETE" });
    $("#recetaEstado").innerHTML = Vistas.mensaje("ok", "Receta borrada.");
    pintarRecetas();
  } catch (err) { $("#recetaEstado").innerHTML = Vistas.mensaje("error", esc(err.message)); }
});

// ================================================== VENTAS (en Mi local)
// Planilla de la caja (vista previa y luego guardar) o venta anotada a mano.
async function pintarVentas() {
  const [r, ia] = await Promise.all([api(`/api/ventas/resumen?hoy=${hoy()}`).catch(() => ({ dias:0 })),
                                     api("/api/uso-ia").catch(() => ({}))]);
  $("#ventasEstado").innerHTML = Vistas.ventasEstado(r, !!ia.panel_pruebas);
  if (!$("#ventaFecha").value) $("#ventaFecha").value = hoy();
  $("#ventaFecha").max = hoy();
}
let archivoVentas = null, productoVenta = null;
$("#archivoVentas").addEventListener("change", e => {
  archivoVentas = e.target.files[0];
  e.target.value = "";
  if (archivoVentas) importarVentas(false);
});
$("#importacionVentas").addEventListener("click", e => {
  const b = e.target.closest("[data-accion]");
  if (b?.dataset.accion === "importar-ventas") importarVentas(true);
  if (b?.dataset.accion === "cancelar-ventas") $("#importacionVentas").innerHTML = "";
});
async function importarVentas(confirmar) {
  const caja = $("#importacionVentas");
  const fd = new FormData(); fd.append("archivo", archivoVentas);
  caja.innerHTML = Vistas.cargando(confirmar ? "Guardando…" : "Leyendo la planilla…");
  try {
    const r = await api(`/api/ventas/importar?confirmar=${confirmar}&hoy=${hoy()}`, { method:"POST", body:fd });
    caja.innerHTML = r.importado ? Vistas.ventasImportadas(r) : Vistas.vistaPreviaVentas(archivoVentas.name, r);
    if (r.importado) pintarVentas();
  } catch (err) { caja.innerHTML = Vistas.mensaje("error", esc(err.message)); }
}
const selectorVenta = selectorProducto($("#ventaSelector"), { alCambiar(p) { productoVenta = p; } });
$("#ventaGuardar").addEventListener("click", async () => {
  const unidades = $("#ventaUnidades").value.trim(), fecha = $("#ventaFecha").value;
  if (!productoVenta) return ($("#ventaEstado").innerHTML = Vistas.mensaje("error", "Elige el producto."));
  if (unidades === "" || !(+unidades >= 0))
    return ($("#ventaEstado").innerHTML = Vistas.mensaje("error", "Escribe cuántas unidades vendiste (0 o más)."));
  try {
    await postJSON("/api/ventas", { producto_id:productoVenta.producto_id, unidades:+unidades, fecha, hoy:hoy() });
    $("#ventaEstado").innerHTML = Vistas.ventaGuardada(productoVenta.nombre, +unidades, fecha);
    $("#ventaUnidades").value = ""; selectorVenta.limpiar(); productoVenta = null;
    pintarVentas();
  } catch (err) { $("#ventaEstado").innerHTML = Vistas.mensaje("error", esc(err.message)); }
});

// ================================================== RESULTADOS
// Las cifras grandes de Resultados ($ botado, $ salvado) cuentan desde cero hasta su valor, con los gráficos.
// Solo cambia lo que se ve: el texto final es el mismo que pintó la vista (y el lector de pantalla lee ese).
const calmaRes = () => matchMedia("(prefers-reduced-motion: reduce)").matches;
const cifraEnCero = el => el.textContent.replace(/[\d.]+/, "0");
// la cifra queda en cero (guardando la final) hasta que se ve; así no aparece completa un instante antes de contar
function prepararCifra(el) {
  if (calmaRes() || !+el.textContent.replace(/\D/g, "")) return;
  el.dataset.final = el.textContent;
  el.setAttribute("aria-label", el.textContent);
  el.textContent = cifraEnCero(el);
}
function contarCifra(el) {
  const final = el.dataset.final;
  if (!final) return;
  const valor = +final.replace(/\D/g, "");
  const formato = n => final.replace(/[\d.]+/, Math.round(n).toLocaleString("es-CL"));
  const t0 = performance.now(), dur = 900;
  (function paso(t) {
    const k = Math.min(1, (t - t0) / dur), suave = 1 - Math.pow(1 - k, 3);
    el.textContent = k < 1 ? formato(valor * suave) : final;
    if (k < 1) requestAnimationFrame(paso);
  })(t0);
}

// Cada gráfico y cada cifra grande de Resultados se anima cuando aparece en pantalla (al entrar o al bajar), no antes.
let observadorRes;
function animarAlVer() {
  const piezas = [...document.querySelectorAll("#vista-resultados :is(.columnas, .barras-ord, .medidor, .heroe-valor)")];
  const mostrar = el => { el.classList.add("visto"); if (el.matches(".heroe-valor")) contarCifra(el); };
  observadorRes?.disconnect();
  piezas.filter(el => el.matches(".heroe-valor")).forEach(prepararCifra);
  if (!("IntersectionObserver" in window)) { piezas.forEach(mostrar); return; }
  observadorRes = new IntersectionObserver(entradas => entradas.forEach(e => {
    if (!e.isIntersecting) return;
    mostrar(e.target);
    observadorRes.unobserve(e.target);
  }), { threshold:.6 });
  piezas.forEach(el => observadorRes.observe(el));
}
async function pintarResultados() {
  try {
    const r = await api(`/api/resultados?hoy=${hoy()}&dias=${$("#resDias").value}`);
    $("#resHeroe").innerHTML = Vistas.resHeroe(r, +$("#resDias").value);
    $("#resGrafico").innerHTML = Vistas.resGraficoDias(r.serie);
    $("#resSalvado").innerHTML = Vistas.resSalvado(r, +$("#resDias").value);
    $("#resSalvadoTabla").innerHTML = Vistas.resSalvadoTabla(r.serie);
    $("#resGraficoCat").innerHTML = Vistas.resGraficoCategorias(r.por_categoria);
    $("#resKpis").innerHTML = Vistas.resKpis(r);
    $("#resSerie").innerHTML = Vistas.resSerie(r.serie);
    $("#resCategorias").innerHTML = Vistas.resCategorias(r.por_categoria);
    $("#resRetiros").innerHTML = Vistas.resRetiros(r.retiros);
    $("#resNotas").innerHTML = Vistas.resNotas(r.notas);
    animarAlVer();
  } catch (err) { $("#resKpis").innerHTML = Vistas.mensaje("error", esc(err.message)); }
}
$("#resDias").addEventListener("change", pintarResultados);

// ================================================== CATÁLOGO
const catAbiertos = new Set();   // productos con sus lotes a la vista (se mantienen al buscar)
let catVenc = {};
function pintarFilasCatalogo() {
  const q = $("#catBuscar").value;
  // sin búsqueda: primero lo que vence antes; al final, lo que no tiene stock (por nombre)
  const venc = p => catVenc[p.producto_id]?.dias_restantes ?? Infinity;
  const lista = q.trim() ? Catalogo.buscar(q, 200)
    : [...Catalogo.lista].sort((a, b) => venc(a) - venc(b) || a.nombre.localeCompare(b.nombre, "es")).slice(0, 200);
  $("#catTabla").innerHTML = lista.map(p => Vistas.filaCatalogo(p, catVenc[p.producto_id],
                                                                catAbiertos.has(p.producto_id))).join("");
}
async function pintarCatalogo() {
  [, catVenc] = await Promise.all([Catalogo.cargar(true),
                                   api(`/api/productos/vencimientos?hoy=${hoy()}`).catch(() => ({}))]);
  $("#catResumen").textContent = Vistas.resumenCatalogo(Catalogo.lista.length,
                                                         Catalogo.lista.filter(p => p.codigo_barras).length);
  pintarFilasCatalogo();
}
$("#catBuscar").addEventListener("input", pintarFilasCatalogo);
$("#catTabla").addEventListener("click", e => {
  const b = e.target.closest('[data-accion="ver-lotes"]');
  if (!b) return;
  const id = b.dataset.id;
  catAbiertos.has(id) ? catAbiertos.delete(id) : catAbiertos.add(id);
  pintarFilasCatalogo();
  $(`#catTabla [data-id="${CSS.escape(id)}"]`)?.focus();
});

let archivoCatalogo = null;
$("#archivoCatalogo").addEventListener("change", e => {
  archivoCatalogo = e.target.files[0];
  e.target.value = "";
  if (archivoCatalogo) importar(false);
});
$("#importacion").addEventListener("click", e => {
  const b = e.target.closest("[data-accion]");
  if (b?.dataset.accion === "importar") importar(true);
  if (b?.dataset.accion === "cancelar-importar") $("#importacion").innerHTML = "";
});

// Sin confirmar: vista previa. Confirmando: agrega los productos al catálogo.
async function importar(confirmar) {
  const caja = $("#importacion");
  const fd = new FormData(); fd.append("archivo", archivoCatalogo);
  caja.innerHTML = Vistas.cargando(confirmar ? "Importando…" : "Leyendo el archivo…");
  try {
    const r = await api(`/api/catalogo/importar?confirmar=${confirmar}`, { method:"POST", body:fd });
    if (r.importado) { caja.innerHTML = Vistas.importado(r.productos_nuevos); pintarCatalogo(); return; }
    caja.innerHTML = Vistas.vistaPrevia(archivoCatalogo.name, r);
  } catch (err) { caja.innerHTML = Vistas.mensaje("error", esc(err.message)); }
}

// ================================================== panel plegable en PC
// En pantallas anchas la decisión (la base de Hoy y "Crear lote") no ocupa todo el ancho: va como una pestaña chica
// abajo a la derecha que se abre con un clic. En celular la base sigue siempre a la vista (la pestaña no se muestra).
const panelAsa = $("#panelAsa");
const basesVisibles = () => [...document.querySelectorAll(".base")]
  .filter(b => b.closest("section[data-vista]:not([hidden])") && !b.closest("[hidden]"));
function pintarAsa() {
  const b = basesVisibles()[0], abierto = document.body.classList.contains("panel-abierto");
  panelAsa.hidden = !b;
  if (!b) return;
  const titulo = b.querySelector(".rec-titulo")?.textContent.trim() || b.querySelector(".btn")?.textContent.trim() || "Qué hacer";
  const oferta = b.querySelector(".pegatina b")?.textContent.trim();
  panelAsa.setAttribute("aria-expanded", String(abierto));
  panelAsa.innerHTML = abierto ? `<span>Ocultar</span>${ICONO.flecha}`
    : `<span>${esc(titulo)}</span>${oferta ? `<b class="asa-oferta">${esc(oferta)}</b>` : ""}${ICONO.flecha}`;
}
function abrirPanel(abrir) {
  document.body.classList.toggle("panel-abierto", abrir);
  pintarAsa();
}
panelAsa.addEventListener("click", () => abrirPanel(!document.body.classList.contains("panel-abierto")));
let asaPendiente = false;
new MutationObserver(() => {
  if (asaPendiente) return;
  asaPendiente = true;
  requestAnimationFrame(() => { asaPendiente = false; pintarAsa(); sincronizarAsas(); });
}).observe($("main"), { childList:true, subtree:true, attributes:true, attributeFilter:["hidden"] });

// ================================================== inicio
mostrarVista();
validar();
