// LÓGICA compartida por las pantallas de AlTiro (tablero, revisión y modo demo):
// llamadas a la API, catálogo, fecha de hoy y el comportamiento del selector de producto.
// Requiere vistas.js cargado antes (la apariencia vive allí). Ver CONTRATO.md.

const $ = (selector, raiz = document) => raiz.querySelector(selector);

// Todo texto que viene de datos o de la IA se escapa antes de ponerlo en la página
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const sinTildes = s => String(s ?? "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const fechaLocal = () => new Date().toLocaleDateString("sv-SE");          // AAAA-MM-DD en hora local
const fechaLarga = iso => iso ? new Date(iso + "T12:00").toLocaleDateString("es-CL",
  { day:"numeric", month:"long", year:"numeric" }) : "";

// Abre WhatsApp con el texto listo. Sin número, la persona elige el chat o su lista de difusión.
const enlaceWhatsApp = (texto, numero = "") => `https://wa.me/${numero}?text=${encodeURIComponent(texto)}`;

// Vibración corta, solo si la persona ya tocó la página: el navegador la bloquea (y lo anota como error)
// si se pide antes, por ejemplo al abrir la app directo en una pestaña.
function vibrar(ms) {
  if (navigator.userActivation && !navigator.userActivation.hasBeenActive) return;
  navigator.vibrate?.(ms);
}
async function api(url, opciones) {
  const resp = await fetch(url, opciones);
  const datos = await resp.json().catch(() => ({}));
  if (resp.status === 401 && !url.startsWith("/api/sesion")) {   // la sesión venció: a la pantalla de entrada
    location.href = "/entrar?volver=" + encodeURIComponent(location.pathname + location.search);
  }
  if (!resp.ok) throw new Error(datos.detail || "Error del servidor. Intenta de nuevo.");
  return datos;
}
// Globo de ayuda de los gráficos: todo elemento con data-tip muestra ese texto al pasar el mouse, al tocarlo o
// al llegar con el teclado. El texto se pone con textContent (nunca como HTML).
(() => {
  const globo = document.createElement("div");
  globo.className = "globo"; globo.hidden = true; globo.setAttribute("role", "tooltip");
  document.body.appendChild(globo);
  const mostrar = el => {
    globo.textContent = el.dataset.tip; globo.hidden = false;
    const r = el.getBoundingClientRect(), ancho = globo.offsetWidth;
    const x = Math.max(6, Math.min(r.left + r.width / 2 - ancho / 2, innerWidth - ancho - 6));
    globo.style.left = x + scrollX + "px";
    globo.style.top = Math.max(scrollY + 4, r.top + scrollY - globo.offsetHeight - 8) + "px";
  };
  const revisar = e => { const el = e.target.closest?.("[data-tip]"); el ? mostrar(el) : (globo.hidden = true); };
  document.addEventListener("pointerover", revisar);
  document.addEventListener("focusin", revisar);
  addEventListener("scroll", () => (globo.hidden = true), { passive:true });
})();

const postJSON = (url, datos) => api(url, { method:"POST", headers:{"Content-Type":"application/json"},
                                            body:JSON.stringify(datos) });
function enviarFoto(url, archivo) {
  const fd = new FormData();
  fd.append("foto", archivo);
  return api(url, { method:"POST", body:fd });
}

// ------------------------------------------------ modo prueba (IA simulada)
// Todo se calcula con la fecha real del momento: el minimarket de ejemplo se corre solo al día de hoy.
localStorage.removeItem("altiro_dia");   // fecha de prueba de versiones anteriores: ya no se usa
const diaPrueba = fechaLocal;

// Franja arriba de la pantalla que avisa cuando se está probando (IA simulada o sin clave)
async function franjaPrueba() {
  let ia;
  try { ia = await api("/api/uso-ia"); } catch { return; }
  if (!ia.panel_pruebas) return;   // en un local real (MODO_PRUEBAS=0) no se muestra
  const partes = [];
  if (ia.modo === "simulada") partes.push("IA <b>simulada</b> (no lee las fotos)");
  if (ia.modo === "ejemplo") partes.push("IA <b>sin clave</b> (respuesta de ejemplo)");
  if (ia.modo === "real") partes.push(`IA real · ${ia.llamadas_hoy}/${ia.tope_diario} lecturas hoy`);
  const div = document.createElement("div");
  div.className = "franja-prueba";
  div.innerHTML = Vistas.franjaPrueba(partes);
  document.body.prepend(div);
}

// ------------------------------------------------ catálogo (se carga una vez y se comparte)
const Catalogo = {
  lista: [],
  _promesa: null,
  cargar(forzar = false) {
    if (!this._promesa || forzar) this._promesa = api("/api/productos").then(l => (this.lista = l));
    return this._promesa;
  },
  porId(id) { return this.lista.find(p => p.producto_id === id) || null; },
  buscar(q, max = 8) {
    const n = sinTildes(q).trim();
    if (!n) return [];
    const palabras = n.split(/\s+/);
    return this.lista.filter(p => {
      const nombre = sinTildes(p.nombre);
      return palabras.every(w => nombre.includes(w)) || (p.codigo_barras || "").includes(n);
    }).slice(0, max);
  },
  recientes() {
    const ids = JSON.parse(localStorage.getItem("altiro_recientes") || "[]");
    return ids.map(id => this.porId(id)).filter(Boolean);
  },
  marcarReciente(id) {
    const ids = JSON.parse(localStorage.getItem("altiro_recientes") || "[]").filter(x => x !== id);
    localStorage.setItem("altiro_recientes", JSON.stringify([id, ...ids].slice(0, 6)));
  },
};

let _categorias = null;
const categorias = () => (_categorias ??= api("/api/categorias"));

const VIA_TEXTO = { codigo:"por código de barras", lista:"elegido de la lista", nuevo:"agregado recién" };

// ------------------------------------------------ selector de producto
// Tres caminos, en el orden en que los usaría alguien con el producto en la mano:
//   1. escanear el código de barras: en vivo con la cámara (escaner.js) o con una foto (lector del servidor; si
//      falla, la IA lee los dígitos)
//   2. buscar por nombre (los usados recientemente aparecen primero)
//   3. agregarlo si no está en la lista
// La apariencia está en Vistas.selector / opcionesProducto / productoElegido; aquí solo el comportamiento.
// opciones.alCambiar(producto|null, via) se llama cada vez que cambia la elección.
function selectorProducto(contenedor, opciones = {}) {
  contenedor.innerHTML = Vistas.selector();
  const el = s => $(s, contenedor);
  let producto = null, via = null;

  categorias().then(c => { el(".js-n-cat").innerHTML += Object.keys(c).map(Vistas.opcionCategoria).join(""); });

  function pintarOpciones() {
    const q = el(".js-q").value;
    el(".js-opciones").innerHTML = Vistas.opcionesProducto(q.trim() ? Catalogo.buscar(q) : Catalogo.recientes(), !!q.trim());
  }

  function elegir(p, nuevaVia) {
    producto = p; via = nuevaVia;
    if (p) {
      Catalogo.marcarReciente(p.producto_id);
      el(".js-elegido").innerHTML = Vistas.productoElegido(p, VIA_TEXTO[via] || "");
    }
    el(".js-elegido").hidden = !p;
    el(".js-buscar").hidden = !!p;
    if (!p) { el(".js-q").value = ""; el(".js-estado").textContent = ""; pintarOpciones(); }
    opciones.alCambiar?.(producto, via);
  }

  el(".js-q").addEventListener("input", pintarOpciones);
  contenedor.addEventListener("click", e => {
    const b = e.target.closest("[data-accion]");
    if (!b || !contenedor.contains(b)) return;
    if (b.dataset.accion === "elegir-producto") elegir(Catalogo.porId(b.dataset.id), "lista");
    if (b.dataset.accion === "cambiar-producto") elegir(null, null);
    if (b.dataset.accion === "agregar-producto") agregar();
  });

  // Lo que responde el servidor por un código (leído en vivo o en una foto): elige el producto, o propone agregarlo
  async function porCodigo(r) {
    const estado = el(".js-estado");
    if (r.producto) {
      estado.textContent = "";
      await Catalogo.cargar(true);
      elegir(Catalogo.porId(r.producto.producto_id) || r.producto, "codigo");
    } else if (r.codigo) {
      estado.innerHTML = Vistas.codigoDesconocido(r.codigo, r.sugerencia_externa);
      el(".js-nuevo").open = true;
      el(".js-n-cod").value = r.codigo;
      el(".js-n-nombre").value = r.sugerencia_externa?.nombre || "";
      if (r.sugerencia_externa) el(".js-n-cat").value = r.sugerencia_externa.categoria_sugerida;
      el(".js-n-nombre").focus();
    } else {
      estado.textContent = "No se pudo leer el código. Acércate, evita reflejos y vuelve a intentar, o búscalo por nombre.";
    }
  }
  async function fotoCodigo(archivo) {
    const estado = el(".js-estado");
    estado.textContent = "Leyendo el código…";
    try { await porCodigo(await enviarFoto("/api/codigo-barras", archivo)); } catch (err) { estado.textContent = err.message; }
  }
  async function codigoEnVivo(codigo) {
    const estado = el(".js-estado");
    estado.textContent = `Código ${codigo}: buscando el producto…`;
    try { await porCodigo(await api(`/api/codigo-barras/${encodeURIComponent(codigo)}`)); } catch (err) { estado.textContent = err.message; }
  }

  // "Escanear": con cámara en vivo (si la página y el navegador lo permiten) o, si no, con una foto como siempre
  el(".js-escanear").addEventListener("click", e => {
    if (typeof Escaner === "undefined" || !Escaner.disponible()) return;     // sigue el camino de la foto
    e.preventDefault();
    Escaner.abrir({ alCodigo:codigoEnVivo, alFoto:fotoCodigo });
  });
  el(".js-foto-codigo").addEventListener("change", e => {
    const archivo = e.target.files[0];
    e.target.value = "";
    if (archivo) fotoCodigo(archivo);
  });

  async function agregar() {
    const estado = el(".js-estado");
    try {
      const p = await postJSON("/api/productos", { nombre:el(".js-n-nombre").value,
        categoria:el(".js-n-cat").value || null, codigo_barras:el(".js-n-cod").value || null });
      await Catalogo.cargar(true);
      el(".js-nuevo").open = false;
      [".js-n-nombre", ".js-n-cod"].forEach(c => (el(c).value = ""));
      estado.textContent = "";
      elegir(Catalogo.porId(p.producto_id) || p, "nuevo");
    } catch (err) { estado.textContent = err.message; }
  }

  Catalogo.cargar().then(pintarOpciones);
  return {
    elegir,
    producto: () => producto,
    via: () => via,
    limpiar: () => elegir(null, null),
    enfocar: () => el(".js-q").focus(),
  };
}
