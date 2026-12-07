// LÓGICA del recorrido guiado (modo demo): en unos 2 minutos muestra a quien no conoce AlTiro (por ejemplo, el
// jurado) las cuatro pantallas, iluminando una parte a la vez. Se abre con /?recorrido=1 (botón en /demo y en la
// franja de modo demo). Teclado: → siguiente, ← atrás, Esc salir. El globo se arma en Vistas.recorrido.
// La parte iluminada sigue siendo usable: el oscurecido no bloquea los clics.

const Recorrido = (() => {
  const PASOS = [
    { vista:"hoy", titulo:"AlTiro en 2 minutos",
      texto:"AlTiro ayuda a un minimarket a no botar mercadería: avisa qué vence, dice qué hacer y mide lo que se " +
            "salvó. Te muestro las 4 pantallas; puedes usar las flechas del teclado." },
    { vista:"hoy", sel:"#estado", titulo:"Cómo está la tienda hoy",
      texto:"De un vistazo: cuántos lotes están bien, cuáles piden atención y cuánta plata está en juego (a costo). " +
            "Pasa el mouse por las barras para ver el detalle." },
    { vista:"hoy", sel:"#guiaResumen", titulo:"Las tareas del día",
      texto:"AlTiro ordena el trabajo: primero retirar lo vencido, después decidir qué hacer con lo que está en " +
            "riesgo. Dice cuántas tareas son y cuánto toman." },
    { vista:"hoy", sel:"#guia", titulo:"Una tarea a la vez",
      texto:"Cada tarea explica qué pasa con números simples (cuánto se vende al día y cuánto sobraría) y recomienda " +
            "una sola acción. Al aprobarla entrega los pasos: cartel para imprimir, precio nuevo y mensaje de WhatsApp." },
    { vista:"hoy", sel:"#semana", titulo:"Lo que viene esta semana",
      texto:"Lo que vence en los próximos 7 días, para adelantarse. Toca un día para ver qué productos son." },
    { vista:"cargar", modo:"recibir", sel:"#paso2", titulo:"Llegó mercadería",
      texto:"Registrar un lote toma segundos: el producto (código de barras o nombre), una foto de la fecha de " +
            "vencimiento, que la IA lee, y la cantidad. Si la IA duda, pide escribirla mirando el envase." },
    { vista:"cargar", modo:"vender", sel:"#ventaCaja", titulo:"Cada venta baja el inventario",
      texto:"Al vender, se saca una foto al código (o se busca el producto) y el stock baja al tiro, del lote que vence " +
            "primero. Así AlTiro sabe en todo momento cuánto queda de cada lote." },
    { vista:"resultados", sel:"#resHeroe", titulo:"Resultados que se miden",
      texto:"Lo botado de verdad al retirar lotes, día a día y por categoría. Lo evitado por las acciones se marca " +
            "como estimado. En esta demo es un historial de ejemplo sintético, no resultados de un local real." },
    { vista:"catalogo", sel:"#ventas", titulo:"Funciona con los datos de cada local",
      texto:"Se sube la planilla de la caja (o se anotan ventas a mano) y la lista de productos. El motor calcula " +
            "con lo que de verdad se vende cada día de la semana." },
    { vista:"hoy", titulo:"Ahora pruébalo tú",
      texto:"Aprueba la primera tarea de «Hoy» y sigue los pasos que aparecen. Para repetir este recorrido, usa el " +
            "botón de la franja de arriba." },
  ];
  const CLAVE = "altiro_recorrido";
  let i = -1, foco = null, globo = null, objetivo = null, turno = 0;

  function crear() {
    foco = document.createElement("div");
    foco.className = "recorrido-foco";
    globo = document.createElement("div");
    globo.className = "recorrido-globo";
    globo.setAttribute("role", "dialog");
    globo.setAttribute("aria-live", "polite");
    document.body.append(foco, globo);
    globo.addEventListener("click", e => {
      const b = e.target.closest("[data-recorrido]");
      if (!b) return;
      ({ siguiente, atras, salir })[b.dataset.recorrido]?.();
    });
    addEventListener("keydown", teclado);
    addEventListener("resize", ubicar);
    addEventListener("scroll", ubicar, { passive:true });
  }

  function teclado(e) {
    if (i < 0) return;
    if (e.key === "Escape") salir();
    if (e.key === "ArrowRight") siguiente();
    if (e.key === "ArrowLeft") atras();
  }

  // El contenido de cada pantalla llega de la API: espera hasta 3 s a que la parte a iluminar tenga tamaño
  async function esperar(sel) {
    for (let t = 0; t < 30; t++) {
      const el = $(sel);
      if (el && el.offsetHeight > 0) return el;
      await new Promise(r => setTimeout(r, 100));
    }
    return null;
  }

  async function mostrar(n) {
    i = Math.max(0, Math.min(n, PASOS.length - 1));
    sessionStorage.setItem(CLAVE, String(i));
    const paso = PASOS[i], mio = ++turno;
    if ((location.hash || "#hoy").slice(1) !== paso.vista) location.hash = paso.vista;
    if (paso.modo) mostrarModo(paso.modo);   // Recibir y vender: qué mitad de la pestaña mostrar
    globo.innerHTML = Vistas.recorrido(paso, i, PASOS.length);
    if (paso.sel === "#guia" && typeof abrirPanel === "function") abrirPanel(true);   // en PC: muestra la decisión
    objetivo = paso.sel ? await esperar(paso.sel) : null;
    if (mio !== turno) return;                 // se avanzó mientras esperaba
    if (objetivo) {      // si cabe junto al globo, al centro; si es alta, arriba de la pantalla (el globo va abajo)
      const r = objetivo.getBoundingClientRect(), cabe = r.height + globo.offsetHeight + 48 <= innerHeight;
      scrollTo({ top:scrollY + r.top - (cabe ? (innerHeight - r.height) / 2 : 12), behavior:"smooth" });
    }
    ubicar();
    setTimeout(ubicar, 450);                    // después del desplazamiento suave
    $("[data-recorrido=siguiente]", globo)?.focus({ preventScroll:true });
  }

  function ubicar() {
    if (i < 0) return;
    globo.hidden = foco.hidden = false;
    if (!objetivo || !objetivo.offsetHeight) {   // sin parte que iluminar: globo al centro y todo oscurecido
      foco.classList.add("recorrido-todo");
      globo.classList.add("recorrido-centro");
      globo.style.left = globo.style.top = "";
      return;
    }
    foco.classList.remove("recorrido-todo");
    globo.classList.remove("recorrido-centro");
    const r = objetivo.getBoundingClientRect(), m = 6;
    Object.assign(foco.style, { left:r.left - m + "px", top:r.top - m + "px",
                                width:r.width + 2 * m + "px", height:r.height + 2 * m + "px" });
    const alto = globo.offsetHeight, ancho = globo.offsetWidth;
    const abajo = r.bottom + m + 12, arriba = r.top - m - 12 - alto;
    const top = abajo + alto < innerHeight ? abajo : arriba > 0 ? arriba : innerHeight - alto - 12;
    globo.style.top = Math.max(12, top) + "px";
    globo.style.left = Math.max(12, Math.min(r.left, innerWidth - ancho - 12)) + "px";
    // parte más alta que la pantalla: se ilumina solo lo que queda sobre el globo, para que nunca la tape
    const tope = Math.max(12, top) - 10;
    if (top > r.top && r.bottom + m > tope) foco.style.height = Math.max(40, tope - (r.top - m)) + "px";
  }

  const siguiente = () => (i < PASOS.length - 1 ? mostrar(i + 1) : salir());
  const atras = () => i > 0 && mostrar(i - 1);

  function salir() {
    i = -1; turno++;
    sessionStorage.removeItem(CLAVE);
    globo.hidden = foco.hidden = true;
  }

  function iniciar(desde = 0) {
    if (!globo) crear();
    mostrar(desde);
  }

  // Arranca con ?recorrido=1, o sigue donde iba si se recargó la página a mitad del recorrido
  const params = new URLSearchParams(location.search);
  if (params.has("recorrido")) {
    history.replaceState(null, "", location.pathname + location.hash);
    iniciar(0);
  } else if (sessionStorage.getItem(CLAVE) !== null) {
    iniciar(Number(sessionStorage.getItem(CLAVE)) || 0);
  }
  return { iniciar, salir };
})();
