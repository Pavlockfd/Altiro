// Portada de la demo: el logo llega rápido y, al tocarlo (o "Entrar"), vuela a la cabecera y la app aparece detrás.
// Va justo después de la portada en index.html (antes de pintar la página), así quien ya entró en esta sesión del
// navegador no la ve parpadear. No aparece si se abre directo el recorrido guiado (/?recorrido=1). Estilos en portada.css.
(() => {
  const portada = document.getElementById("portada");
  const CLAVE = "altiro_portada_vista";
  if (sessionStorage.getItem(CLAVE) || new URLSearchParams(location.search).has("recorrido")) {
    portada.remove();
    return;
  }
  const raiz = document.documentElement;
  raiz.classList.add("con-portada");   // la página de atrás no se desplaza
  // el foco va a la portada (no al logo), para que no aparezca el marco de foco al cargar; con Tab se llega al logo
  portada.focus({ preventScroll:true });
  const calma = matchMedia("(prefers-reduced-motion: reduce)").matches;
  let entrando = false;

  function entrar() {
    if (entrando) return;
    entrando = true;
    sessionStorage.setItem(CLAVE, "1");
    raiz.classList.remove("con-portada");
    const vuelo = portada.querySelector(".portada-vuelo"), img = portada.querySelector(".portada-logo img");
    const destino = document.querySelector("header .logo-img");
    // el logo queda completo y quieto antes de volar (también si se tocó antes de terminar de llegar)
    Object.assign(img.style, { animation:"none", opacity:"1", clipPath:"none", transform:"none" });
    portada.classList.add("saliendo");
    const a = img.getBoundingClientRect(), b = destino?.getBoundingClientRect();
    if (!calma && b && b.width) {
      raiz.classList.add("portada-volando");
      vuelo.style.transform = `translate(${b.left - a.left}px, ${b.top - a.top}px) scale(${b.width / a.width})`;
    }
    setTimeout(() => { portada.remove(); raiz.classList.remove("portada-volando"); }, calma ? 0 : 580);
  }
  document.getElementById("portadaEntrar").addEventListener("click", entrar);
  document.getElementById("portadaBoton").addEventListener("click", entrar);
})();
