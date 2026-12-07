// Portada "Prueba la demo · AlTiro": el logo es el botón para entrar. Va justo después de la portada en index.html
// (antes de pintar la página), así quien ya entró en esta sesión del navegador no la ve parpadear.
// No aparece si se abre directo el recorrido guiado (/?recorrido=1).
(() => {
  const portada = document.getElementById("portada");
  const CLAVE = "altiro_portada_vista";
  if (sessionStorage.getItem(CLAVE) || new URLSearchParams(location.search).has("recorrido")) {
    portada.remove();
    return;
  }
  document.documentElement.classList.add("con-portada");   // la página de atrás no se desplaza
  const boton = document.getElementById("portadaEntrar");
  boton.focus({ preventScroll:true });
  boton.addEventListener("click", () => {
    sessionStorage.setItem(CLAVE, "1");
    document.documentElement.classList.remove("con-portada");
    const rapido = matchMedia("(prefers-reduced-motion: reduce)").matches;
    portada.classList.add("saliendo");
    setTimeout(() => portada.remove(), rapido ? 0 : 450);
  });
})();
