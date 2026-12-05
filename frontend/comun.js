// Utilidades compartidas por las pantallas de AlTiro (tablero y revisión).

const $ = (selector, raiz = document) => raiz.querySelector(selector);

// Todo texto que viene de datos o de la IA se escapa antes de ponerlo en la página
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const sinTildes = s => String(s ?? "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");
const fechaLocal = () => new Date().toLocaleDateString("sv-SE");          // AAAA-MM-DD en hora local
const fechaLarga = iso => iso ? new Date(iso + "T12:00").toLocaleDateString("es-CL",
  { day:"numeric", month:"long", year:"numeric" }) : "";

async function api(url, opciones) {
  const resp = await fetch(url, opciones);
  const datos = await resp.json().catch(() => ({}));
  if (!resp.ok) throw new Error(datos.detail || "Error del servidor. Intenta de nuevo.");
  return datos;
}
const postJSON = (url, datos) => api(url, { method:"POST", headers:{"Content-Type":"application/json"},
                                            body:JSON.stringify(datos) });
function enviarFoto(url, archivo) {
  const fd = new FormData();
  fd.append("foto", archivo);
  return api(url, { method:"POST", body:fd });
}

// ------------------------------------------------ modo prueba (fecha simulada e IA simulada)
// Los datos de demostración están armados para el 4 de diciembre de 2026. La fecha de prueba se cambia en /pruebas.
const DIA_DEMO = "2026-12-04";
const diaPrueba = () => localStorage.getItem("altiro_dia") || DIA_DEMO;

// Franja arriba de la pantalla que avisa cuando se está probando (fecha distinta a hoy o IA simulada)
async function franjaPrueba() {
  let ia;
  try { ia = await api("/api/uso-ia"); } catch { return; }
  if (!ia.panel_pruebas) return;   // en un local real (MODO_PRUEBAS=0) no se muestra
  const partes = [];
  if (diaPrueba() !== fechaLocal()) partes.push(`fecha de prueba: <b>${esc(fechaLarga(diaPrueba()))}</b>`);
  if (ia.modo === "simulada") partes.push("IA <b>simulada</b> (no lee las fotos)");
  if (ia.modo === "ejemplo") partes.push("IA <b>sin clave</b> (respuesta de ejemplo)");
  if (ia.modo === "real") partes.push(`IA real · ${ia.llamadas_hoy}/${ia.tope_diario} lecturas hoy`);
  const div = document.createElement("div");
  div.className = "franja-prueba";
  div.innerHTML = `🧪 ${partes.join(" · ")} · <a href="/pruebas">Panel de pruebas</a>`;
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
//   1. escanear el código de barras (lector local; si falla, la IA lee los dígitos)
//   2. buscar por nombre (los usados recientemente aparecen primero)
//   3. agregarlo si no está en la lista
// opciones.alCambiar(producto|null, via) se llama cada vez que cambia la elección.
function selectorProducto(contenedor, opciones = {}) {
  const id = "sel" + Math.random().toString(36).slice(2, 8);
  contenedor.innerHTML = `
    <div class="selector">
      <div class="sel-elegido" hidden></div>
      <div class="sel-buscar selector">
        <label class="btn btn-sec btn-ancho">▥ Escanear código de barras
          <input type="file" accept="image/*" capture="environment" class="sel-foto" hidden></label>
        <div class="sel-estado leido" aria-live="polite"></div>
        <div class="separador">o</div>
        <input type="search" class="sel-q" placeholder="Buscar por nombre o código" autocomplete="off"
               aria-label="Buscar producto">
        <div class="sel-opciones"></div>
        <details class="sel-nuevo">
          <summary>+ No está en la lista: agregarlo</summary>
          <div>
            <input type="text" class="sel-n-nombre" placeholder="Nombre (ej. Jurel San José 425 g)" aria-label="Nombre">
            <select class="sel-n-cat" aria-label="Categoría"><option value="">Categoría: se deduce del nombre</option></select>
            <input type="text" class="sel-n-cod" placeholder="Código de barras (opcional)" inputmode="numeric" aria-label="Código de barras">
            <button type="button" class="btn btn-sec sel-n-ok">Agregar y elegir</button>
          </div>
        </details>
      </div>
    </div>`;
  const el = s => $(s, contenedor);
  let producto = null, via = null;

  categorias().then(c => {
    el(".sel-n-cat").innerHTML += Object.keys(c).map(k => `<option>${esc(k)}</option>`).join("");
  });

  function pintarOpciones() {
    const q = el(".sel-q").value;
    const lista = q.trim() ? Catalogo.buscar(q) : Catalogo.recientes();
    el(".sel-opciones").innerHTML =
      (!q.trim() && lista.length ? `<small>Usados recientemente</small>` : "") +
      lista.map(p => `<button type="button" class="sel-opcion" data-id="${esc(p.producto_id)}">
          ${esc(p.nombre)} <small>· ${esc(p.categoria)}</small></button>`).join("") +
      (q.trim() && !lista.length ? `<small>Sin coincidencias. Puedes agregarlo abajo.</small>` : "");
  }

  function elegir(p, nuevaVia) {
    producto = p; via = nuevaVia;
    if (p) {
      Catalogo.marcarReciente(p.producto_id);
      el(".sel-elegido").innerHTML = `<span>✔ <b>${esc(p.nombre)}</b><br>
        <small>${esc(p.categoria)} · ${VIA_TEXTO[via] || ""}</small></span>
        <button type="button" class="btn-link sel-cambiar">Cambiar</button>`;
      el(".sel-cambiar").onclick = () => elegir(null, null);
    }
    el(".sel-elegido").hidden = !p;
    el(".sel-buscar").hidden = !!p;
    if (!p) { el(".sel-q").value = ""; el(".sel-estado").textContent = ""; pintarOpciones(); }
    opciones.alCambiar?.(producto, via);
  }

  el(".sel-q").addEventListener("input", pintarOpciones);
  el(".sel-opciones").addEventListener("click", e => {
    const b = e.target.closest(".sel-opcion");
    if (b) elegir(Catalogo.porId(b.dataset.id), "lista");
  });

  el(".sel-foto").addEventListener("change", async e => {
    const archivo = e.target.files[0];
    e.target.value = "";
    if (!archivo) return;
    const estado = el(".sel-estado");
    estado.textContent = "Leyendo el código…";
    try {
      const r = await enviarFoto("/api/codigo-barras", archivo);
      if (r.producto) {
        await Catalogo.cargar(true);
        elegir(Catalogo.porId(r.producto.producto_id) || r.producto, "codigo");
      } else if (r.codigo) {
        estado.innerHTML = `El código <b>${esc(r.codigo)}</b> no está en tu lista.` +
          (r.sugerencia_externa ? ` Según ${esc(r.sugerencia_externa.fuente)} es «${esc(r.sugerencia_externa.nombre)}».` : "") +
          " Revisa el nombre y agrégalo:";
        el(".sel-nuevo").open = true;
        el(".sel-n-cod").value = r.codigo;
        el(".sel-n-nombre").value = r.sugerencia_externa?.nombre || "";
        if (r.sugerencia_externa) el(".sel-n-cat").value = r.sugerencia_externa.categoria_sugerida;
        el(".sel-n-nombre").focus();
      } else {
        estado.textContent = "No se pudo leer el código. Acércate, evita reflejos y vuelve a intentar, o búscalo por nombre.";
      }
    } catch (err) { estado.textContent = err.message; }
  });

  el(".sel-n-ok").addEventListener("click", async () => {
    const estado = el(".sel-estado");
    try {
      const p = await postJSON("/api/productos", { nombre:el(".sel-n-nombre").value,
        categoria:el(".sel-n-cat").value || null, codigo_barras:el(".sel-n-cod").value || null });
      await Catalogo.cargar(true);
      el(".sel-nuevo").open = false;
      ["sel-n-nombre", "sel-n-cod"].forEach(c => (el("." + c).value = ""));
      estado.textContent = "";
      elegir(Catalogo.porId(p.producto_id) || p, "nuevo");
    } catch (err) { estado.textContent = err.message; }
  });

  Catalogo.cargar().then(pintarOpciones);
  return {
    elegir,
    producto: () => producto,
    via: () => via,
    limpiar: () => elegir(null, null),
    enfocar: () => el(".sel-q").focus(),
  };
}
