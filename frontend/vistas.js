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
const NIVEL_TEXTO = { vencido:"vencido", rojo:"urgente", amarillo:"atención", verde:"a tiempo" };
const ACCION_TEXTO = { descuento:"Descuento", pack:"Pack", aviso:"Aviso", retirar:"Retirar" };

const Vistas = {
  // ---------------------------------------------------------------- comunes
  mensaje: (tipo, html) => `<div class="${tipo}">${html}</div>`,          // tipo: ok | info | alerta | error
  cargando: texto => `<p class="leido">${esc(texto)}</p>`,

  franjaPrueba: partes => `🧪 Modo demo · ${partes.join(" · ")} · <a href="/demo">Cambiar</a>
    · <a href="/?recorrido=1#hoy">▶ Recorrido guiado</a>`,

  // Globo del recorrido guiado (recorrido.js). Botones: data-recorrido = atras | siguiente | salir
  recorrido: (paso, i, total) => `
    <div class="recorrido-cabeza"><span class="leido">${i + 1} de ${total}</span>
      <button class="btn-link" data-recorrido="salir" aria-label="Salir del recorrido">Salir ✕</button></div>
    <div class="recorrido-avance"><span style="width:${Math.round((i + 1) / total * 100)}%"></span></div>
    <h3>${esc(paso.titulo)}</h3>
    <p>${esc(paso.texto)}</p>
    <div class="fila">
      ${i > 0 ? `<button class="btn btn-sec btn-chico" data-recorrido="atras">← Atrás</button>` : ""}
      <button class="btn btn-chico" data-recorrido="siguiente">${i === total - 1 ? "Terminar" :
        i === 0 ? "Empezar →" : "Siguiente →"}</button>
    </div>`,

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

  // Barra de un lote: qué pasa con sus unidades sin hacer nada y con la recomendación (misma escala).
  barraLote: (l, a) => {
    const total = Math.max(1, l.cantidad), vende = Math.min(total, Math.round(l.venta_esperada || 0));
    const salva = a && a.unidades_rescatadas ? Math.min(total - vende, Math.round(a.unidades_rescatadas)) : 0;
    const fila = (titulo, partes) => `<div class="bl-fila"><span class="bl-titulo">${titulo}</span>
      <div class="seg-bar" role="img" aria-label="${esc(titulo)}: ${partes.filter(p => p.n).map(p => `${p.n} ${p.texto}`).join(", ")}">
        ${partes.filter(p => p.n > 0).map(p => `<span class="seg ${p.clase}" style="flex-grow:${p.n}" tabindex="0"
          data-tip="${p.n} ${esc(p.texto)}">${p.n / total >= 0.12 ? p.n : ""}</span>`).join("")}</div></div>`;
    const sinNada = fila("Si no haces nada", [
      { n:vende, clase:"seg-vende", texto:"se venden solas" }, { n:total - vende, clase:"seg-bota", texto:"se botarían" }]);
    const conAccion = salva ? fila("Con la recomendación", [
      { n:vende, clase:"seg-vende", texto:"se venden solas" }, { n:salva, clase:"seg-salva", texto:"las salvas" },
      { n:total - vende - salva, clase:"seg-bota", texto:"igual se botarían" }]) : "";
    return `<figure class="barra-lote">
      <figcaption class="bl-cab">Tus ${total} unidades</figcaption>${sinNada}${conAccion}
      <div class="leyenda"><span><i class="sw seg-vende"></i>Se venden solas</span>
        ${salva ? `<span><i class="sw seg-salva"></i>Las salvas</span>` : ""}
        <span><i class="sw seg-bota"></i>Se botarían</span></div></figure>`;
  },

  // Estado de la tienda: cuántos lotes hay en cada situación (con ícono y texto, nunca solo color).
  // c: { vencido, rojo, amarillo, verde }
  estadoTienda: c => {
    const total = c.vencido + c.rojo + c.amarillo + c.verde;
    if (!total) return "";
    const partes = [["vencido", "🗑️", "para retirar"], ["rojo", "🔴", "urgentes"], ["amarillo", "🟡", "atención"],
                    ["verde", "✅", "bien"]].filter(([k]) => c[k]);
    const atender = c.vencido + c.rojo + c.amarillo;
    return `<section class="card estado-tienda" aria-label="Estado de tu tienda">
      <p class="et-frase">🛡️ AlTiro vigila <b>${pl(total, "lote", "lotes")}</b> de tu tienda.
        ${atender ? `<b>${c.verde}</b> están bien y <b>${atender}</b> necesitan algo hoy.` : "Todos están bien."}</p>
      <div class="seg-bar alta" role="img" aria-label="${partes.map(([k, , t]) => `${c[k]} ${t}`).join(", ")}">
        ${partes.map(([k, ic, t]) => `<span class="seg st-${k}" style="flex-grow:${c[k]}" tabindex="0"
          data-tip="${c[k]} ${t}">${c[k] / total >= 0.08 ? c[k] : ""}</span>`).join("")}</div>
      <div class="leyenda">${partes.map(([k, ic, t]) => `<span>${ic} ${c[k]} ${t}</span>`).join("")}</div>
    </section>`;
  },

  // Columnas simples (una sola serie). d: [{ etiqueta, valor, tip, id, destacada }]. todas: rotular cada columna.
  columnas: (d, { formato = v => v, todas = true, clase = "" } = {}) => {
    const max = Math.max(1, ...d.map(x => x.valor));
    const mayor = d.reduce((m, x) => (x.valor > m.valor ? x : m), d[0] || { valor:0 });
    return `<div class="columnas ${clase}" role="img" aria-label="${d.map(x => `${x.etiqueta}: ${formato(x.valor)}`).join(", ")}">
      ${d.map(x => `<button type="button" class="col ${x.destacada ? "destacada" : ""}" ${x.id ? `data-accion="ver-dia" data-id="${esc(x.id)}"` : ""}
          data-tip="${esc(x.tip || `${x.etiqueta}: ${formato(x.valor)}`)}">
          <span class="col-valor">${x.valor && (todas || x === mayor) ? esc(formato(x.valor)) : ""}</span>
          <span class="col-barra" style="height:${x.valor ? Math.max(4, Math.round(100 * x.valor / max)) : 0}%"></span>
          <span class="col-etq">${esc(x.etiqueta)}</span></button>`).join("")}</div>`;
  },

  // Barras horizontales ordenadas (nombre · barra · cifra), una sola serie.
  barrasOrdenadas: (d, formato = v => v) => {
    const max = Math.max(1, ...d.map(x => x.valor));
    return `<div class="barras-ord">${d.map(x => `<div class="bo-fila" tabindex="0" data-tip="${esc(x.tip || `${x.nombre}: ${formato(x.valor)}`)}">
        <span class="bo-nombre">${esc(x.nombre)}</span>
        <span class="bo-pista"><span class="bo-barra" style="width:${Math.max(2, Math.round(100 * x.valor / max))}%"></span></span>
        <span class="bo-cifra">${esc(formato(x.valor))}</span></div>`).join("")}</div>`;
  },

  // Medidor: parte de un total (ej. cuánto de la pérdida evitan las acciones).
  medidor: (parte, total, texto) => {
    const pct = total ? Math.round(100 * parte / total) : 0;
    return `<div class="medidor" role="img" aria-label="${esc(texto)}: ${pct}%">
      <div class="med-pista"><span class="med-relleno" style="width:${pct}%"></span></div>
      <p class="med-texto"><b>${pct}%</b> ${esc(texto)}</p></div>`;
  },

  // HOY: lo que vence en los próximos 7 días (tocar un día muestra qué productos son)
  semana: dias => `<section class="card semana">
      <h3>Lo que vence esta semana</h3>
      <p class="leido">Unidades por día. Toca un día para ver qué productos son.</p>
      ${Vistas.columnas(dias, { formato: v => `${v} u.` })}
      <div class="leyenda"><span><i class="sw" style="background:var(--rojo)"></i>Ese día vence algo urgente</span>
        <span><i class="sw" style="background:var(--s-vende)"></i>Sin urgencias</span></div>
      <div class="js-dia-detalle" aria-live="polite"></div>
    </section>`,
  detalleDia: (titulo, lotes) => lotes.length ? `<div class="dia-detalle"><b>${esc(titulo)}</b>
      <ul>${lotes.map(l => `<li><span class="tag ${l.nivel}">${NIVEL_TEXTO[l.nivel]}</span> ${esc(l.nombre)} ·
        ${Vistas.stock(l)}</li>`).join("")}</ul></div>`
    : `<p class="leido">${esc(titulo)}: no vence nada.</p>`,

  // RESULTADOS: cifra principal y gráficos
  resHeroe: (r, dias) => {
    const m = r.merma_real;
    return (r.historial_ejemplo ? Vistas.mensaje("info", `🧪 <b>Historial de ejemplo (sintético)</b>: muestra cómo se ve
      esta pantalla con 4 semanas de uso. No son resultados medidos. Se quita en <a href="/demo">Modo demo</a>.`) : "") +
    `<div class="heroe">
      <span class="heroe-etq">Botado en ${dias === 7 ? "los últimos 7 días" : "las últimas 4 semanas"}</span>
      <span class="heroe-valor">${clp(m.costo_botado)}</span>
      <span class="leido">${pl(m.unidades_botadas, "unidad", "unidades")} a costo · ${pl(m.lotes_retirados, "lote retirado", "lotes retirados")}</span>
    </div>`;
  },
  resGraficoDias: serie => serie.some(d => d.costo_botado)
    ? Vistas.columnas(serie.map(d => ({ etiqueta:new Date(d.fecha + "T12:00").getDate(), valor:d.costo_botado,
        tip:`${fechaLarga(d.fecha)}: ${clp(d.costo_botado)} botado (${d.botadas} u.) · ${d.acciones_aprobadas} acciones` })),
        { formato:clp, todas:false, clase:"densas rojo" })
    : `<p class="vacio">📭 Aún no hay retiros en este período. Cuando retires un producto vencido desde «Hoy», aparece aquí.</p>`,
  resGraficoCategorias: cats => cats.some(g => g.costo_botado)
    ? Vistas.barrasOrdenadas([...cats].filter(g => g.costo_botado).sort((a, b) => b.costo_botado - a.costo_botado)
        .map(g => ({ nombre:g.categoria, valor:g.costo_botado, tip:`${g.categoria}: ${clp(g.costo_botado)} (${g.botadas} u.)` })), clp)
    : `<p class="vacio">📭 Sin retiros en este período.</p>`,
  enJuego: s => `${Vistas.medidor(s.merma_evitable, s.merma_estimada_sin_accion,
      `de la pérdida posible (${clp(s.merma_estimada_sin_accion)}) se evita con las acciones sugeridas*`)}`,

  // ---------------------------------------------------------------- HOY: bienvenida (primera vez)
  // d: { nombre (del local), productos (cuántos hay en la lista), ventasDias (días de ventas cargadas),
  //      demo (modo demo: trae ventas de ejemplo), primerLote (true si ya registró uno) }
  bienvenida: d => {
    const paso = (hecho, texto, boton) =>
      `<li class="${hecho ? "hecho" : ""}"><span>${hecho ? "✅" : "⬜"}</span><span>${texto}</span>${hecho ? "" : boton}</li>`;
    return `<article class="card bienvenida">
      <h2>Bienvenido a AlTiro 👋</h2>
      <p>AlTiro te avisa qué productos no alcanzarás a vender antes de que venzan y te dice qué hacer para no botarlos.</p>
      <p><b>Para dejarlo listo, 4 pasos:</b></p>
      <ol class="checklist">
        ${paso(!!d.nombre, d.nombre ? `Tu local: <b>${esc(d.nombre)}</b>` : "Escribe el nombre de tu local (sale en los carteles y mensajes).",
               `<a class="btn btn-chico" href="#catalogo">Escribirlo</a>`)}
        ${paso(d.productos > 0, d.productos ? `Tu lista: <b>${d.productos} productos</b>` : "Sube tu lista de productos (Excel o CSV).",
               `<a class="btn btn-chico" href="#catalogo">Subir lista</a>`)}
        ${paso(d.ventasDias > 0 || d.demo, d.ventasDias ? `Tus ventas: <b>${pl(d.ventasDias, "día", "días")}</b>`
                 : d.demo ? "Tus ventas: las del minimarket de ejemplo" : "Sube las ventas de las últimas 4 semanas (la planilla de tu caja).",
               `<a class="btn btn-chico" href="#catalogo">Subir ventas</a>`)}
        ${paso(d.primerLote, "Registra el primer producto que te llegue, con una foto de su fecha de vencimiento.",
               `<a class="btn btn-chico" href="#cargar">Registrar</a>`)}
      </ol>
      <p><b>Después, cada mañana:</b> abre esta pantalla y sigue las tareas, una por una.</p>
      <button class="btn btn-sec btn-chico" data-accion="cerrar-bienvenida">Entendido, ocultar</button>
    </article>`;
  },

  // ---------------------------------------------------------------- HOY: guía del día (una tarea a la vez)
  // pendientes: tareas por hacer (sin contar las dejadas para más tarde); saltadas: las dejadas para más tarde
  guiaResumen: (pendientes, saltadas, minutos, hechas) => pendientes
    ? `Tienes <b>${pl(pendientes, "tarea", "tareas")}</b> (unos ${minutos} min). Te las muestro de a una y te digo qué hacer en cada paso.`
    : saltadas ? `Te ${saltadas === 1 ? "queda 1 tarea" : `quedan ${saltadas} tareas`} que dejaste para más tarde.`
    : hechas ? `Terminaste las tareas de hoy.` : `Hoy no hay nada urgente.`,
  guiaAvance: (n, total) => `<div class="guia-avance"><span>Tarea ${n} de ${total}</span>
    <div class="barra-avance" role="progressbar" aria-valuemin="0" aria-valuemax="${total}" aria-valuenow="${n - 1}">
      <i style="width:${Math.round(100 * (n - 1) / total)}%"></i></div></div>`,
  tituloLista: n => `Ver todo lo vencido y en riesgo en una lista (${n})`,

  tareaRetirar: l => `
    <article class="card tarea vencido" data-lote="${esc(l.lote_id)}">
      <div class="tarea-estado"><span class="tag vencido">${NIVEL_TEXTO.vencido}</span> ${esc(l.vence_en)}</div>
      <h3 class="tarea-titulo">${esc(l.nombre)}</h3>
      <p class="exp">${esc(l.explicacion)}</p>
      <p class="rec-titulo">👉 Qué hacer</p>
      <ol class="pasos-tarea">
        <li>Sácalo de la góndola: un producto vencido no se puede vender.</li>
        <li>Anota cuántas unidades se botaron (y cuántas se donaron, si fue el caso).</li>
      </ol>
      <div class="form-retiro">
        <label class="campo">Se botaron <input type="number" min="0" inputmode="numeric" class="js-botadas" placeholder="Ej. ${l.cantidad}"></label>
        <label class="campo">Se donaron <input type="number" min="0" inputmode="numeric" class="js-donadas" value="0"></label>
      </div>
      <div class="botones">
        <button class="btn" data-accion="retirar">Listo, lo retiré</button>
        <button class="btn btn-sec" data-accion="ya-no-quedaban">Ya no quedaba ninguno</button>
      </div>
      <div class="tarea-pie"><button class="btn-link" data-accion="saltar">Hacerlo más tarde</button></div>
      <div class="js-salida"></div>
    </article>`,

  // opciones: acciones aún sin decidir (la primera es la recomendada); descartadas: cuántas ya se descartaron
  tareaDecidir: (l, opciones, descartadas) => {
    const [rec, ...otras] = opciones;
    return `
    <article class="card tarea ${l.nivel}" data-lote="${esc(l.lote_id)}">
      <div class="tarea-estado"><span class="tag ${l.nivel}">${NIVEL_TEXTO[l.nivel]}</span> ${esc(l.vence_en)}
        <small>(${esc(fechaLarga(l.fecha_vencimiento))})</small></div>
      <h3 class="tarea-titulo">${esc(l.nombre)}</h3>
      <p class="exp">${esc(l.explicacion)}</p>
      ${Vistas.barraLote(l, rec && ["descuento", "pack"].includes(rec.tipo) ? rec : null)}
      ${descartadas ? `<p class="leido">Descartaste la opción anterior. Esta es otra:</p>` : ""}
      ${rec ? Vistas.recomendacion(rec, otras.length) : Vistas.sinAccion()}
      ${otras.length ? `<details class="otras"><summary>Ver otras opciones (${otras.length})</summary>
        ${otras.map(a => Vistas.accion(a, l)).join("")}</details>` : ""}
      <div class="tarea-pie">
        <button class="btn-link" data-accion="saltar">Hacerlo más tarde</button>
        <button class="btn-link" data-accion="contar">¿Quedan menos? Cuéntalas</button>
      </div>
      <div class="js-conteo"></div>
      <div class="js-salida"></div>
    </article>`;
  },
  recomendacion: (a, hayOtras) => {
    const si = { descuento:"Sí, aplicar el descuento", pack:"Sí, armar el pack", aviso:"Sí, preparar el aviso" };
    return `
    <div class="acc recomendada" data-tipo="${esc(a.tipo)}">
      <p class="rec-titulo">👉 Te recomiendo</p>
      <p class="rec-texto">${esc(a.detalle)}</p>
      ${a.merma_evitada ? `<p class="leido">Así evitas botar unas ${a.unidades_rescatadas.toFixed(0)} y te quedan
        ${clp(a.ganancia_neta)} más en caja que si no haces nada.</p>` : ""}
      <div class="botones">
        <button class="btn" data-decision="aprobada">${si[a.tipo] || "Sí"}</button>
        <button class="btn btn-sec" data-decision="descartada">${hayOtras ? "No, ver otra opción" : "No, dejarlo así"}</button>
      </div>
    </div>`;
  },
  sinAccion: () => `
    <div class="acc recomendada">
      <p class="rec-titulo">👉 Qué hacer</p>
      <p class="rec-texto">Ponlo adelante en la góndola para que se venda primero.</p>
      <div class="botones"><button class="btn" data-accion="revisado">Listo</button></div>
    </div>`,

  // Después de aprobar: los pasos concretos que siguen. p: piezas (cartel, whatsapp)
  siguientePaso: (p, lote, tipo, dia) => {
    const hecho = { descuento:"Descuento aprobado", pack:"Pack aprobado", aviso:"Aviso listo" };
    const urlCartel = `/cartel?lote=${encodeURIComponent(lote.lote_id)}&tipo=${encodeURIComponent(tipo)}&hoy=${encodeURIComponent(dia || "")}`;
    const pasos = [];
    if (p.cartel) pasos.push(`Imprime el cartel y ponlo junto a <b>${esc(lote.nombre)}</b>.
      <a class="btn btn-chico" target="_blank" href="${urlCartel}">Imprimir cartel</a>`);
    if (tipo === "descuento") pasos.push("Cobra el precio nuevo solo a estas unidades (cámbialo en la caja o con una etiqueta).");
    if (tipo === "pack") pasos.push("Junta los dos productos (con cinta o en una bolsa) y cobra el precio del pack.");
    if (p.whatsapp) pasos.push(`${tipo === "aviso" ? "Envía" : "Si quieres, envía"} el aviso a tus clientes suscritos.
      <a class="btn btn-sec btn-chico" target="_blank" rel="noopener" href="${esc(enlaceWhatsApp(p.whatsapp))}">Abrir WhatsApp</a>
      <small>Elige tu lista de difusión: solo quienes aceptaron recibir avisos.</small>
      <details><summary>Ver el mensaje</summary><pre>${esc(p.whatsapp)}</pre></details>`);
    return `
    <article class="card tarea hecha">
      ${Vistas.mensaje("ok", `✅ <b>${hecho[tipo] || "Listo"}</b> · ${esc(lote.nombre)}`)}
      <h3>Ahora haz esto:</h3>
      <ol class="pasos-tarea">${pasos.map(x => `<li>${x}</li>`).join("")}</ol>
      <button class="btn btn-ancho" data-accion="siguiente-tarea">Listo, siguiente tarea →</button>
    </article>`;
  },

  guiaFin: (hechas, saltadas) => `
    <article class="card tarea fin">
      <p class="fin-emoji">🎉</p>
      <h3>${saltadas ? "Casi listo" : hechas ? "¡Listo por hoy!" : "Hoy no hay nada urgente"}</h3>
      <p>${hechas ? `Resolviste ${pl(hechas, "tarea", "tareas")}. ` : ""}AlTiro sigue vigilando tus productos.</p>
      ${saltadas ? Vistas.mensaje("alerta", `Dejaste ${pl(saltadas, "tarea", "tareas")} para más tarde.
        <button class="btn-link" data-accion="retomar">Retomarlas ahora</button>`) : ""}
      <h3>¿Qué sigue?</h3>
      <ul class="pasos-tarea">
        <li>Cuando llegue mercadería, regístrala en <a href="#cargar">Llegó mercadería</a>.</li>
        <li>Mañana vuelve a esta pantalla: AlTiro te tendrá las tareas del día.</li>
        <li>Para ver cuánto has dejado de botar, mira <a href="#resultados">Resultados</a>.</li>
      </ul>
    </article>`,

  stock: l => l.stock_origen === "contado"
    ? `${l.cantidad} u. <small>(contadas)</small>`
    : `unas ${l.cantidad} u. <small>(estimado, de ${l.cantidad_inicial})</small>`,

  // ---------------------------------------------------------------- HOY: retirar vencidos
  tituloRetirar: n => `<h2>Retirar hoy</h2>
    <p class="ayuda">${n === 1 ? "Este lote venció" : `Estos ${n} lotes vencieron`}: sácalos de la góndola y registra
      qué pasó con las unidades. Así se mide la merma real.</p>`,

  loteVencido: l => `
    <article class="card lote vencido" data-lote="${esc(l.lote_id)}">
      <div class="top"><strong>${esc(l.nombre)}</strong>
        <span><span class="tag vencido">${NIVEL_TEXTO.vencido}</span>&nbsp;${esc(l.vence_en)}</span></div>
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
    <article class="card lote ${l.nivel}" data-lote="${esc(l.lote_id)}">
      <div class="top"><strong>${esc(l.nombre)}</strong>
        <span><span class="tag ${l.nivel}">${NIVEL_TEXTO[l.nivel]}</span>&nbsp;${esc(l.vence_en)}
          <small>(${esc(fechaLarga(l.fecha_vencimiento))})</small></span></div>
      <div class="exp">${esc(l.explicacion)}</div>
      ${l.acciones.map(a => Vistas.accion(a, l)).join("")}
      <div class="pie-lote">${Vistas.stock(l)} <button class="btn-link" data-accion="contar">Quedan…</button></div>
      <div class="js-conteo"></div>
      <div class="js-salida"></div>
    </article>`,

  // a.decision: lo que ya se decidió sobre esta acción (si existe). a.decision_vigente: sigue aplicando
  // (si mañana se sugiere otro precio, deja de estar vigente y se vuelve a preguntar).
  accion: (a, l) => {
    const d = a.decision, vigente = !!(d && a.decision_vigente), conPrecio = ["descuento", "pack"].includes(a.tipo);
    return `
    <div class="acc ${vigente ? "decidida" : ""}" data-tipo="${esc(a.tipo)}">
      <div><span class="t">${ACCION_TEXTO[a.tipo] || esc(a.tipo)}</span>${esc(a.detalle)}
        ${a.merma_evitada ? `<br><small>Evita botar ~${a.unidades_rescatadas.toFixed(0)} u. (${clp(a.merma_evitada)} a costo)
          · deja ${clp(a.ganancia_neta)} más en caja que no hacer nada</small>` : ""}
        ${d && !vigente ? `<br><small>Antes se decidió con ${clp(d.precio_sugerido)}; hoy el precio sugerido cambió.</small>` : ""}</div>
      <div class="botones">${vigente ? Vistas.decisionTomada(d, conPrecio)
        : conPrecio
          ? `<button class="btn btn-chico" data-decision="aprobada">Aprobar</button>
             <button class="btn btn-sec btn-chico" data-decision="descartada">Descartar</button>`
          : `<button class="btn btn-sec btn-chico" data-decision="aprobada">${a.tipo === "aviso" ? "Preparar aviso" : "Marcar hecho"}</button>`}</div>
      ${vigente && d.piezas ? Vistas.piezas(d.piezas, l, a.tipo, d.hoy) : ""}
    </div>`;
  },
  decisionTomada: (d, conPrecio) => `<span class="leido">✔ ${
    d.decision === "descartada" ? "Descartada" : conPrecio ? "Aprobada" : "Hecho"} · ${esc(fechaLarga(d.hoy))}</span>`,

  sinRiesgo: () => `<div class="card ok">No hay lotes en riesgo para este día.</div>`,

  // Lo que queda listo al aprobar: cartel (descuento, pack) y WhatsApp a suscritos (descuento, pack, aviso).
  // Nada se envía solo: los botones abren WhatsApp o el cartel.
  piezas: (p, lote, tipo, dia) => {
    const d = p.datos || {};
    const cartel = p.cartel ? `<div class="pieza"><b>Cartel</b><pre>${esc(p.cartel)}</pre>
        <a class="btn btn-chico" target="_blank" href="/cartel?lote=${encodeURIComponent(lote.lote_id)}&tipo=${encodeURIComponent(tipo)}&hoy=${encodeURIComponent(dia || "")}">Imprimir cartel</a></div>` : "";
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
      <td><span class="tag ${l.nivel}">${NIVEL_TEXTO[l.nivel]}</span><br><small>${esc(l.vence_en)}</small></td>
      <td>${l.nivel === "vencido" ? "" : `<button class="btn-link" data-accion="contar">Quedan…</button>`}
        <div class="js-conteo"></div><div class="js-salida"></div></td>
    </tr>`,

  // ---------------------------------------------------------------- CARGAR LOTE
  fotoLeyendo: url => `<img class="foto-mini" src="${url}" alt="Foto de la fecha" data-accion="ampliar">
    <p class="leido">Leyendo la fecha… mientras, completa el producto y las unidades.</p>`,
  fotoError: (img, error) => img + Vistas.mensaje("error", esc(error)),
  fotoLeida: (img, r) => img + `<p class="leido">${r.texto_fecha
      ? `La IA leyó: «${esc(r.texto_fecha)}»` : "La IA no encontró una fecha de vencimiento en la foto."}</p>` +
    (r.aviso_simulacion ? Vistas.mensaje("info", "🧪 " + esc(r.aviso_simulacion)) : "") +
    (r.modo === "ejemplo" ? Vistas.mensaje("info", esc(r.aviso)) : ""),

  avisosFecha: (ev, faltaProducto) =>
    (ev.alertas || []).map(a => Vistas.mensaje("alerta", "⚠ " + esc(a))).join("") +
    (ev.info || []).map(a => Vistas.mensaje("info", esc(a))).join("") +
    (faltaProducto ? Vistas.mensaje("info", "Al elegir el producto se revisa la fecha según su vida útil.") : ""),
  etiquetaFecha: revisar => revisar
    ? "<b>Escribe la fecha mirando el envase</b>" : "Fecha de vencimiento <small>(compárala con el envase)</small>",
  falta: faltan => faltan.length ? "Falta: " + faltan.join(", ") + "." : "Todo listo.",
  errorCrear: msg => `<span class="error" style="display:block">${esc(msg)}</span>`,

  loteCreado: (r, p, cantidad, fecha) => `<div class="card ok">
      <b>✅ Registrado:</b> ${esc(p.nombre)} · ${cantidad} u. · vence ${esc(fechaLarga(fecha))} <small>(lote ${esc(r.lote_id)})</small>.
      <p>AlTiro lo vigila desde ahora: si no alcanza a venderse a tiempo, te aparecerá como tarea en «Hoy».</p>
      <p><b>¿Qué sigue?</b> Si llegó otro producto, regístralo ahora. Si no, vuelve a «Hoy».</p>
      <div class="botones" style="margin-top:10px">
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
      <div class="cartel-pie">Ideal para consumir pronto · vence el ${esc(fechaLarga(d.vence))}</div>
    </div>`,
  cartelNoEncontrado: () => Vistas.mensaje("error",
    "No hay un cartel aprobado para este lote. Aprueba el descuento o pack en «Hoy» y vuelve a intentarlo."),

  // ---------------------------------------------------------------- DATOS DEL LOCAL (pestaña Catálogo)
  localGuardado: () => Vistas.mensaje("ok", "Guardado. Los próximos mensajes y carteles usan estos datos."),

  // ---------------------------------------------------------------- RESULTADOS
  // r: respuesta de /api/resultados. Los gráficos quedan para diseño: aquí van tablas simples con los mismos datos.
  resKpis: r => {
    const m = r.merma_real, a = r.acciones, c = r.carga;
    return `
    <div class="kpi"><b>${clp(m.costo_botado)}</b><span>botado a costo (${m.unidades_botadas} u. en ${pl(m.lotes_retirados, "lote retirado", "lotes retirados")})</span></div>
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
      <tbody>${retiros.map(x => `<tr><td>${esc(fechaLarga(x.fecha))}</td><td>${esc(x.producto)}<br><small>lote ${esc(x.lote_id)}</small></td>
        <td>${x.botadas}${x.costo_botado == null ? "" : `<br><small>${clp(x.costo_botado)}</small>`}</td><td>${x.donadas}</td></tr>`).join("")}</tbody></table></div>`
    : `<p class="leido">Cuando retires un lote vencido desde «Hoy», aparece aquí.</p>`,
  resNotas: notas => notas.map(n => `<li>${esc(n)}</li>`).join(""),

  // ---------------------------------------------------------------- CATÁLOGO
  resumenCatalogo: (total, conCodigo) => `${total} productos, ${conCodigo} con código de barras.` +
    " Si un producto no trae vida útil, se usa la típica de su categoría.",
  filaCatalogo: p => `<tr><td>${esc(p.nombre)}</td><td>${esc(p.categoria)}</td>
    <td>${esc(p.codigo_barras || "—")}</td><td>${p.vida_util_dias} días</td></tr>`,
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
        `${r.ultimas_4_semanas >= 14 ? "✅" : "⚠"} Tienes ventas de <b>${pl(r.dias, "día", "días")}</b> y ${pl(r.productos, "producto", "productos")}
         (del ${esc(fechaLarga(r.desde))} al ${esc(fechaLarga(r.hasta))}).
         ${r.ultimas_4_semanas >= 14 ? "" : "Con 4 semanas recientes el cálculo es más preciso."}`)
    : demo ? Vistas.mensaje("info", "🧪 Modo demo: el motor usa las 8 semanas de ventas del minimarket de ejemplo. Puedes subir una planilla para probar.")
           : Vistas.mensaje("alerta", "⚠ Aún no hay ventas cargadas: AlTiro solo puede avisar por fecha de vencimiento."),
  vistaPreviaVentas: (nombreArchivo, r) => `<p><b>Vista previa de «${esc(nombreArchivo)}»</b></p>
    <ul class="leido">${Object.entries(r.columnas_detectadas).map(([k, v]) => `<li>${esc(k)} ← columna «${esc(v)}»</li>`).join("")}</ul>
    <p><b>${pl(r.productos, "producto", "productos")}</b> · <b>${pl(r.dias, "día", "días")}</b>
      (${esc(fechaLarga(r.desde))} al ${esc(fechaLarga(r.hasta))}) · ${r.unidades.toLocaleString("es-CL")} unidades vendidas.</p>
    ${r.avisos.map(a => Vistas.mensaje("alerta", "⚠ " + esc(a))).join("")}
    ${r.ejemplos_sin_producto.length ? `<p class="leido">No están en tu lista: ${r.ejemplos_sin_producto.map(esc).join(" · ")}</p>` : ""}
    ${r.fecha_ilegible || r.fuera_de_rango || r.sin_cantidad ? `<p class="leido">Filas que no se usan: ${r.fecha_ilegible} con fecha ilegible,
      ${r.fuera_de_rango} con fecha futura o muy antigua, ${r.sin_cantidad} sin cantidad.</p>` : ""}
    <div class="botones">
      <button class="btn" data-accion="importar-ventas">Guardar estas ventas</button>
      <button class="btn btn-sec" data-accion="cancelar-ventas">Cancelar</button></div>`,
  ventasImportadas: r => Vistas.mensaje("ok", `✅ Listo: ventas de ${pl(r.dias, "día", "días")} y ${pl(r.productos, "producto", "productos")}.
    AlTiro ya las usa para calcular. <a href="#hoy">Ver qué hacer hoy</a>`),
  ventaGuardada: (nombre, unidades, fecha) => Vistas.mensaje("ok", `✅ Guardado: ${esc(nombre)} · ${unidades} vendidas el ${esc(fechaLarga(fecha))}.`),

  // ---------------------------------------------------------------- selector de producto (cargar lote y revisión)
  selector: () => `
    <div class="selector">
      <div class="sel-elegido js-elegido" hidden></div>
      <div class="sel-buscar selector js-buscar">
        <label class="btn btn-sec btn-ancho">▥ Escanear código de barras
          <input type="file" accept="image/*" capture="environment" class="js-foto-codigo" hidden></label>
        <div class="sel-estado leido js-estado" aria-live="polite"></div>
        <div class="separador">o</div>
        <input type="search" class="sel-q js-q" placeholder="Buscar por nombre o código" autocomplete="off"
               aria-label="Buscar producto">
        <div class="sel-opciones js-opciones"></div>
        <details class="sel-nuevo js-nuevo">
          <summary>+ No está en la lista: agregarlo</summary>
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
  productoElegido: (p, viaTexto) => `<span>✔ <b>${esc(p.nombre)}</b><br>
      <small>${esc(p.categoria)} · ${esc(viaTexto)}</small></span>
    <button type="button" class="btn-link" data-accion="cambiar-producto">Cambiar</button>`,
  codigoDesconocido: (codigo, sugerencia) => `El código <b>${esc(codigo)}</b> no está en tu lista.` +
    (sugerencia ? ` Según ${esc(sugerencia.fuente)} es «${esc(sugerencia.nombre)}».` : "") + " Revisa el nombre y agrégalo:",
};
