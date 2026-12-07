// ESCÁNER EN VIVO de códigos de barras (lo usa el selector de producto de comun.js).
// Al tocar "Escanear código de barras" se abre la cámara dentro de la app: apenas el código pasa por el recuadro,
// se reconoce solo (vibra, suena y elige el producto), sin apretar nada. Si cuesta (poca luz, código arrugado),
// "Tomar foto" envía la imagen al servidor, que la lee con su lector y, si falla, con la IA (el camino de siempre).
// El video se analiza en el celular: no sale del teléfono. Solo se envía una foto si se aprieta "Tomar foto".
// Lector: el del navegador (Chrome en Android y Mac); si no hay (iPhone, Windows), zxing en WebAssembly,
// alojado en /static/lector (licencia MIT en lector/LICENSE.txt), que se carga solo la primera vez que se usa.
// Si la cámara en vivo no se puede usar (página sin https, sin permiso), el botón saca una foto como antes.
const Escaner = (() => {
  const FORMATOS = ["EAN-13", "EAN-8", "UPC-A"];                    // los de productos de supermercado
  const NATIVOS = ["ean_13", "ean_8", "upc_a"];
  const disponible = () => window.isSecureContext && !!navigator.mediaDevices?.getUserMedia;

  // Dígito verificador (igual que el servidor): un código mal leído no se acepta
  function codigoValido(c) {
    if (!/^\d+$/.test(c) || ![8, 12, 13, 14].includes(c.length)) return false;
    const d = [...c].map(Number), cuerpo = d.slice(0, -1).reverse();
    const suma = cuerpo.reduce((s, x, i) => s + x * (i % 2 === 0 ? 3 : 1), 0);
    return (10 - suma % 10) % 10 === d[d.length - 1];
  }

  // ---------------------------------------------------------------- lector (uno solo, se prepara una vez)
  let lectorListo = null;
  function cargarScript(src) {
    return new Promise((ok, falla) => {
      const s = document.createElement("script");
      s.src = src; s.onload = ok; s.onerror = () => falla(new Error("No se pudo cargar el lector de códigos."));
      document.head.append(s);
    });
  }
  function lector() {
    return (lectorListo ??= (async () => {
      if ("BarcodeDetector" in window) {
        try {
          const sop = await BarcodeDetector.getSupportedFormats();
          const usar = NATIVOS.filter(f => sop.includes(f));
          if (usar.length) {
            const d = new BarcodeDetector({ formats:usar });
            return async lienzo => (await d.detect(lienzo)).map(b => b.rawValue);
          }
        } catch { /* sin lector del navegador: zxing */ }
      }
      await cargarScript("/static/lector/zxing-lector.js");
      // el .wasm se sirve desde nuestro servidor (no desde un CDN externo)
      ZXingWASM.setZXingModuleOverrides({ locateFile:(ruta, prefijo) => ruta.endsWith(".wasm") ? "/static/lector/" + ruta : prefijo + ruta });
      await ZXingWASM.prepareZXingModule({ fireImmediately:true });
      return async lienzo => {
        const ctx = lienzo.getContext("2d", { willReadFrequently:true });
        const r = await ZXingWASM.readBarcodes(ctx.getImageData(0, 0, lienzo.width, lienzo.height),
                                               { formats:FORMATOS, tryHarder:true, maxNumberOfSymbols:1 });
        return r.filter(x => x.isValid).map(x => x.text);
      };
    })().catch(e => { lectorListo = null; throw e; }));
  }

  // ---------------------------------------------------------------- aviso al reconocer: vibra y suena
  let audio = null;
  function avisar() {
    if (typeof vibrar === "function") vibrar(60); else navigator.vibrate?.(60);
    try {
      const o = audio.createOscillator(), g = audio.createGain();
      o.frequency.value = 1320; g.gain.setValueAtTime(.12, audio.currentTime);
      g.gain.exponentialRampToValueAtTime(.001, audio.currentTime + .12);
      o.connect(g).connect(audio.destination); o.start(); o.stop(audio.currentTime + .12);
    } catch { /* sin sonido: igual vibra */ }
  }

  // ---------------------------------------------------------------- la pantalla del escáner
  // alCodigo(texto): código reconocido en vivo. alFoto(File): foto tomada con "Tomar foto" o con la cámara del sistema.
  function abrir({ alCodigo, alFoto }) {
    try { audio ??= new (window.AudioContext || window.webkitAudioContext)(); audio.resume?.(); } catch { /* sin sonido */ }
    const capa = document.createElement("div");
    capa.className = "escaner";
    capa.setAttribute("role", "dialog");
    capa.setAttribute("aria-modal", "true");
    capa.setAttribute("aria-label", "Escanear código de barras");
    capa.innerHTML = `
      <video class="escaner-video" playsinline muted autoplay></video>
      <div class="escaner-marco" aria-hidden="true"><span class="escaner-linea"></span></div>
      <button type="button" class="escaner-cerrar" aria-label="Cerrar la cámara">
        <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"
             stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>
      <div class="escaner-pie">
        <p class="escaner-estado" aria-live="polite">Abriendo la cámara…</p>
        <div class="escaner-botones">
          <button type="button" class="btn escaner-foto" disabled>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                 stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 8h3l2-2.5h6L17 8h3v11H4z"/>
              <circle cx="12" cy="13" r="3.5"/></svg>Tomar foto</button>
          <button type="button" class="btn btn-sec escaner-luz" aria-pressed="false" hidden>Linterna</button>
        </div>
      </div>`;
    document.body.append(capa);
    document.documentElement.classList.add("con-escaner");
    const $e = s => capa.querySelector(s), video = $e("video"), estado = $e(".escaner-estado");
    const lienzo = document.createElement("canvas");
    let flujo = null, activo = true, ultimo = "", vecesIgual = 0, buscando = false;
    const anterior = document.activeElement;

    function cerrar() {
      if (!activo) return;
      activo = false;
      flujo?.getTracks().forEach(t => t.stop());
      document.removeEventListener("visibilitychange", alOcultar);
      document.removeEventListener("keydown", alTecla);
      document.documentElement.classList.remove("con-escaner");
      capa.remove();
      anterior?.focus?.({ preventScroll:true });
    }
    const alOcultar = () => { if (document.hidden) cerrar(); };   // la cámara no queda encendida en segundo plano
    const alTecla = e => { if (e.key === "Escape") cerrar(); };
    document.addEventListener("visibilitychange", alOcultar);
    document.addEventListener("keydown", alTecla);
    $e(".escaner-cerrar").addEventListener("click", cerrar);
    $e(".escaner-cerrar").focus({ preventScroll:true });

    // si no hay cámara en vivo: se ofrece la cámara del sistema (foto), que es un toque del usuario
    function sinVivo(texto) {
      estado.textContent = texto;
      $e(".escaner-botones").innerHTML = `<label class="btn escaner-foto">Sacar una foto del código
        <input type="file" accept="image/*" capture="environment" hidden></label>`;
      $e(".escaner-botones input").addEventListener("change", e => {
        const f = e.target.files[0];
        cerrar();
        if (f) alFoto(f);
      });
    }

    // "Tomar foto": el cuadro actual completo, al servidor (lector + IA de respaldo)
    $e(".escaner-foto").addEventListener("click", () => {
      if (!video.videoWidth) return;
      lienzo.width = video.videoWidth; lienzo.height = video.videoHeight;
      lienzo.getContext("2d").drawImage(video, 0, 0);
      lienzo.toBlob(b => { cerrar(); if (b) alFoto(new File([b], "codigo.jpg", { type:"image/jpeg" })); }, "image/jpeg", .92);
    });

    // Cada ~150 ms se lee la franja central (donde está el recuadro). Se acepta un código cuando se lee igual
    // dos veces seguidas y su dígito verificador cuadra: así no se elige un producto por una lectura a medias.
    async function buscar(leer) {
      if (!activo) return;
      if (!buscando && video.readyState >= 2 && video.videoWidth) {
        buscando = true;
        try {
          const w = video.videoWidth, h = video.videoHeight, cw = Math.round(w * .86), ch = Math.round(h * .5);
          const escala = Math.min(1, 1000 / cw);
          lienzo.width = Math.round(cw * escala); lienzo.height = Math.round(ch * escala);
          lienzo.getContext("2d", { willReadFrequently:true })
            .drawImage(video, (w - cw) / 2, (h - ch) / 2, cw, ch, 0, 0, lienzo.width, lienzo.height);
          const codigo = (await leer(lienzo)).find(codigoValido);
          if (codigo) {
            vecesIgual = codigo === ultimo ? vecesIgual + 1 : 1;
            ultimo = codigo;
            if (vecesIgual >= 2 && activo) {
              avisar();
              capa.classList.add("leido");
              estado.textContent = `Código ${codigo}`;
              setTimeout(() => { cerrar(); alCodigo(codigo); }, 280);
              return;
            }
          }
        } catch { /* un cuadro que no se pudo leer: se sigue con el próximo */ }
        buscando = false;
      }
      setTimeout(() => buscar(leer), 150);
    }

    (async () => {
      try {
        flujo = await navigator.mediaDevices.getUserMedia({ audio:false,
          video:{ facingMode:{ ideal:"environment" }, width:{ ideal:1280 }, height:{ ideal:720 } } });
      } catch (err) {
        sinVivo(err?.name === "NotAllowedError"
          ? "No hay permiso para usar la cámara aquí. Puedes sacar una foto del código:"
          : "No se pudo abrir la cámara. Puedes sacar una foto del código:");
        return;
      }
      if (!activo) { flujo.getTracks().forEach(t => t.stop()); return; }
      video.srcObject = flujo;
      try { await video.play(); } catch { /* algunos navegadores ya lo reproducen solos */ }
      $e(".escaner-foto").disabled = false;
      const pista = flujo.getVideoTracks()[0], capac = pista.getCapabilities?.() || {};
      if (capac.focusMode?.includes("continuous"))
        pista.applyConstraints({ advanced:[{ focusMode:"continuous" }] }).catch(() => {});
      if (capac.torch) {
        const luz = $e(".escaner-luz");
        luz.hidden = false;
        luz.addEventListener("click", () => {
          const on = luz.getAttribute("aria-pressed") !== "true";
          pista.applyConstraints({ advanced:[{ torch:on }] }).then(() => luz.setAttribute("aria-pressed", String(on))).catch(() => {});
        });
      }
      estado.textContent = "Apunta al código de barras: se reconoce solo.";
      try {
        const leer = await lector();
        if (activo) buscar(leer);
      } catch {
        estado.textContent = "No se pudo preparar el reconocimiento automático. Usa «Tomar foto».";
      }
    })();
    return { cerrar };
  }

  return { disponible, abrir, codigoValido };
})();
