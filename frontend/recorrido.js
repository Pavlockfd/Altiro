// LÓGICA del recorrido guiado (modo demo): en unos 3 minutos explica a quien no conoce AlTiro (por ejemplo, el
// jurado) para qué sirve y cómo se usa, pantalla por pantalla, iluminando una parte a la vez. Se abre con
// /?recorrido=1 (botón en /demo) o con el botón «Recorrido guiado» del encabezado.
// Para avanzar: botones, deslizar la tarjeta hacia los lados o, en el computador, ← → y Esc.
// En celular la tarjeta va anclada abajo (o arriba, si lo iluminado está abajo), como las hojas de iPhone.
// La parte iluminada sigue siendo usable: el oscurecido no bloquea los clics. La tarjeta se arma en Vistas.recorrido.

const Recorrido = (() => {
  // La decisión de «Hoy»: en celular puede estar bajada y en PC plegada; para mostrarla se abre (app.js)
  const abrirDecision = () => {
    if (typeof plegarBase === "function") plegarBase(false);
    if (matchMedia("(min-width: 1024px) and (min-height: 561px)").matches && typeof abrirPanel === "function") abrirPanel(true);
  };

  // cap: capítulo (se ve arriba de la tarjeta y arma la barra de avance). Sin sel: tarjeta al centro.
  const PASOS = [
    { cap:"Introducción", vista:"hoy", icono:true, titulo:"AlTiro en 3 minutos",
      texto:"AlTiro es un copiloto para minimarkets: avisa qué productos van a vencer sin venderse, dice qué hacer " +
            "con cada uno y mide cuánto se dejó de botar. Te muestro cómo funciona, pantalla por pantalla.",
      pista:"Desliza la tarjeta hacia los lados o usa los botones." },
    { cap:"Introducción", vista:"hoy", titulo:"Lo que vence, se bota",
      texto:"Yogures, pan, carne y verduras vencen en la góndola porque nadie alcanza a revisar fecha por fecha. " +
            "Esa mercadería se bota y es plata perdida. AlTiro lo resuelve así:",
      puntos:["Sabe qué tienes y cuándo vence cada lote.",
              "Calcula qué no alcanzará a venderse a tiempo.",
              "Te dice qué hacer: descuento, pack, aviso o retirar.",
              "Mide lo que se botó y lo que se salvó."] },

    { cap:"Hoy", vista:"hoy", sel:"#guiaResumen", titulo:"Tus tareas del día",
      texto:"Cada mañana AlTiro ordena el trabajo: primero retirar lo vencido y después lo que está en riesgo, de lo " +
            "más urgente a lo menos. Te dice cuántas tareas son y cuánto tiempo toman." },
    { cap:"Hoy", vista:"hoy", sel:"#guia .tarea-info", titulo:"Una tarea a la vez",
      texto:"Cada tarea es un lote: un producto con su fecha de vencimiento. El número rojo es lo que se botaría si no " +
            "haces nada; el negro, lo que se botaría siguiendo la recomendación. Se calcula con lo que de verdad " +
            "vendes cada día de la semana." },
    { cap:"Hoy", vista:"hoy", sel:"#guia .fichas", titulo:"Por qué, comparar y contar",
      texto:"Nada es una caja negra:",
      puntos:["Por qué: la explicación con números simples.",
              "Comparar: las otras opciones y cuánto deja cada una.",
              "Contar: si cuentas el lote, AlTiro usa tu número en vez del estimado."] },
    { cap:"Hoy", vista:"hoy", sel:"#guia .base", antes:abrirDecision, titulo:"Te recomiendo",
      texto:"Una sola acción, con todo claro: qué producto, de cuánto a cuánto y a cuáles unidades. Nunca baja del " +
            "costo y nada cambia sin tu aprobación.",
      puntos:["Sí: la aprueba y te entrega los pasos.",
              "No: te muestra la siguiente opción.",
              "Más tarde: la deja para después."] },
    { cap:"Hoy", vista:"hoy", sel:"#guia .base .btn-principal", antes:abrirDecision, titulo:"Al aprobar, todo listo",
      texto:"AlTiro arma lo que hay que hacer: un cartel con el precio nuevo para imprimir, la indicación para " +
            "cobrarlo en caja y un mensaje de WhatsApp para los clientes que aceptaron recibir ofertas.",
      pista:"En el celular, el panel de la recomendación se desliza hacia abajo para achicarlo." },
    { cap:"Hoy", vista:"hoy", sel:"#estado", titulo:"La tienda de un vistazo",
      texto:"Todos los lotes en una barra: los urgentes, los que piden atención y los que están bien." },
    { cap:"Hoy", vista:"hoy", sel:"#semana", titulo:"Lo que viene",
      texto:"Lo que vence en los próximos 7 días. Toca un día para ver qué productos son y adelantarte." },

    { cap:"Recibir y vender", vista:"cargar", modo:"recibir", sel:"#paso1", titulo:"Llegó mercadería",
      texto:"Al recibir un pedido se registra cada lote. Primero el producto: una foto al código de barras con el " +
            "celular, o se busca por nombre." },
    { cap:"Recibir y vender", vista:"cargar", modo:"recibir", sel:"#paso2", titulo:"La fecha, con una foto",
      texto:"Una foto a la fecha impresa en el envase y la IA la lee. Si no está segura, pide confirmarla mirando " +
            "el envase. Después va la cantidad, y listo: unos segundos por lote." },
    { cap:"Recibir y vender", vista:"cargar", modo:"vender", sel:"#ventaCaja", titulo:"Cada venta baja el stock",
      texto:"Al vender, foto al código o búsqueda por nombre. El stock baja al tiro y del lote que vence primero, " +
            "así AlTiro sabe cuánto queda de cada uno. Si la caja exporta sus ventas, esto ni siquiera hace falta." },

    { cap:"Resultados", vista:"resultados", sel:"#resHeroe", titulo:"Lo botado, medido",
      texto:"Cuánto se botó a costo, día a día. Sale de lo que se registra al retirar lotes vencidos, y lo que vence " +
            "sin que nadie lo retire se suma solo, marcado como automático. En esta demo es un historial de ejemplo." },
    { cap:"Resultados", vista:"resultados", sel:".card:has(#enJuego)", titulo:"Lo que se puede salvar",
      texto:"Cuánta plata está en riesgo hoy y cuánto se evita siguiendo las recomendaciones. Lo evitado es una " +
            "estimación y se muestra como tal: AlTiro no infla sus resultados." },
    { cap:"Resultados", vista:"resultados", sel:".card:has(#resGraficoCat)", titulo:"Dónde se pierde más",
      texto:"Lo botado por categoría, para decidir qué pedir menos o con qué frecuencia." },

    { cap:"Mi local", vista:"catalogo", sel:"#ventas", titulo:"Funciona con tus datos",
      texto:"Se sube la planilla de ventas de la caja, o se anotan a mano. Con eso AlTiro aprende cuánto vendes de " +
            "cada producto según el día de la semana." },
    { cap:"Mi local", vista:"catalogo", sel:".card:has(#catTabla)", titulo:"Todo tu catálogo",
      texto:"Cada producto con los días que le quedan al lote que vence primero. Toca un producto para ver todos " +
            "sus lotes: los yogures que vencen mañana y los que vencen el otro mes." },

    { cap:"Listo", vista:"hoy", icono:true, titulo:"Así funciona AlTiro",
      texto:"Tú recibes y vendes; AlTiro vigila las fechas. Cada mañana te dice qué hacer y después mide cuánto " +
            "dejaste de botar.",
      puntos:["Registra lo que llega en «Recibir y vender».",
              "Sigue las tareas de «Hoy».",
              "Mira lo que se salvó en «Resultados»."],
      pista:"Es un local de ejemplo: prueba sin miedo, aprobando la primera tarea de «Hoy»." },
  ];

  // Capítulos para la barra de avance: nombre, primer paso y cuántos pasos tiene
  const CAPITULOS = PASOS.reduce((caps, p, n) => {
    const ultimo = caps[caps.length - 1];
    if (ultimo && ultimo.nombre === p.cap) ultimo.pasos++;
    else caps.push({ nombre:p.cap, desde:n, pasos:1 });
    return caps;
  }, []);

  const CLAVE = "altiro_recorrido";
  const MOVIL = matchMedia("(max-width: 640px)");
  let i = -1, foco = null, globo = null, objetivo = null, turno = 0, ancla = "abajo";

  function crear() {
    foco = document.createElement("div");
    foco.className = "recorrido-foco";
    globo = document.createElement("div");
    globo.className = "recorrido-globo";
    globo.setAttribute("role", "dialog");
    globo.setAttribute("aria-labelledby", "recorridoTitulo");
    globo.setAttribute("aria-live", "polite");
    document.body.append(foco, globo);
    // deslizar la tarjeta: a la izquierda avanza, a la derecha retrocede (la tarjeta acompaña un poco al dedo)
    let x0 = null, y0 = 0, deslizo = false;
    globo.addEventListener("click", e => {
      const b = e.target.closest("[data-recorrido]");
      if (!b || deslizo) return;
      ({ siguiente, atras, salir })[b.dataset.recorrido]?.();
    });
    globo.addEventListener("pointerdown", e => { x0 = e.clientX; y0 = e.clientY; deslizo = false; });
    globo.addEventListener("pointermove", e => {
      if (x0 === null) return;
      const dx = e.clientX - x0;
      if (deslizo || Math.abs(dx) > 8 && Math.abs(dx) > Math.abs(e.clientY - y0)) {
        deslizo = true;
        globo.classList.add("rc-arrastrando");
        globo.style.setProperty("--arrastre", `${dx * 0.35}px`);
      }
    });
    const soltar = e => {
      if (x0 === null) return;
      const dx = e.clientX - x0;
      x0 = null;
      globo.classList.remove("rc-arrastrando");
      globo.style.setProperty("--arrastre", "0px");
      if (deslizo && Math.abs(dx) > 50) (dx < 0 ? siguiente : atras)();
      setTimeout(() => (deslizo = false), 0);
    };
    globo.addEventListener("pointerup", soltar);
    globo.addEventListener("pointercancel", soltar);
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

  const esFijo = el => {
    for (; el; el = el.parentElement) if (getComputedStyle(el).position === "fixed") return true;
    return false;
  };
  const suave = () => (matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth");

  async function mostrar(n, dir = "adelante") {
    i = Math.max(0, Math.min(n, PASOS.length - 1));
    sessionStorage.setItem(CLAVE, String(i));
    const paso = PASOS[i], mio = ++turno;
    document.getElementById("portada")?.remove();   // si quedó la portada, el recorrido va primero
    document.documentElement.classList.remove("con-portada");
    if ((location.hash || "#hoy").slice(1) !== paso.vista) location.hash = paso.vista;
    if (paso.modo) mostrarModo(paso.modo);   // Recibir y vender: qué mitad de la pestaña mostrar
    globo.dataset.dir = dir;
    globo.innerHTML = Vistas.recorrido(paso, i, PASOS.length, CAPITULOS);
    objetivo = null;
    ubicar();
    if (paso.sel) {
      paso.antes?.();
      objetivo = await esperar(paso.sel);
      if (mio !== turno) return;               // se avanzó mientras esperaba
      if (objetivo) llevarAVista(objetivo);
      ubicar();
      setTimeout(() => mio === turno && ubicar(), 500);   // después del desplazamiento suave
    } else {
      scrollTo({ top:0, behavior:suave() });
    }
    $("[data-recorrido=siguiente]", globo)?.focus({ preventScroll:true });
  }

  // Desplaza la página para que lo iluminado quede a la vista y la tarjeta no lo tape
  function llevarAVista(el) {
    const r = el.getBoundingClientRect(), alto = globo.offsetHeight;
    if (MOVIL.matches) {
      if (esFijo(el)) { ancla = r.top + r.height / 2 > innerHeight / 2 ? "arriba" : "abajo"; return; }
      ancla = "abajo";
      const libre = innerHeight - alto - 34;   // lo que queda sobre la tarjeta
      const arriba = r.height + 24 <= libre ? (libre - r.height) / 2 : 14;
      scrollTo({ top:scrollY + r.top - arriba, behavior:suave() });
      return;
    }
    if (esFijo(el)) return;
    const cabe = r.height + alto + 48 <= innerHeight;   // si cabe junto a la tarjeta, al centro; si no, arriba
    scrollTo({ top:scrollY + r.top - (cabe ? Math.max(12, (innerHeight - r.height - alto - 24) / 2) : 12),
               behavior:suave() });
  }

  function ubicar() {
    if (i < 0) return;
    globo.hidden = foco.hidden = false;
    const centro = !objetivo || !objetivo.offsetHeight;
    globo.classList.toggle("recorrido-centro", centro);
    foco.classList.toggle("recorrido-todo", centro);
    globo.classList.remove("rc-abajo", "rc-arriba");
    if (centro) { globo.style.left = globo.style.top = ""; return; }
    const r = objetivo.getBoundingClientRect(), m = 6;
    Object.assign(foco.style, { left:r.left - m + "px", top:r.top - m + "px",
                                width:r.width + 2 * m + "px", height:r.height + 2 * m + "px" });
    const alto = globo.offsetHeight, ancho = globo.offsetWidth;
    if (MOVIL.matches) {                       // anclada abajo o arriba, de borde a borde
      globo.style.left = globo.style.top = "";
      globo.classList.add(ancla === "arriba" ? "rc-arriba" : "rc-abajo");
      // lo iluminado nunca queda debajo de la tarjeta: se ilumina solo lo que se ve
      if (ancla === "abajo") {
        const tope = innerHeight - alto - 20;
        if (r.bottom + m > tope) foco.style.height = Math.max(40, tope - (r.top - m)) + "px";
      } else {
        const piso = alto + 20;
        if (r.top - m < piso) { foco.style.top = piso + "px"; foco.style.height = Math.max(40, r.bottom + m - piso) + "px"; }
      }
      return;
    }
    const abajo = r.bottom + m + 14, arriba = r.top - m - 14 - alto;
    const top = abajo + alto < innerHeight ? abajo : arriba > 0 ? arriba : innerHeight - alto - 12;
    globo.style.top = Math.max(12, top) + "px";
    globo.style.left = Math.max(12, Math.min(r.left, innerWidth - ancho - 12)) + "px";
    // parte más alta que la pantalla: se ilumina solo lo que queda sobre la tarjeta, para que nunca la tape
    const tope = Math.max(12, top) - 10;
    if (top > r.top && r.bottom + m > tope) foco.style.height = Math.max(40, tope - (r.top - m)) + "px";
  }

  const siguiente = () => (i < PASOS.length - 1 ? mostrar(i + 1, "adelante") : salir());
  const atras = () => i > 0 && mostrar(i - 1, "atras");

  function salir() {
    i = -1; turno++;
    sessionStorage.removeItem(CLAVE);
    globo.classList.add("rc-saliendo");
    foco.classList.add("rc-saliendo");
    setTimeout(() => {
      if (i >= 0) return;                      // se volvió a abrir mientras se cerraba
      globo.hidden = foco.hidden = true;
      globo.classList.remove("rc-saliendo");
      foco.classList.remove("rc-saliendo");
    }, 250);
    if ((location.hash || "#hoy") !== "#hoy") location.hash = "hoy";
    scrollTo({ top:0, behavior:suave() });
  }

  function iniciar(desde = 0) {
    if (!globo) crear();
    globo.classList.remove("rc-saliendo");
    foco.classList.remove("rc-saliendo");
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
