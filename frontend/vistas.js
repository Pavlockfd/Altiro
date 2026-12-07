// ============================================================================================================
// VISTAS: cómo se VE cada pieza de AlTiro. Solo arman HTML a partir de datos; no llaman a la API ni deciden nada.
//
// Se puede cambiar libremente: etiquetas HTML, clases, textos de ayuda, orden visual, íconos, gráficos.
// NO cambiar (la lógica de app.js / comun.js depende de esto; ver CONTRATO.md):
//   - los atributos data-accion="..." y data-* que se leen (data-lote, data-tipo, data-decision, data-id)
//   - las clases que empiezan con "js-" (son ganchos de la lógica, no de estilo)
//   - que todo texto que viene de datos pase por esc()  (evita que un nombre o texto de la IA inyecte HTML)
// ============================================================================================================

const pl = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;   // "1 lote" / "3 lotes"
const clp = n => "$" + Math.round(n || 0).toLocaleString("es-CL");
const mayus = s => s ? s[0].toUpperCase() + s.slice(1) : "";
const fechaCorta = iso => new Date(iso + "T12:00").toLocaleDateString("es-CL", { day:"numeric", month:"short" }).replace(".", "");
const NIVEL_TEXTO = { vencido:"vencido", rojo:"urgente", amarillo:"atención", verde:"a tiempo" };
const ACCION_TEXTO = { descuento:"Descuento", pack:"Pack", aviso:"Aviso", retirar:"Retirar" };

// Íconos de línea (sin emojis). Todos decorativos: el texto de al lado dice lo mismo.
const icono = (trazo, { tam = 18, grosor = 2.2, clase = "" } = {}) =>
  `<svg class="ico ${clase}" width="${tam}" height="${tam}" viewBox="0 0 24 24" fill="none" stroke="currentColor"
    stroke-width="${grosor}" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${trazo}</svg>`;
const ICONO = {
  flecha:   icono('<path d="M5 12h14M13 6l6 6-6 6"/>', { tam:22, grosor:2.4, clase:"flecha" }),
  flechaGris: icono('<path d="M5 12h14M13 6l6 6-6 6"/>', { tam:26, clase:"flecha-gris" }),
  vencido:  icono('<rect x="4" y="4" width="16" height="16" rx="2.5"/><path d="M9.5 9.5l5 5M14.5 9.5l-5 5"/>', { tam:15, grosor:2.8, clase:"ico-vencido" }),
  rojo:     icono('<circle cx="12" cy="12" r="9.5"/><path d="M12 7v6M12 16.5v.5"/>', { tam:15, grosor:3, clase:"ico-rojo" }),
  amarillo: icono('<path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17v.5"/>', { tam:15, grosor:3, clase:"ico-amarillo" }),
  verde:    icono('<path d="M4 12.5l5 5L20 6.5"/>', { tam:15, grosor:3.2, clase:"ico-verde" }),
  hecho:    icono('<path d="M5 12.5l4.5 4.5L19 7.5"/>', { tam:16, grosor:3, clase:"ico-verde" }),
  atencion: icono('<path d="M12 3l9.5 17h-19z"/><path d="M12 10v4M12 17v.5"/>', { tam:18, grosor:2.6, clase:"ico-amarillo" }),
  info:     icono('<circle cx="12" cy="12" r="9.5"/><path d="M12 11v6M12 7.5v.5"/>', { tam:17 }),
  lupa:     icono('<circle cx="11" cy="11" r="6"/><path d="M15.5 15.5L20 20M11 8.5v5M8.5 11h5"/>', { tam:18, clase:"lupa" }),
  codigo:   icono('<path d="M3.5 8V5.5h3M17.5 5.5h3V8M3.5 16v2.5h3M17.5 18.5h3V16"/><path d="M8 9v6M11 9v6M14 9v6M17 9v6"/>', { tam:22, grosor:2 }),
  porque:   icono('<circle cx="12" cy="12" r="9.5"/><path d="M12 11v6M12 7.5v.5"/>', { tam:17 }),
  comparar: icono('<path d="M9 6h11M9 12h11M9 18h11M4 6h.5M4 12h.5M4 18h.5"/>', { tam:17 }),
  contar:   icono('<path d="M5 9h14M5 15h14M10 4l-2 16M16 4l-2 16"/>', { tam:17 }),
  tarde:    icono('<circle cx="12" cy="12" r="9.5"/><path d="M12 7v5l3.2 2"/>', { tam:18 }),
  no:       icono('<path d="M6 6l12 12M18 6L6 18"/>', { tam:17, grosor:2.4 }),
};

// Unidades de un lote: cuántas se venden solas, cuántas salva la acción y cuántas se botarían (misma cuenta en
// la cifra grande y en la barra). a: la acción recomendada, solo si cambia lo que se vende (descuento o pack).
const unidadesLote = (l, a) => {
  const total = Math.max(1, l.cantidad), vende = Math.min(total, Math.round(l.venta_esperada || 0));
  const salva = a && a.unidades_rescatadas ? Math.min(total - vende, Math.round(a.unidades_rescatadas)) : 0;
  return { total, vende, salva, sinNada:total - vende, conAccion:total - vende - salva };
};

// Cabecera de una tarea: estado con forma y color (nunca solo color). "Más tarde" va abajo, en la base.
const cabTarea = (nivel, cuando) => `
  <div class="tarea-cab">
    <span class="tarea-estado"><span class="tag ${nivel}">${mayus(NIVEL_TEXTO[nivel])}</span>${cuando
      ? `<span class="tarea-cuando">· ${esc(cuando)}</span>` : ""}</span>
  </div>`;
const botonPrincipal = (atributos, texto) =>
  `<button class="btn btn-principal" ${atributos}><span>${texto}</span>${ICONO.flecha}</button>`;
// Bajo el botón principal: las otras salidas, como botones con borde y al alcance del pulgar
const botonesBase = (...botones) => `<div class="base-botones">${botones.filter(Boolean).join("")}</div>`;
const botonMasTarde = `<button class="btn btn-borde" data-accion="saltar">${ICONO.tarde}Más tarde</button>`;
// La pegatina de oferta (descuento o pack): el % menos, como la que se pega a lo que está por vencer.
// Repite lo que dice el texto de la recomendación, por eso el lector de pantalla la salta.
const pegatina = a => (["descuento", "pack"].includes(a.tipo) && a.descuento)
  ? `<span class="pegatina" aria-hidden="true"><b>−${Math.round(a.descuento * 100)}%</b><span>${a.tipo === "pack" ? "en pack" : "solo estas"}</span></span>`
  : "";

// rótulo de cada columna de un gráfico por día: con muchos días, uno por semana y el último (si no, se pisan)
const etiquetaDia = n => (d, i) => n <= 14 ? (i === 0 || i === n - 1 ? fechaCorta(d.fecha) : new Date(d.fecha + "T12:00").getDate())
  : i === 0 || i === n - 1 ? fechaCorta(d.fecha) : i % 7 === 0 && n - 1 - i >= 3 ? new Date(d.fecha + "T12:00").getDate() : "";

const Vistas = {
  // ---------------------------------------------------------------- comunes
  mensaje: (tipo, html) => `<div class="${tipo}">${html}</div>`,          // tipo: ok | info | alerta | error
  cargando: texto => `<p class="leido">${esc(texto)}</p>`,

  franjaPrueba: partes => `<span>Modo demo · ${partes.join(" · ")}</span>
    <span class="franja-enlaces"><a href="/demo">Cambiar</a></span>`,

  // Globo del recorrido guiado (recorrido.js). Botones: data-recorrido = atras | siguiente | salir
  // Tarjeta del recorrido guiado. caps: [{ nombre, desde, pasos }]; la barra de avance tiene un tramo por capítulo.
  // Botones: data-recorrido = atras | siguiente | salir
  recorrido: (paso, i, total, caps) => {
    const ultimo = i === total - 1;
    const tramos = caps.map(c => {
      const hechos = Math.max(0, Math.min(c.pasos, i - c.desde + 1));
      return `<span class="rc-tramo" style="flex-grow:${c.pasos}"><i style="width:${Math.round(hechos / c.pasos * 100)}%"></i></span>`;
    }).join("");
    return `
    <div class="rc-cabeza">
      <span class="rc-cap">${esc(paso.cap)}</span><span class="rc-num">${i + 1} de ${total}</span>
      <button type="button" class="rc-cerrar" data-recorrido="salir" aria-label="Salir del recorrido">
        ${icono('<path d="M6 6l12 12M18 6L6 18"/>', { tam:16, grosor:2.6 })}</button>
    </div>
    <div class="rc-avance" role="progressbar" aria-label="Avance del recorrido" aria-valuemin="1"
      aria-valuemax="${total}" aria-valuenow="${i + 1}">${tramos}</div>
    <div class="rc-cuerpo">
      ${paso.icono ? `<img class="rc-icono" src="/static/marca/simbolo.svg" alt="" width="56" height="56">` : ""}
      <h3 id="recorridoTitulo">${esc(paso.titulo)}</h3>
      <p class="rc-texto">${esc(paso.texto)}</p>
      ${paso.puntos ? `<ol class="rc-puntos">${paso.puntos.map((t, n) =>
        `<li><span class="rc-n" aria-hidden="true">${n + 1}</span><span>${esc(t)}</span></li>`).join("")}</ol>` : ""}
      ${paso.pista ? `<p class="rc-pista">${esc(paso.pista)}</p>` : ""}
    </div>
    <div class="rc-pie">
      ${i > 0 ? `<button type="button" class="rc-atras" data-recorrido="atras">
        ${icono('<path d="M15 6l-6 6 6 6"/>', { tam:18, grosor:2.4 })}Atrás</button>` : ""}
      <button type="button" class="rc-siguiente" data-recorrido="siguiente">
        <span>${ultimo ? "Probar ahora" : i === 0 ? "Empezar" : "Siguiente"}</span>${ICONO.flecha}</button>
    </div>`;
  },

  // ---------------------------------------------------------------- HOY: resumen
  kpis: s => `
    ${s.lotes_vencidos ? `<div class="kpi kpi-vencido"><b>${s.unidades_a_retirar} u.</b><span>vencidas para retirar hoy (${pl(s.lotes_vencidos, "lote", "lotes")})</span></div>` : ""}
    <div class="kpi"><b>${s.lotes_rojos}</b><span>lotes urgentes hoy</span></div>
    <div class="kpi"><b>${s.lotes_en_riesgo}</b><span>lotes en riesgo de ${s.lotes_analizados}</span></div>
    <div class="kpi"><b>${clp(s.merma_estimada_sin_accion)}</b><span>se perdería a costo si no se hace nada*</span></div>
    <div class="kpi"><b>${clp(s.merma_evitable)}</b><span>de esa pérdida se evita con los descuentos sugeridos*</span></div>
    <p class="nota-kpi">* ${esc(s.supuesto)} Los descuentos dejan ${clp(s.ganancia_neta_descuentos)} más en caja que
      no hacer nada, ya descontado lo que se deja de cobrar a lo que igual se iba a vender.</p>`,

  // ---------------------------------------------------------------- GRÁFICOS (HTML simple, sin librerías)
  // Reglas: cada gráfico responde UNA pregunta; los colores nunca van solos (siempre leyenda o texto); todo dato
  // del gráfico también está en texto o en una tabla. data-tip = texto del globo al pasar el dedo o el mouse.

  // Cifra grande de la tarea: cuántas se botarían sin hacer nada y con la recomendación (estimado)
  cifrasLote: u => !u.sinNada ? "" : `
    <div class="cifras" role="img" aria-label="Se botarían, estimado: ${u.sinNada} si no haces nada${u.salva
      ? `, ${u.conAccion} con la recomendación` : ""}">
      <span class="cifras-titulo">Se botarían (estimado)</span>
      <div class="cifras-fila">
        <span class="cifra"><b class="cifra-mala">${u.sinNada}</b><span>Si no haces nada</span></span>
        ${u.salva ? `${ICONO.flechaGris}<span class="cifra"><b>${u.conAccion}</b><span>Con la recomendación</span></span>` : ""}
      </div>
    </div>`,

  // Las unidades del lote como cuadritos, uno por unidad (en lotes grandes, uno cada 2, 5, 10…): las que se venden
  // solas, las que salvas con la recomendación y las que igual se botarían. La clave lleva las cifras.
  // extra: HTML a la derecha del título (ej. el botón para contar).
  barraLote: (l, a, extra = "") => {
    const { total, vende, salva } = unidadesLote(l, a);
    const bota = total - vende - salva;
    const cada = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find(k => total / k <= 60) || Math.ceil(total / 60);
    const cuantos = v => (v > 0 ? Math.max(1, Math.round(v / cada)) : 0);
    const partes = [[vende, "seg-vende", "se venden solas"], [salva, "seg-salva", "las salvas"],
                    [bota, "seg-bota", salva ? "igual se botarían" : "se botarían"]].filter(p => p[0] > 0);
    return `<figure class="barra-lote">
      <figcaption class="bl-cab"><b>Tus ${total} unidades${salva ? ", con la recomendación" : ""}</b>${extra}</figcaption>
      <div class="cuadritos" role="img" aria-label="Tus ${total} unidades${salva ? ", con la recomendación" : ""}: ${partes.map(p => `${p[0]} ${p[2]}`).join(", ")}">
        ${partes.map(p => `<i class="cu ${p[1]}"></i>`.repeat(cuantos(p[0]))).join("")}</div>
      <div class="leyenda">${partes.map(p => `<span><i class="sw ${p[1]}"></i><b>${p[0]}</b> ${p[2]}</span>`).join("")}</div>
      ${cada > 1 ? `<p class="cu-nota">Cada cuadrito son ${cada} unidades.</p>` : ""}</figure>`;
  },

  // Estado de la tienda: cuántos lotes hay en cada situación (cifra, forma y texto; nunca solo color).
  // c: { vencido, rojo, amarillo, verde }
  estadoTienda: c => {
    const total = c.vencido + c.rojo + c.amarillo + c.verde;
    if (!total) return "";
    // cada palabra con mayúscula inicial: son rótulos cortos, como los de un tablero
    const nombre = { vencido:["Para Retirar", "Para Retirar"], rojo:["Urgente", "Urgentes"],
                     amarillo:["Atención", "Atención"], verde:["Bien", "Bien"] };
    const partes = ["vencido", "rojo", "amarillo", "verde"].filter(k => c[k]);
    return `<section class="card estado-tienda" aria-label="Estado de tu tienda">
      <h3 class="et-titulo">Tu Tienda <span>· ${pl(total, "Lote", "Lotes")}</span></h3>
      <div class="et-barra" aria-hidden="true">${partes.map(k => `<i class="et-${k}" style="flex-grow:${c[k]}"></i>`).join("")}</div>
      <ul class="et-cuentas">${partes.map(k => {
        const texto = nombre[k][c[k] === 1 ? 0 : 1];
        return `<li tabindex="0" data-tip="${pl(c[k], "lote", "lotes")}: ${texto.toLowerCase()}"><b>${c[k]}</b><span>${ICONO[k]}${texto}</span></li>`;
      }).join("")}</ul>
    </section>`;
  },

  // Columnas simples (una sola serie). d: [{ etiqueta, valor, tip, id, destacada, leer }]. todas: rotular cada
  // columna. corto: cómo se escribe la cifra sobre la columna (formato: la del globo y la lectura de pantalla).
  columnas: (d, { formato = v => v, corto = formato, todas = true, clase = "" } = {}) => {
    const max = Math.max(1, ...d.map(x => x.valor));
    const mayor = d.reduce((m, x) => (x.valor > m.valor ? x : m), d[0] || { valor:0 });
    // Grupo (no imagen): cada columna es un botón que se puede enfocar, así que lleva su propio nombre
    return `<div class="columnas ${clase}" role="group" aria-label="${d.map(x => `${esc(x.leer ?? x.etiqueta)}: ${esc(formato(x.valor))}`).join(", ")}">
      ${d.map((x, i) => { const tip = esc(x.tip || `${x.leer ?? x.etiqueta}: ${formato(x.valor)}`);
        return `<button type="button" class="col ${x.destacada ? "destacada" : ""}" ${x.id ? `data-accion="ver-dia" data-id="${esc(x.id)}"` : ""}
          data-tip="${tip}" aria-label="${tip}">
          <span class="col-valor ${x.valor ? "" : "cero"}">${todas || (x.valor && x === mayor) ? esc(corto(x.valor)) : ""}</span>
          ${x.valor ? `<span class="col-barra" style="height:${Math.max(4, Math.round(100 * x.valor / max))}%;--i:${i}"></span>` : ""}
          <span class="col-etq">${esc(x.etiqueta)}</span></button>`; }).join("")}</div>`;
  },

  // Barras horizontales ordenadas (nombre · barra · cifra), una sola serie.
  barrasOrdenadas: (d, formato = v => v) => {
    const max = Math.max(1, ...d.map(x => x.valor));
    return `<div class="barras-ord">${d.map((x, i) => `<div class="bo-fila" tabindex="0" data-tip="${esc(x.tip || `${x.nombre}: ${formato(x.valor)}`)}">
        <span class="bo-nombre">${esc(x.nombre)}</span>
        <span class="bo-pista"><span class="bo-barra" style="width:${Math.max(2, Math.round(100 * x.valor / max))}%;--i:${i}"></span></span>
        <span class="bo-cifra">${esc(formato(x.valor))}</span></div>`).join("")}</div>`;
  },

  // Medidor: parte de un total (ej. cuánto de la pérdida evitan las acciones). nota: el supuesto, si es estimado.
  medidor: (parte, total, texto, nota = "") => {
    const pct = total ? Math.round(100 * parte / total) : 0;
    return `<div class="medidor" role="img" aria-label="${nota ? "Estimado: " : ""}${pct}% ${esc(texto)}">
      <div class="med-pista"><span class="med-relleno ${nota ? "estimado" : ""}" style="width:${pct}%"></span></div>
      <p class="med-texto"><b>${pct}%</b> ${esc(texto)}</p>
      ${nota ? `<p class="med-nota"><i class="sw estimado"></i><span>${esc(nota)}</span></p>` : ""}</div>`;
  },

  // HOY: lo que vence en los próximos 7 días, como un calendario de bolsillo. Cada día es un botón que muestra
  // qué productos son. Unidades en rojo relleno = ese día vence algo urgente (lo dice la clave y cada botón).
  semana: dias => `<section class="card semana">
      <h3>Lo que vence esta semana</h3>
      <p class="leido semana-clave">Toca un día para ver qué vence · <span><i class="sw sw-urgente"></i>con algo urgente</span></p>
      <div class="dias">${dias.map((x, i) => {
        const f = new Date(x.id + "T12:00");
        const sem = i === 0 ? "hoy" : f.toLocaleDateString("es-CL", { weekday:"short" }).replace(".", "");
        return `<button type="button" class="col dia${i === 0 ? " es-hoy" : ""}${x.destacada ? " destacada" : ""}"
            data-accion="ver-dia" data-id="${esc(x.id)}" data-tip="${esc(x.tip)}"
            aria-label="${esc(fechaLarga(x.id))}: ${x.valor ? `${x.valor} unidades${x.destacada ? ", algo urgente" : ""}` : "no vence nada"}">
          <span class="dia-sem">${esc(sem)}</span><span class="dia-num">${f.getDate()}</span>
          <span class="dia-u${x.valor ? "" : " cero"}">${x.valor || "–"}</span></button>`;
      }).join("")}</div>
      <div class="js-dia-detalle" aria-live="polite"></div>
    </section>`,
  detalleDia: (titulo, lotes) => lotes.length ? `<div class="dia-detalle"><b>${esc(titulo)}</b>
      <ul>${lotes.map(l => `<li><span class="tag ${l.nivel}">${mayus(NIVEL_TEXTO[l.nivel])}</span>
        <span>${esc(l.nombre)} · ${Vistas.stock(l)}</span></li>`).join("")}</ul></div>`
    : `<p class="leido dia-detalle">${esc(titulo)}: no vence nada.</p>`,

  // RESULTADOS: cifra principal y gráficos
  resHeroe: (r, dias) => {
    const m = r.merma_real;
    return (r.historial_ejemplo ? `<p class="aviso-ejemplo">${ICONO.info}<span><b>Historial de ejemplo (sintético):</b>
      muestra cómo se ve esta pantalla con 4 semanas de uso. No son resultados medidos. Se quita en
      <a href="/demo">Modo demo</a>.</span></p>` : "") +
    `<div class="heroe">
      <span class="heroe-etq">Botado en ${dias === 7 ? "los últimos 7 días" : "las últimas 4 semanas"}</span>
      <span class="heroe-valor">${clp(m.costo_botado)}</span>
      <span class="heroe-sub">${pl(m.unidades_botadas, "unidad", "unidades")} a costo · ${pl(m.lotes_retirados, "lote retirado", "lotes retirados")}${
        m.lotes_vencidos_sin_retirar ? ` · ${pl(m.lotes_vencidos_sin_retirar, "vencido sin retirar", "vencidos sin retirar")}` : ""}</span>
      ${m.lotes_vencidos_sin_retirar ? `<span class="heroe-nota">Incluye ${clp(m.costo_automatico)} de lo que venció sin
        venderse, contado solo. Al retirarlo desde «Hoy» se ajusta a lo que de verdad se botó o donó.</span>` : ""}
    </div>`;
  },
  resGraficoDias: serie => {
    if (!serie.some(d => d.costo_botado))
      return `<p class="vacio">Aún no hay retiros en este período. Cuando retires un producto vencido desde «Hoy», aparece aquí.</p>`;
    const max = Math.max(...serie.map(d => d.costo_botado)), etiqueta = etiquetaDia(serie.length);
    return `<p class="graf-max">máx. ${clp(max)}</p>` +
      Vistas.columnas(serie.map((d, i) => ({ etiqueta:etiqueta(d, i), leer:fechaLarga(d.fecha), valor:d.costo_botado,
        tip:`${fechaLarga(d.fecha)}: ${clp(d.costo_botado)} botado (${d.botadas} u.${d.botadas_automaticas
          ? `, ${d.botadas_automaticas} vencidas sin retirar` : ""}) · ${d.acciones_aprobadas} acciones` })),
        { formato:clp, todas:false, clase:"densas rojo" });
  },
  // Lo que AlTiro ayudó a salvar: lo que el motor estimó al aprobar cada acción (no es lo medido; lo medido es lo botado)
  resSalvado: (r, dias) => {
    const a = r.acciones;
    if (!a.aprobadas || !a.merma_evitada_estimada)
      return `<p class="vacio">Aún no apruebas acciones en este período. Cuando apruebes un descuento, un pack o un aviso
        en «Hoy», lo que evitas botar aparece aquí.</p>`;
    const serie = r.serie, max = Math.max(...serie.map(d => d.merma_evitada)), etiqueta = etiquetaDia(serie.length);
    return `<div class="heroe heroe-salvado">
        <span class="heroe-etq">Evitaste botar en ${dias === 7 ? "los últimos 7 días" : "las últimas 4 semanas"}</span>
        <span class="heroe-valor">${clp(a.merma_evitada_estimada)}</span>
        <span class="heroe-sub">${pl(a.aprobadas, "acción aprobada", "acciones aprobadas")}${a.ganancia_neta_estimada > 0
          ? ` · <b>${clp(a.ganancia_neta_estimada)} más en caja</b> que sin hacer nada` : ""}</span>
      </div>
      <h3 class="graf-titulo">Lo salvado, día a día</h3>
      <p class="graf-max">máx. ${clp(max)}</p>` +
      Vistas.columnas(serie.map((d, i) => ({ etiqueta:etiqueta(d, i), leer:fechaLarga(d.fecha), valor:d.merma_evitada,
        tip:`${fechaLarga(d.fecha)}: ${clp(d.merma_evitada)} evitado · ${pl(d.acciones_aprobadas, "acción", "acciones")}` })),
        { formato:clp, todas:false, clase:"densas verde" }) +
      `<p class="leido graf-nota">Estimado por AlTiro al aprobar cada acción, con las ventas de cada producto. Lo medido es
        lo botado, más arriba.</p>`;
  },
  resSalvadoTabla: serie => {
    const dias = serie.filter(d => d.acciones_aprobadas);
    if (!dias.length) return `<p class="vacio">Sin acciones aprobadas en este período.</p>`;
    return `<div class="tabla-scroll"><table class="tabla"><thead><tr><th>Día</th><th>Acciones</th><th>Evitado</th>
      <th>Más en caja</th></tr></thead><tbody>${dias.map(d => `<tr><td>${esc(fechaLarga(d.fecha))}</td>
      <td>${d.acciones_aprobadas}</td><td>${clp(d.merma_evitada)}</td><td>${clp(d.ganancia_neta)}</td></tr>`).join("")}
      </tbody></table></div>`;
  },
  resGraficoCategorias: cats => cats.some(g => g.costo_botado)
    ? Vistas.barrasOrdenadas([...cats].filter(g => g.costo_botado).sort((a, b) => b.costo_botado - a.costo_botado)
        .map(g => ({ nombre:g.categoria, valor:g.costo_botado, tip:`${g.categoria}: ${clp(g.costo_botado)} (${g.botadas} u.)` })), clp)
    : `<p class="vacio">Sin retiros en este período.</p>`,
  enJuego: s => Vistas.medidor(s.merma_evitable, s.merma_estimada_sin_accion,
      `de la pérdida posible (${clp(s.merma_estimada_sin_accion)}) se evita con las acciones sugeridas.`, s.supuesto),

  // ---------------------------------------------------------------- HOY: bienvenida (primera vez)
  // d: { nombre (del local), productos (cuántos hay en la lista), ventasDias (días de ventas cargadas),
  //      demo (modo demo: trae ventas de ejemplo), primerLote (true si ya registró uno) }
  bienvenida: d => {
    const paso = (hecho, texto, boton) => `<li class="${hecho ? "hecho" : ""}">
      <span class="marca">${hecho ? ICONO.hecho : ""}</span><span><span class="solo-lector">${hecho ? "Hecho:" : "Pendiente:"}</span>
      ${texto}</span>${hecho ? "" : boton}</li>`;
    return `<article class="card bienvenida">
      <h2>Bienvenido a AlTiro</h2>
      <p>AlTiro te avisa qué productos no alcanzarás a vender antes de que venzan y te dice qué hacer para no botarlos.</p>
      <p><b>Para dejarlo listo, 4 pasos:</b></p>
      <ol class="checklist">
        ${paso(!!d.nombre, d.nombre ? `Tu local: <b>${esc(d.nombre)}</b>` : "Escribe el nombre de tu local (sale en los carteles y mensajes).",
               `<a class="btn btn-sec btn-chico" href="#catalogo">Escribirlo</a>`)}
        ${paso(d.productos > 0, d.productos ? `Tu lista: <b>${d.productos} productos</b>` : "Sube tu lista de productos (Excel o CSV).",
               `<a class="btn btn-sec btn-chico" href="#catalogo">Subir lista</a>`)}
        ${paso(d.ventasDias > 0 || d.demo, d.ventasDias ? `Tus ventas: <b>${pl(d.ventasDias, "día", "días")}</b>`
                 : d.demo ? "Tus ventas: las del minimarket de ejemplo" : "Sube las ventas de las últimas 4 semanas (la planilla de tu caja).",
               `<a class="btn btn-sec btn-chico" href="#catalogo">Subir ventas</a>`)}
        ${paso(d.primerLote, "Registra el primer producto que te llegue, con una foto de su fecha de vencimiento.",
               `<a class="btn btn-sec btn-chico" href="#cargar">Registrar</a>`)}
      </ol>
      <p><b>Después, cada mañana:</b> abre esta pantalla y sigue las tareas, una por una.</p>
      <button class="btn-link" data-accion="cerrar-bienvenida">Entendido, ocultar</button>
    </article>`;
  },

  // ---------------------------------------------------------------- HOY: guía del día (una tarea a la vez)
  // pendientes: tareas por hacer (sin contar las dejadas para más tarde); saltadas: las dejadas para más tarde.
  // Aquí va también el avance (Tarea X de N): X = hechas + 1 y N = hechas + pendientes + saltadas, igual que en app.js.
  guiaResumen: (pendientes, saltadas, minutos, hechas) => {
    const total = hechas + pendientes + saltadas;
    const barra = marcadas => {
      const aria = `role="progressbar" aria-label="Tareas de hoy" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${hechas}"`;
      return total > 30
        ? `<div class="avance avance-continuo" ${aria}><i style="width:${Math.round(100 * marcadas / total)}%"></i></div>`
        : `<div class="avance" ${aria}>${Array.from({ length:total }, (_, i) => `<i class="${i < marcadas ? "si" : ""}"></i>`).join("")}</div>`;
    };
    if (pendientes) return barra(hechas + 1) + `<p class="avance-texto">Tarea ${hechas + 1} de ${total} · unos ${minutos} min</p>`;
    if (saltadas) return barra(hechas) + `<p class="avance-texto">Te ${saltadas === 1 ? "queda 1 tarea" : `quedan ${saltadas} tareas`} que dejaste para más tarde.</p>`;
    if (hechas) return barra(total) + `<p class="avance-texto">Terminaste las tareas de hoy.</p>`;
    return `<p class="avance-texto">Hoy no hay nada urgente.</p>`;
  },
  guiaAvance: () => "",   // el avance ya se muestra arriba, en guiaResumen
  tituloLista: n => `Ver todo lo vencido y en riesgo en una lista (${n})`,

  tareaRetirar: l => `
    <article class="tarea vencido" data-lote="${esc(l.lote_id)}">
      <div class="tarea-info">
        ${cabTarea("vencido", l.vence_en)}
        <h3 class="tarea-titulo">${esc(l.nombre)}</h3>
        <p class="exp">${esc(l.explicacion)}</p>
        <div class="form-retiro">
          <label class="campo">Se botaron <input type="number" min="0" inputmode="numeric" class="js-botadas" placeholder="Ej. ${l.cantidad}"></label>
          <label class="campo">Se donaron <input type="number" min="0" inputmode="numeric" class="js-donadas" value="0"></label>
        </div>
      </div>
      <div class="base">
        <div class="js-salida"></div>
        <div class="base-texto">
          <p class="rec-titulo">Qué hacer</p>
          <p class="rec-texto">Sácalo de la góndola y anota cuántas se botaron.</p>
          <p class="rec-gana">Un producto vencido no se puede vender. Anota también cuántas se donaron, si fue el caso.</p>
        </div>
        <div class="base-acciones">
          ${botonPrincipal('data-accion="retirar"', "Listo, lo retiré")}
          ${botonesBase(`<button class="btn btn-borde" data-accion="ya-no-quedaban">Ya no quedaban</button>`, botonMasTarde)}
        </div>
      </div>
    </article>`,

  // opciones: acciones aún sin decidir (la primera es la recomendada); descartadas: cuántas ya se descartaron.
  // Arriba, lo que pasa (la cifra grande) y tres fichas a la vista: Por qué, Comparar y Contar.
  // Abajo, la base negra con la decisión: Sí (principal), No y Más tarde.
  // Las fichas Por qué y Comparar son desplegables; lo que muestran va debajo de la fila de fichas (app.css).
  tareaDecidir: (l, opciones, descartadas) => {
    const [rec, ...otras] = opciones;
    const conBarra = rec && ["descuento", "pack"].includes(rec.tipo) ? rec : null;
    const ficha = (clase, icono, texto) => `<details class="ficha-det ${clase}" name="tarea-mas">
      <summary class="ficha">${icono}${texto}</summary></details>`;
    return `
    <article class="tarea ${l.nivel}" data-lote="${esc(l.lote_id)}">
      <div class="tarea-info">
        ${cabTarea(l.nivel, l.vence_en)}
        <h3 class="tarea-titulo">${esc(l.nombre)}</h3>
        ${Vistas.cifrasLote(unidadesLote(l, conBarra))}
        <div class="fichas">
          ${ficha("det-porque", ICONO.porque, "Por qué")}
          ${otras.length ? ficha("det-comparar", ICONO.comparar, `Comparar (${opciones.length})`) : ""}
          <button class="ficha ficha-contar" data-accion="contar">${ICONO.contar}Contar</button>
        </div>
        <div class="panel panel-porque">
          <p class="exp">${esc(l.explicacion)} Vence el ${esc(fechaLarga(l.fecha_vencimiento))}.</p>
          ${Vistas.barraLote(l, conBarra)}
        </div>
        ${otras.length ? `<div class="panel panel-comparar">
          <p class="panel-titulo">Las ${opciones.length} opciones para ${esc(l.nombre)}</p>
          <ul class="opciones">${opciones.map((x, i) => Vistas.opcionComparar(x, i === 0)).join("")}</ul>
        </div>` : ""}
        <div class="js-conteo"></div>
      </div>
      ${rec ? Vistas.recomendacion(rec, otras, l, descartadas) : Vistas.sinAccion()}
    </article>`;
  },
  // Una opción en "Comparar": la recomendada solo se señala (se aprueba abajo); las otras se pueden elegir aquí.
  opcionComparar: (a, recomendada) => {
    const cifra = !a.merma_evitada ? ""
      : a.ganancia_neta > 0 ? `<small>Te quedan ${clp(a.ganancia_neta)} más en caja · evita botar unas ${a.unidades_rescatadas.toFixed(0)}</small>`
      : `<small>Evita botar unas ${a.unidades_rescatadas.toFixed(0)}</small>`;
    return `<li class="opcion ${recomendada ? "es-rec" : "acc"}" ${recomendada ? "" : `data-tipo="${esc(a.tipo)}"`}>
      <span class="op-texto"><span class="t">${ACCION_TEXTO[a.tipo] || esc(a.tipo)}</span>${esc(a.detalle)}${cifra}</span>
      ${recomendada ? `<span class="op-rec">Recomendada</span>`
        : `<button class="btn btn-sec btn-chico" data-decision="aprobada">Elegir esta</button>`}
    </li>`;
  },
  // La decisión: base negra con una sola acción principal; debajo, "No" y "Más tarde" como botones con borde.
  recomendacion: (a, otras = [], l = null, descartadas = 0) => {
    const si = { descuento:"Sí, aplicar el descuento", pack:"Sí, armar el pack", aviso:"Sí, preparar el aviso" };
    const gana = !a.merma_evitada ? ""
      : a.ganancia_neta > 0 ? `<p class="rec-gana">Te quedan <b>${clp(a.ganancia_neta)} más en caja</b> que si no haces nada.</p>`
      : `<p class="rec-gana">Así evitas botar unas ${a.unidades_rescatadas.toFixed(0)}.</p>`;
    // bajada (celular): queda solo una línea con lo esencial; se sube tocándola o deslizando hacia arriba
    const corto = `${ACCION_TEXTO[a.tipo] || esc(a.tipo)}${["descuento", "pack"].includes(a.tipo) && a.descuento
      ? ` −${Math.round(a.descuento * 100)}%` : ""}${l ? ` · ${esc(l.nombre)}` : ""}`;
    return `
    <div class="base acc recomendada" data-tipo="${esc(a.tipo)}">
      <button type="button" class="base-asa" data-accion="plegar-base" aria-expanded="true"
        aria-label="Bajar la recomendación"><span class="base-asa-raya"></span></button>
      ${pegatina(a)}
      <div class="js-salida"></div>
      <div class="base-texto">
        <p class="rec-titulo">${descartadas ? "Descartaste la opción anterior. Te recomiendo esta otra" : "Te recomiendo"}</p>
        <p class="rec-corto"><span class="rec-corto-txt">${corto}</span><span class="rec-ver">Ver ${ICONO.flecha}</span></p>
        <p class="rec-texto">${esc(a.detalle)}</p>
        ${gana}
      </div>
      <div class="base-acciones">
        ${botonPrincipal('data-decision="aprobada"', si[a.tipo] || "Sí")}
        ${botonesBase(`<button class="btn btn-borde" data-decision="descartada">${ICONO.no}${otras.length ? "No, otra opción" : "No, dejarlo así"}</button>`,
                      botonMasTarde)}
      </div>
    </div>`;
  },
  sinAccion: () => `
    <div class="base">
      <div class="js-salida"></div>
      <div class="base-texto">
        <p class="rec-titulo">Qué hacer</p>
        <p class="rec-texto">Ponlo adelante en la góndola para que se venda primero.</p>
      </div>
      <div class="base-acciones">
        ${botonPrincipal('data-accion="revisado"', "Listo")}
        ${botonesBase(botonMasTarde)}
      </div>
    </div>`,

  // Después de aprobar: los pasos concretos que siguen. p: piezas (cartel, whatsapp)
  siguientePaso: (p, lote, tipo, dia) => {
    const hecho = { descuento:"Descuento aprobado", pack:"Pack aprobado", aviso:"Aviso listo" };
    const urlCartel = `/cartel?lote=${encodeURIComponent(lote.lote_id)}&tipo=${encodeURIComponent(tipo)}&hoy=${encodeURIComponent(dia || "")}`;
    const pasos = [];
    if (p.cartel) pasos.push(`Imprime el cartel y ponlo junto a <b>${esc(lote.nombre)}</b>.
      <a class="btn btn-sec btn-chico" target="_blank" href="${urlCartel}">Imprimir cartel</a>`);
    if (tipo === "descuento") pasos.push(`Cobra el precio nuevo solo a las unidades de <b>${esc(lote.nombre)}</b> que vencen el
      ${esc(fechaLarga(lote.fecha_vencimiento))} (cámbialo en la caja o con una etiqueta). Las demás siguen a precio normal.`);
    if (tipo === "pack") pasos.push("Junta los dos productos (con cinta o en una bolsa) y cobra el precio del pack.");
    if (p.whatsapp) pasos.push(`${tipo === "aviso" ? "Envía" : "Si quieres, envía"} el aviso a tus clientes suscritos.
      <a class="btn btn-sec btn-chico" target="_blank" rel="noopener" href="${esc(enlaceWhatsApp(p.whatsapp))}">Abrir WhatsApp</a>
      <small>Elige tu lista de difusión: solo quienes aceptaron recibir avisos.</small>
      <details><summary>Ver el mensaje</summary><pre>${esc(p.whatsapp)}</pre></details>`);
    return `
    <article class="tarea hecha">
      <div class="tarea-info">
        <div class="tarea-cab"><span class="tarea-estado tarea-ok">${ICONO.hecho}<b>${hecho[tipo] || "Listo"}</b></span></div>
        <h3 class="tarea-titulo">${esc(lote.nombre)}</h3>
        <p class="pasos-titulo">Ahora haz esto:</p>
        <ol class="pasos-tarea">${pasos.map(x => `<li>${x}</li>`).join("")}</ol>
      </div>
      <div class="base">
        <div class="base-acciones">${botonPrincipal('data-accion="siguiente-tarea"', "Listo, siguiente tarea")}</div>
      </div>
    </article>`;
  },

  guiaFin: (hechas, saltadas) => `
    <article class="tarea fin">
      <div class="tarea-info">
        <span class="fin-marca">${icono('<path d="M5 12.5l4.5 4.5L19 7.5"/>', { tam:30, grosor:2.8 })}</span>
        <h3 class="tarea-titulo">${saltadas ? "Casi listo" : hechas ? "¡Listo por hoy!" : "Hoy no hay nada urgente"}</h3>
        <p class="fin-texto">${hechas ? `Resolviste ${pl(hechas, "tarea", "tareas")}. ` : ""}AlTiro sigue vigilando tus productos.</p>
        ${saltadas ? `<div class="fin-saltadas"><p>Dejaste ${pl(saltadas, "tarea", "tareas")} para más tarde.</p>
          <button class="btn" data-accion="retomar">Retomarlas ahora</button></div>` : ""}
        <p class="pasos-titulo">¿Qué sigue?</p>
        <ul class="pasos-tarea sigue">
          <li>Cuando llegue mercadería, regístrala en <a href="#cargar">Recibir y vender</a>.</li>
          <li>Mañana vuelve a esta pantalla: AlTiro te tendrá las tareas del día.</li>
          <li>Para ver cuánto has dejado de botar, mira <a href="#resultados">Resultados</a>.</li>
        </ul>
      </div>
    </article>`,

  stock: l => l.stock_origen === "contado"
    ? `${l.cantidad} u. <small>(contadas)</small>`
    : `unas ${l.cantidad} u. <small>(estimado, de ${l.cantidad_inicial})</small>`,

  // ---------------------------------------------------------------- HOY: retirar vencidos
  tituloRetirar: n => `<h2>Retirar hoy</h2>
    <p class="ayuda">${n === 1 ? "Este lote venció" : `Estos ${n} lotes vencieron`}: sácalos de la góndola y registra
      qué pasó con las unidades. Así se mide la merma real.</p>`,

  loteVencido: l => `
    <article class="lote vencido" data-lote="${esc(l.lote_id)}">
      <div class="top"><strong>${esc(l.nombre)}</strong>
        <span><span class="tag vencido">${mayus(NIVEL_TEXTO.vencido)}</span><span class="tarea-cuando">· ${esc(l.vence_en)}</span></span></div>
      <div class="exp">${esc(l.explicacion)} <small>Lote ${esc(l.lote_id)}.</small></div>
      <div class="form-retiro">
        <label class="campo">Se botaron <input type="number" min="0" inputmode="numeric" class="js-botadas" placeholder="u."></label>
        <label class="campo">Se donaron <input type="number" min="0" inputmode="numeric" class="js-donadas" placeholder="u." value="0"></label>
      </div>
      <div class="botones">
        <button class="btn btn-chico" data-accion="retirar">Retirado</button>
        <button class="btn btn-sec btn-chico" data-accion="ya-no-quedaban">Ya no quedaban</button>
      </div>
      <div class="js-salida"></div>
    </article>`,

  // ---------------------------------------------------------------- HOY: lotes en riesgo
  loteEnRiesgo: l => `
    <article class="lote ${l.nivel}" data-lote="${esc(l.lote_id)}">
      <div class="top"><strong>${esc(l.nombre)}</strong>
        <span><span class="tag ${l.nivel}">${mayus(NIVEL_TEXTO[l.nivel])}</span><span class="tarea-cuando">· ${esc(l.vence_en)}
          (${esc(fechaLarga(l.fecha_vencimiento))})</span></span></div>
      <div class="exp">${esc(l.explicacion)}</div>
      ${l.acciones.map(a => Vistas.accion(a, l)).join("")}
      <div class="pie-lote"><span>${Vistas.stock(l)}</span> <button class="btn-link" data-accion="contar">Quedan…</button></div>
      <div class="js-conteo"></div>
      <div class="js-salida"></div>
    </article>`,

  // a.decision: lo que ya se decidió sobre esta acción (si existe). a.decision_vigente: sigue aplicando
  // (si mañana se sugiere otro precio, deja de estar vigente y se vuelve a preguntar).
  accion: (a, l) => {
    const d = a.decision, vigente = !!(d && a.decision_vigente), conPrecio = ["descuento", "pack"].includes(a.tipo);
    return `
    <div class="acc ${vigente ? "decidida" : ""}" data-tipo="${esc(a.tipo)}">
      <div class="acc-texto"><span class="t">${ACCION_TEXTO[a.tipo] || esc(a.tipo)}</span>${esc(a.detalle)}
        ${a.merma_evitada ? `<small>Evita botar unas ${a.unidades_rescatadas.toFixed(0)} u. (${clp(a.merma_evitada)} a costo)
          · deja ${clp(a.ganancia_neta)} más en caja que no hacer nada</small>` : ""}
        ${d && !vigente ? `<small>Antes se decidió con ${clp(d.precio_sugerido)}; hoy el precio sugerido cambió.</small>` : ""}</div>
      <div class="botones">${vigente ? Vistas.decisionTomada(d, conPrecio)
        : conPrecio
          ? `<button class="btn btn-chico" data-decision="aprobada">Aprobar</button>
             <button class="btn btn-sec btn-chico" data-decision="descartada">Descartar</button>`
          : `<button class="btn btn-sec btn-chico" data-decision="aprobada">${a.tipo === "aviso" ? "Preparar aviso" : "Marcar hecho"}</button>`}</div>
      ${vigente && d.piezas ? Vistas.piezas(d.piezas, l, a.tipo, d.hoy) : ""}
    </div>`;
  },
  decisionTomada: (d, conPrecio) => `<span class="decidido">${d.decision === "descartada" ? "" : ICONO.hecho}${
    d.decision === "descartada" ? "Descartada" : conPrecio ? "Aprobada" : "Hecho"} · ${esc(fechaLarga(d.hoy))}</span>`,

  sinRiesgo: () => `<div class="ok">No hay lotes en riesgo para este día.</div>`,

  // Lo que queda listo al aprobar: cartel (descuento, pack) y WhatsApp a suscritos (descuento, pack, aviso).
  // Nada se envía solo: los botones abren WhatsApp o el cartel.
  piezas: (p, lote, tipo, dia) => {
    const cartel = p.cartel ? `<div class="pieza"><b>Cartel</b><pre>${esc(p.cartel)}</pre>
        <a class="btn btn-sec btn-chico" target="_blank" href="/cartel?lote=${encodeURIComponent(lote.lote_id)}&tipo=${encodeURIComponent(tipo)}&hoy=${encodeURIComponent(dia || "")}">Imprimir cartel</a></div>` : "";
    const wsp = p.whatsapp ? `<div class="pieza"><b>WhatsApp a clientes suscritos</b><pre>${esc(p.whatsapp)}</pre>
        <a class="btn btn-sec btn-chico" target="_blank" rel="noopener" href="${esc(enlaceWhatsApp(p.whatsapp))}">Enviar por WhatsApp</a>
        <small>Elige tu lista de difusión de suscritos. Solo a quienes aceptaron recibir avisos.</small></div>` : "";
    return `<div class="piezas">${cartel}${wsp}</div>`;
  },
  decisionRegistrada: decision => Vistas.mensaje("ok", decision === "descartada" ? "Descartada." : "Registrada."),

  // ---------------------------------------------------------------- HOY: conteo "Quedan X" (lote abierto)
  formConteo: l => `
    <div class="form-conteo">
      <label class="campo">¿Cuántas unidades quedan de este lote?
        <input type="number" min="0" max="${l.cantidad_inicial}" inputmode="numeric" class="js-cantidad"
               placeholder="Ej. ${l.cantidad}"></label>
      <div class="botones">
        <button class="btn btn-chico" data-accion="guardar-conteo">Guardar</button>
        <button class="btn btn-sec btn-chico" data-accion="cancelar-conteo">Cancelar</button>
      </div>
      <small>Si cuentas 0, el lote se cierra como agotado.</small>
    </div>`,

  // ---------------------------------------------------------------- HOY: inventario completo
  tituloInventario: n => `Todo lo que tienes en la tienda (${pl(n, "lote", "lotes")})`,
  filaInventario: l => `
    <tr data-lote="${esc(l.lote_id)}">
      <td>${esc(l.nombre)}<br><small>lote ${esc(l.lote_id)}</small></td>
      <td>${Vistas.stock(l)}</td>
      <td><span class="tag ${l.nivel}">${mayus(NIVEL_TEXTO[l.nivel])}</span><br><small>${esc(l.vence_en)}</small></td>
      <td>${l.nivel === "vencido" ? "" : `<button class="btn-link" data-accion="contar">Quedan…</button>`}
        <div class="js-conteo"></div><div class="js-salida"></div></td>
    </tr>`,

  // ---------------------------------------------------------------- CARGAR LOTE
  // La foto va en miniatura a la izquierda (tocarla la amplía) y lo que leyó la IA a la derecha.
  fotoLeyendo: url => `<div class="lectura"><span class="foto-caja"><img class="foto-mini" src="${esc(url)}"
      alt="Foto de la fecha" data-accion="ampliar">${ICONO.lupa}</span>
    <span class="lectura-texto"><b>Leyendo la fecha…</b><span class="leido">Mientras, completa el producto y las unidades.</span></span></div>`,
  fotoError: (img, error) => `<div class="lectura"><span class="foto-caja">${img}${ICONO.lupa}</span>
    <span class="lectura-texto"><span class="lectura-error">${esc(error)}</span></span></div>`,
  fotoLeida: (img, r) => `<div class="lectura"><span class="foto-caja">${img}${ICONO.lupa}</span>
      <span class="lectura-texto">${r.texto_fecha
        ? `<span class="leido">La IA leyó:</span><b class="lectura-valor">«${esc(r.texto_fecha)}»</b>`
        : `<span>La IA no encontró una fecha de vencimiento en la foto.</span>`}</span></div>` +
    (r.aviso_simulacion ? Vistas.mensaje("info", esc(r.aviso_simulacion)) : "") +
    (r.modo === "ejemplo" ? Vistas.mensaje("info", esc(r.aviso)) : ""),

  avisosFecha: (ev, faltaProducto) =>
    (ev.alertas || []).map(a => `<p class="aviso-fecha">${ICONO.atencion}<span>${esc(a)}</span></p>`).join("") +
    (ev.info || []).map(a => `<p class="info-fecha">${ICONO.info}<span>${esc(a)}</span></p>`).join("") +
    (faltaProducto ? `<p class="info-fecha">${ICONO.info}<span>Al elegir el producto se revisa la fecha según su vida útil.</span></p>` : ""),
  etiquetaFecha: revisar => revisar
    ? "Escribe la fecha mirando el envase" : "Fecha de vencimiento <small>(compárala con el envase)</small>",
  falta: faltan => faltan.length ? "Falta: " + faltan.join(", ") + "." : "Todo listo.",
  errorCrear: msg => `<span class="error" style="display:block">${esc(msg)}</span>`,

  loteCreado: (r, p, cantidad, fecha) => `<div class="card lote-creado">
      <p class="lc-estado">${ICONO.hecho}<b>Registrado</b></p>
      <h3>${esc(p.nombre)}</h3>
      <p class="leido">${cantidad} u. · vence el ${esc(fechaLarga(fecha))} · lote ${esc(r.lote_id)}</p>
      <p>AlTiro lo vigila desde ahora: si no alcanza a venderse a tiempo, te aparecerá como tarea en «Hoy».</p>
      <p><b>¿Qué sigue?</b> Si llegó otro producto, regístralo ahora. Si no, vuelve a «Hoy».</p>
      <div class="botones">
        <button class="btn" data-accion="otro-lote">Registrar otro producto</button>
        <a class="btn btn-sec" href="#hoy">Volver a Hoy</a></div></div>`,

  // ---------------------------------------------------------------- CARTEL IMPRIMIBLE (/cartel)
  // d: piezas.datos de la decisión (producto, precio_normal, precio_oferta, descuento, tipo_accion, vence, local)
  cartelImprimible: (d, nombrePack) => `
    <div class="cartel">
      ${d.local ? `<div class="cartel-local">${esc(d.local)}</div>` : ""}
      ${d.tipo_accion === "pack" ? `<div class="cartel-etiqueta">${esc(nombrePack || "Pack del día")}</div>` : ""}
      <div class="cartel-producto">${esc(d.producto)}</div>
      <div class="cartel-antes">${d.tipo_accion === "pack" ? "Por separado" : "Antes"} <s>${clp(d.precio_normal)}</s></div>
      <div class="cartel-hoy">HOY ${clp(d.precio_oferta)}</div>
      ${d.descuento ? `<div class="cartel-dcto">−${Math.round(d.descuento * 100)}%</div>` : ""}
      <div class="cartel-pie">Oferta de hoy · hasta agotar stock</div>
    </div>`,
  // ---------------------------------------------------------------- IDEAS DE RECETAS (Mi local)
  recetasResumen: (clasicas, propias) => `Los mensajes a tus clientes llevan una idea de receta con lo que vendes
    (por ejemplo, «Idea para hoy: tallarines a la boloñesa»). AlTiro ya trae <b>${clasicas} recetas clásicas</b>;
    no tienes que hacer nada.${propias ? ` Tus recetas (${propias}) van primero.` : " Si quieres, agrega las tuyas: van primero."}`,
  recetasPropias: lista => lista.map(r => `
    <li><div><b>${esc(r.plato)}</b><small>${esc(r.usa.join(", "))}</small></div>
      <button class="btn btn-sec btn-chico" data-borrar-receta="${esc(r.id)}"
        aria-label="Borrar la receta ${esc(r.plato)}">Borrar</button></li>`).join(""),

  cartelNoEncontrado: () => Vistas.mensaje("error",
    "No hay un cartel aprobado para este lote. Aprueba el descuento o pack en «Hoy» y vuelve a intentarlo."),

  // ---------------------------------------------------------------- DATOS DEL LOCAL (pestaña Catálogo)
  localGuardado: () => Vistas.mensaje("ok", "Guardado. Los próximos mensajes y carteles usan estos datos."),

  // ---------------------------------------------------------------- RESULTADOS
  // r: respuesta de /api/resultados. Los gráficos quedan para diseño: aquí van tablas simples con los mismos datos.
  resKpis: r => {
    const m = r.merma_real, a = r.acciones, c = r.carga;
    return `
    <div class="kpi"><b>${clp(m.costo_botado)}</b><span>botado a costo (${m.unidades_botadas} u. en ${pl(m.lotes_retirados, "lote retirado", "lotes retirados")}${
      m.lotes_vencidos_sin_retirar ? ` y ${pl(m.lotes_vencidos_sin_retirar, "vencido sin retirar", "vencidos sin retirar")}` : ""})</span></div>
    <div class="kpi"><b>${m.unidades_donadas} u.</b><span>donadas (${clp(m.costo_donado)} a costo)</span></div>
    <div class="kpi"><b>${r.lotes_agotados}</b><span>${r.lotes_agotados === 1 ? "lote que se agotó" : "lotes que se agotaron"} antes de vencer</span></div>
    <div class="kpi"><b>${a.aprobadas}</b><span>${a.aprobadas === 1 ? "acción aprobada" : "acciones aprobadas"} · ${pl(a.descartadas, "descartada", "descartadas")}</span></div>
    <div class="kpi"><b>${clp(a.merma_evitada_estimada)}</b><span>merma evitada según el motor al aprobar (estimado)</span></div>
    <div class="kpi"><b>${c.mediana_segundos == null ? "—" : Math.round(c.mediana_segundos) + " s"}</b>
      <span>cargar un lote (mediana de ${pl(c.lotes, "lote", "lotes")}${c.con_foto.lotes ? `; con foto ${Math.round(c.con_foto.mediana_segundos)} s` : ""}${c.a_mano.lotes ? `; a mano ${Math.round(c.a_mano.mediana_segundos)} s` : ""})</span></div>
    ${m.retiros_sin_costo ? `<p class="nota-kpi">${m.retiros_sin_costo} retiros son de productos sin costo cargado: sus unidades cuentan, su monto no.</p>` : ""}`;
  },
  resSerie: serie => {
    const dias = serie.filter(d => d.botadas || d.donadas || d.acciones_aprobadas);
    if (!dias.length) return `<p class="leido">Aún no hay retiros ni acciones registradas en este período.</p>`;
    return `<div class="tabla-scroll"><table class="tabla">
      <thead><tr><th>Día</th><th>Botadas</th><th>Donadas</th><th>A costo</th><th>Acciones</th></tr></thead>
      <tbody>${dias.map(d => `<tr><td>${esc(fechaLarga(d.fecha))}</td><td>${d.botadas}</td><td>${d.donadas}</td>
        <td>${clp(d.costo_botado)}</td><td>${d.acciones_aprobadas}</td></tr>`).join("")}</tbody></table></div>`;
  },
  resCategorias: cats => cats.length ? `<div class="tabla-scroll"><table class="tabla">
      <thead><tr><th>Categoría</th><th>Botadas</th><th>Donadas</th><th>Botado a costo</th></tr></thead>
      <tbody>${cats.map(g => `<tr><td>${esc(g.categoria)}</td><td>${g.botadas}</td><td>${g.donadas}</td>
        <td>${clp(g.costo_botado)}</td></tr>`).join("")}</tbody></table></div>`
    : `<p class="leido">Sin retiros en este período.</p>`,
  resRetiros: retiros => retiros.length ? `<div class="tabla-scroll"><table class="tabla">
      <thead><tr><th>Día</th><th>Producto</th><th>Botadas</th><th>Donadas</th></tr></thead>
      <tbody>${retiros.map(x => `<tr><td>${esc(fechaLarga(x.fecha))}</td><td>${esc(x.producto)}<br><small>lote ${esc(x.lote_id)}${
        x.automatico ? " · venció sin retirar (automático)" : ""}</small></td>
        <td>${x.botadas}${x.costo_botado == null ? "" : `<br><small>${clp(x.costo_botado)}</small>`}</td><td>${x.donadas}</td></tr>`).join("")}</tbody></table></div>`
    : `<p class="leido">Cuando retires un lote vencido desde «Hoy», aparece aquí.</p>`,
  resNotas: notas => notas.map(n => `<li>${esc(n)}</li>`).join(""),

  // ---------------------------------------------------------------- CATÁLOGO
  resumenCatalogo: (total, conCodigo) => `${total} productos, ${conCodigo} con código de barras.` +
    " «Vence en» cuenta los días que faltan para el lote con stock que vence primero.",
  // v: { dias_restantes, fecha_vencimiento, lotes[] } (lotes con stock, del que vence primero), o nada si no hay stock.
  // abierto: si se muestran los lotes debajo. El nombre es un botón data-accion="ver-lotes".
  filaCatalogo: (p, v, abierto) => {
    const dias = d => d < 0 ? `Venció hace ${-d} ${-d === 1 ? "día" : "días"}`
      : d === 0 ? "Hoy" : `${d} ${d === 1 ? "día" : "días"}`;
    const fecha = f => new Date(f + "T12:00").toLocaleDateString("es-CL", { day:"numeric", month:"short", year:"numeric" });
    const n = v ? v.lotes.length : 0;
    const nombre = n
      ? `<button type="button" class="btn-link cat-producto" data-accion="ver-lotes" data-id="${esc(p.producto_id)}"
           aria-expanded="${abierto}">${esc(p.nombre)}</button>
         <small class="cat-nlotes">${n} ${n === 1 ? "lote" : "lotes"}</small>`
      : esc(p.nombre);
    // en celular angosto, categoría y código van bajo el nombre (sus columnas se ocultan; ver .tabla-cat en app.css)
    const extra = `<small class="cat-extra">${esc(p.categoria)}${p.codigo_barras ? ` · ${esc(p.codigo_barras)}` : ""}</small>`;
    const fila = `<tr${abierto ? ' class="cat-abierta"' : ""}><td>${nombre}${extra}</td><td class="cat-col">${esc(p.categoria)}</td>
    <td class="cat-col">${esc(p.codigo_barras || "—")}</td><td${v ? ` title="${esc(fecha(v.fecha_vencimiento))}"` : ""}>${
      v ? dias(v.dias_restantes) + (n > 1 ? " <small class=\"cat-primero\">(el primero)</small>" : "") : "Sin stock"}</td></tr>`;
    if (!abierto || !n) return fila;
    return fila + `<tr class="cat-lotes"><td colspan="4"><table class="tabla">
      <thead><tr><th>Lote</th><th>Vence</th><th>Vence en</th><th>Quedan</th></tr></thead><tbody>${
      v.lotes.map(l => `<tr><td><span class="tag ${l.nivel}">${mayus(NIVEL_TEXTO[l.nivel])}</span><br><small>${esc(l.lote_id)}</small></td>
        <td>${esc(fecha(l.fecha_vencimiento))}</td><td>${dias(l.dias_restantes)}</td>
        <td>${l.cantidad} <small>${l.stock_origen === "contado" ? "(contadas)" : "(estimadas)"}</small></td></tr>`).join("")
      }</tbody></table></td></tr>`;
  },
  vistaPrevia: (nombreArchivo, r) => `<p><b>Vista previa de «${esc(nombreArchivo)}»</b></p>
    <ul class="leido">${Object.entries(r.columnas_detectadas).map(([k, v]) => `<li>${esc(k)} ← columna «${esc(v)}»</li>`).join("")}</ul>
    ${r.aviso ? Vistas.mensaje("info", esc(r.aviso)) : ""}
    <p><b>${r.productos_nuevos}</b> productos nuevos (${r.con_codigo_barras} con código de barras) ·
       ${r.ya_existian} ya estaban · ${r.filas_sin_nombre} filas sin nombre.</p>
    <p class="leido">Ejemplos: ${r.muestra.map(m => `${esc(m.nombre)} (${esc(m.categoria)})`).join(" · ")}</p>
    <div class="botones">
      ${r.productos_nuevos ? `<button class="btn" data-accion="importar">Importar ${r.productos_nuevos} productos</button>` : ""}
      <button class="btn btn-sec" data-accion="cancelar-importar">Cancelar</button></div>`,
  importado: n => Vistas.mensaje("ok", `${n} productos agregados al catálogo.`),

  // ---------------------------------------------------------------- VENTAS (pestaña Mi local)
  // r: /api/ventas/resumen; demo: true en el modo demo (que trae ventas de ejemplo)
  ventasEstado: (r, demo) => r.dias
    ? Vistas.mensaje(r.ultimas_4_semanas >= 14 ? "ok" : "alerta",
        `Tienes ventas de <b>${pl(r.dias, "día", "días")}</b> y ${pl(r.productos, "producto", "productos")}
         (del ${esc(fechaLarga(r.desde))} al ${esc(fechaLarga(r.hasta))}).
         ${r.ultimas_4_semanas >= 14 ? "" : "Con 4 semanas recientes el cálculo es más preciso."}`)
    : demo ? Vistas.mensaje("info", "Modo demo: el motor usa las 8 semanas de ventas del minimarket de ejemplo. Puedes subir una planilla para probar.")
           : Vistas.mensaje("alerta", "Aún no hay ventas cargadas: AlTiro solo puede avisar por fecha de vencimiento."),
  vistaPreviaVentas: (nombreArchivo, r) => `<p><b>Vista previa de «${esc(nombreArchivo)}»</b></p>
    <ul class="leido">${Object.entries(r.columnas_detectadas).map(([k, v]) => `<li>${esc(k)} ← columna «${esc(v)}»</li>`).join("")}</ul>
    <p><b>${pl(r.productos, "producto", "productos")}</b> · <b>${pl(r.dias, "día", "días")}</b>
      (${esc(fechaLarga(r.desde))} al ${esc(fechaLarga(r.hasta))}) · ${r.unidades.toLocaleString("es-CL")} unidades vendidas.</p>
    ${r.avisos.map(a => Vistas.mensaje("alerta", esc(a))).join("")}
    ${r.ejemplos_sin_producto.length ? `<p class="leido">No están en tu lista: ${r.ejemplos_sin_producto.map(esc).join(" · ")}</p>` : ""}
    ${r.fecha_ilegible || r.fuera_de_rango || r.sin_cantidad ? `<p class="leido">Filas que no se usan: ${r.fecha_ilegible} con fecha ilegible,
      ${r.fuera_de_rango} con fecha futura o muy antigua, ${r.sin_cantidad} sin cantidad.</p>` : ""}
    <div class="botones">
      <button class="btn" data-accion="importar-ventas">Guardar estas ventas</button>
      <button class="btn btn-sec" data-accion="cancelar-ventas">Cancelar</button></div>`,
  ventasImportadas: r => Vistas.mensaje("ok", `Listo: ventas de ${pl(r.dias, "día", "días")} y ${pl(r.productos, "producto", "productos")}.
    AlTiro ya las usa para calcular. <a href="#hoy">Ver qué hacer hoy</a>`),
  ventaGuardada: (nombre, unidades, fecha) => Vistas.mensaje("ok", `Guardado: ${esc(nombre)} · ${unidades} vendidas el ${esc(fechaLarga(fecha))}.`),

  // ---------------------------------------------------------------- RECIBIR Y VENDER: venta en el momento
  // r: { nombre, unidades, stock, lotes, vencidas, producto_id, registrado }. Botón data-accion="deshacer-venta".
  ventaRegistrada: r => Vistas.mensaje(r.stock > 0 || r.lotes ? "ok" : "alerta", `
    <b>Vendido: ${r.unidades} × ${esc(r.nombre)}</b><br>
    ${r.lotes ? `Quedan ${r.stock} u. en ${pl(r.lotes, "lote", "lotes")}.`
              : "Según AlTiro ya no queda stock de este producto: si aún hay en la góndola, regístralo en «Llegó mercadería»."}
    ${r.vencidas ? ` <small>(${r.vencidas} u. vencidas por retirar)</small>` : ""}
    <button type="button" class="btn-link" data-accion="deshacer-venta" data-id="${esc(r.producto_id)}"
      data-registrado="${esc(r.registrado)}">Deshacer</button>`),
  ventaDeshecha: (nombre, stock) => Vistas.mensaje("info", `Venta de ${esc(nombre)} deshecha. Quedan ${stock} u.`),
  ventasHoy: lista => !lista.length ? `<p class="leido">Todavía no hay ventas anotadas hoy.</p>` : `
    <p class="leido">${pl(lista.length, "venta", "ventas")} · ${lista.reduce((s, v) => s + v.unidades, 0)} unidades</p>
    <div class="tabla-scroll"><table class="tabla">
      <thead><tr><th>Hora</th><th>Producto</th><th>Unidades</th><th><span class="solo-lector">Deshacer</span></th></tr></thead>
      <tbody>${lista.map(v => `<tr>
        <td>${esc(new Date(v.registrado).toLocaleTimeString("es-CL", { hour:"2-digit", minute:"2-digit" }))}</td>
        <td>${esc(v.nombre)}</td><td>${v.unidades}</td>
        <td><button type="button" class="btn-link" data-accion="deshacer-venta" data-id="${esc(v.producto_id)}"
          data-registrado="${esc(v.registrado)}">Deshacer</button></td></tr>`).join("")}</tbody></table></div>`,

  // ---------------------------------------------------------------- selector de producto (cargar lote y revisión)
  selector: () => `
    <div class="selector">
      <div class="sel-elegido js-elegido" hidden></div>
      <div class="sel-buscar selector js-buscar">
        <label class="btn btn-sec btn-ancho js-escanear">${ICONO.codigo}Escanear código de barras
          <input type="file" accept="image/*" capture="environment" class="js-foto-codigo" hidden></label>
        <div class="sel-estado leido js-estado" aria-live="polite"></div>
        <div class="separador">o</div>
        <input type="search" class="sel-q js-q" placeholder="Buscar por nombre o código" autocomplete="off"
               aria-label="Buscar producto">
        <div class="sel-opciones js-opciones"></div>
        <details class="sel-nuevo js-nuevo">
          <summary>No está en la lista: agregarlo</summary>
          <div>
            <input type="text" class="js-n-nombre" placeholder="Nombre (ej. Jurel San José 425 g)" aria-label="Nombre">
            <select class="js-n-cat" aria-label="Categoría"><option value="">Categoría: se deduce del nombre</option></select>
            <input type="text" class="js-n-cod" placeholder="Código de barras (opcional)" inputmode="numeric" aria-label="Código de barras">
            <button type="button" class="btn btn-sec" data-accion="agregar-producto">Agregar y elegir</button>
          </div>
        </details>
      </div>
    </div>`,
  opcionCategoria: c => `<option>${esc(c)}</option>`,
  opcionesProducto: (lista, hayBusqueda) =>
    (!hayBusqueda && lista.length ? `<small>Usados recientemente</small>` : "") +
    lista.map(p => `<button type="button" class="sel-opcion" data-accion="elegir-producto" data-id="${esc(p.producto_id)}">
        ${esc(p.nombre)} <small>· ${esc(p.categoria)}</small></button>`).join("") +
    (hayBusqueda && !lista.length ? `<small>Sin coincidencias. Puedes agregarlo abajo.</small>` : ""),
  productoElegido: (p, viaTexto) => `<span class="sel-nombre"><b>${esc(p.nombre)}</b><br>
      <small>${esc(p.categoria)} · ${esc(viaTexto)}</small></span>
    <button type="button" class="btn btn-sec btn-chico" data-accion="cambiar-producto">Cambiar</button>`,
  codigoDesconocido: (codigo, sugerencia) => `El código <b>${esc(codigo)}</b> no está en tu lista.` +
    (sugerencia ? ` Según ${esc(sugerencia.fuente)} es «${esc(sugerencia.nombre)}».` : "") + " Revisa el nombre y agrégalo:",
};
