"""Seguridad de AlTiro: una barrera que revisa cada pedido antes de que llegue a la app.

En orden:
1. **Host conocido** (contra "DNS rebinding": una página maliciosa que apunta su dominio a este servidor para
   hablarle desde el navegador del encargado). Se aceptan localhost, direcciones IP y los nombres de ALTIRO_HOSTS.
2. **Mismo origen** en todo lo que modifica datos: un sitio ajeno no puede aprobar, borrar ni cargar nada usando el
   navegador del encargado (CSRF). No hay CORS: solo la propia app puede leer las respuestas.
3. **Límite de pedidos por dirección** (contra avalanchas, adivinar la clave y gastar la cuota de la IA).
4. **Clave de acceso** (ALTIRO_CLAVE). Si está definida, todo exige iniciar sesión salvo la pantalla de entrada.
   La sesión es una cookie firmada, HttpOnly y SameSite=Strict, que dura 12 horas.
5. **Tamaño máximo del cuerpo** según la ruta: un envío gigante se corta sin leerlo entero (no llena el disco).
6. **Cabeceras de seguridad** en cada respuesta: política de contenido (CSP), sin incrustar en otros sitios, etc.
"""
from __future__ import annotations

import hashlib
import hmac
import ipaddress
import json
import logging
import os
import time
from collections import deque
from urllib.parse import urlsplit

CLAVE = os.getenv("ALTIRO_CLAVE", "")
def _nombre_host(h: str) -> str:
    """«https://altiro.onrender.com/» o «altiro.onrender.com:443» → «altiro.onrender.com» (perdona cómo se escriba)."""
    h = h.strip().lower()
    h = h.split("://", 1)[-1].split("/", 1)[0]
    return h.rsplit(":", 1)[0] if not h.startswith("[") else h


# Render da el nombre público en RENDER_EXTERNAL_HOSTNAME: se acepta solo, sin tener que copiarlo a ALTIRO_HOSTS
HOSTS = {_nombre_host(h) for h in (os.getenv("ALTIRO_HOSTS", "") + "," + os.getenv("RENDER_EXTERNAL_HOSTNAME", ""))
         .split(",") if h.strip()}
_HOSTS_AVISADOS: set[str] = set()   # cada dirección rechazada se anota una vez en el registro
DETRAS_DE_PROXY = os.getenv("ALTIRO_PROXY", "0") == "1"   # solo si un proxy propio (HTTPS) pone X-Forwarded-*
COOKIE = "altiro_sesion"
DURACION_SESION = 12 * 3600

if CLAVE and len(CLAVE) < 8:
    raise SystemExit("ALTIRO_CLAVE debe tener al menos 8 caracteres.")

KB, MB = 1024, 1024 * 1024
# Tamaño máximo del cuerpo por ruta (lo demás: 64 KB, de sobra para cualquier formulario)
MAX_CUERPO = {"/api/etiqueta": 9 * MB, "/api/codigo-barras": 9 * MB, "/api/catalogo/importar": 6 * MB,
              "/api/ventas/importar": 6 * MB}
MAX_CUERPO_DEFECTO = 64 * KB

# Pedidos por dirección: (ruta o prefijo, solo POST, máximo, en segundos). Se aplica la primera que calce.
LIMITES = [
    ("/api/sesion", True, 10, 60),             # intentos de clave
    ("/api/etiqueta", True, 30, 60),           # cada una puede gastar cuota de IA
    ("/api/codigo-barras", True, 30, 60),
    ("/api/catalogo/importar", True, 10, 60),
    ("/api/ventas/importar", True, 10, 60),
    ("/api/pruebas/", True, 30, 60),
    ("/api/", False, 600, 60),                 # el resto de la API
]
LIMITAR = True                               # las pruebas automáticas lo apagan (salvo las de seguridad)
_VENTANAS: dict[tuple[str, str], deque] = {}
_MAX_DIRECCIONES = 20_000

PUBLICAS = ("/entrar", "/api/sesion", "/api/salud", "/static/comun.css", "/static/comun.js", "/static/vistas.js")

# 'wasm-unsafe-eval': deja compilar el lector de códigos de barras (WebAssembly, /static/lector/) en celulares
# sin lector propio (iPhone). No habilita eval() de JavaScript.
CSP = ("default-src 'self'; img-src 'self' blob: data:; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval'; "
       "style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
       "form-action 'self'; object-src 'none'")
CABECERAS = [
    (b"content-security-policy", CSP.encode()),
    (b"x-content-type-options", b"nosniff"),
    (b"x-frame-options", b"DENY"),
    (b"referrer-policy", b"no-referrer"),
    (b"permissions-policy", b"camera=(self), microphone=(), geolocation=(), payment=()"),
    (b"cross-origin-opener-policy", b"same-origin"),
    (b"cross-origin-resource-policy", b"same-origin"),
]


# ---------------------------------------------------------------- sesión

def _firma(texto: str) -> str:
    llave = hashlib.sha256(("altiro-sesion|" + CLAVE).encode()).digest()
    return hmac.new(llave, texto.encode(), hashlib.sha256).hexdigest()


def crear_sesion() -> str:
    vence = str(int(time.time()) + DURACION_SESION)
    return f"{vence}.{_firma(vence)}"


def sesion_valida(token: str | None) -> bool:
    if not CLAVE:
        return True
    try:
        vence, firma = (token or "").split(".", 1)
        return hmac.compare_digest(firma, _firma(vence)) and int(vence) > time.time()
    except ValueError:
        return False


def clave_correcta(intento: str) -> bool:
    return bool(CLAVE) and hmac.compare_digest(intento.encode("utf-8"), CLAVE.encode("utf-8"))


# Intentos fallidos en total (de cualquier dirección): frena a quien adivina desde muchas direcciones a la vez
MAX_FALLOS, VENTANA_FALLOS = 30, 300
_FALLOS: deque = deque()


def _podar_fallos() -> None:
    ahora = time.monotonic()
    while _FALLOS and ahora - _FALLOS[0] > VENTANA_FALLOS:
        _FALLOS.popleft()


def anotar_fallo() -> None:
    _podar_fallos()
    _FALLOS.append(time.monotonic())


def demasiados_fallos() -> bool:
    _podar_fallos()
    return LIMITAR and len(_FALLOS) >= MAX_FALLOS


def cookie_sesion(token: str, segura: bool, borrar: bool = False) -> str:
    partes = [f"{COOKIE}={'' if borrar else token}", "Path=/", "HttpOnly", "SameSite=Strict",
              f"Max-Age={0 if borrar else DURACION_SESION}"]
    if segura:
        partes.append("Secure")
    return "; ".join(partes)


# ---------------------------------------------------------------- ayudas

def _cabeceras(scope) -> dict[str, str]:
    return {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}


def _host_permitido(host: str) -> bool:
    nombre = host.rsplit(":", 1)[0] if not host.startswith("[") else host.split("]")[0] + "]"
    nombre = nombre.strip("[]").lower()
    if nombre in ("localhost", "testserver") or nombre in HOSTS or "*" in HOSTS:
        return True
    try:
        ipaddress.ip_address(nombre)     # acceso por IP (ej. el celular en la misma red wifi)
        return True
    except ValueError:
        return False


def direccion(scope, cab: dict[str, str]) -> str:
    if DETRAS_DE_PROXY and cab.get("x-forwarded-for"):
        return cab["x-forwarded-for"].split(",")[0].strip()
    return (scope.get("client") or ("?", 0))[0]


def es_https(scope, cab: dict[str, str]) -> bool:
    return scope.get("scheme") == "https" or (DETRAS_DE_PROXY and cab.get("x-forwarded-proto") == "https")


def _excede_limite(ip: str, ruta: str, metodo: str) -> int:
    """0 si puede pasar; si no, segundos a esperar."""
    if not LIMITAR or ruta == "/api/salud":   # el vigilante siempre debe poder preguntar si está vivo
        return 0
    for prefijo, solo_post, maximo, ventana in LIMITES:
        if ruta.startswith(prefijo) and (not solo_post or metodo == "POST"):
            break
    else:
        return 0
    if len(_VENTANAS) > _MAX_DIRECCIONES:   # muchas direcciones distintas: se olvida lo antiguo
        _VENTANAS.clear()
    marcas = _VENTANAS.setdefault((ip, prefijo), deque())
    ahora = time.monotonic()
    while marcas and ahora - marcas[0] > ventana:
        marcas.popleft()
    if len(marcas) >= maximo:
        return int(ventana - (ahora - marcas[0])) + 1
    marcas.append(ahora)
    return 0


async def _responder(send, estado: int, detalle: str, extra: list | None = None):
    cuerpo = json.dumps({"detail": detalle}, ensure_ascii=False).encode("utf-8")
    await send({"type": "http.response.start", "status": estado,
                "headers": [(b"content-type", b"application/json; charset=utf-8"),
                            (b"content-length", str(len(cuerpo)).encode())] + CABECERAS + (extra or [])})
    await send({"type": "http.response.body", "body": cuerpo})


# ---------------------------------------------------------------- la barrera

class Barrera:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cab = _cabeceras(scope)
        ruta, metodo = scope["path"], scope["method"]

        # 1. Host conocido (salvo /api/salud, que solo dice «estoy vivo»: la usa el chequeo interno del hosting)
        if not _host_permitido(cab.get("host", "")) and not (ruta == "/api/salud" and metodo in ("GET", "HEAD")):
            if cab.get("host", "") not in _HOSTS_AVISADOS and len(_HOSTS_AVISADOS) < 20:
                _HOSTS_AVISADOS.add(cab.get("host", ""))
                logging.getLogger("altiro").warning("Dirección rechazada: %r (agrégala a ALTIRO_HOSTS si es la tuya)",
                                                    cab.get("host", "")[:100])
            return await _responder(send, 400, "Dirección no reconocida. Agrega este nombre a ALTIRO_HOSTS.")

        # 2. Mismo origen para todo lo que cambia datos
        if metodo not in ("GET", "HEAD", "OPTIONS"):
            origen = cab.get("origin")
            # "null" lo mandan páginas aisladas o archivos locales: la app nunca lo hace, así que se rechaza
            if origen and (origen == "null" or urlsplit(origen).netloc.lower() != cab.get("host", "").lower()):
                return await _responder(send, 403, "Pedido desde otro sitio: rechazado.")
            if cab.get("sec-fetch-site") in ("cross-site", "same-site"):
                return await _responder(send, 403, "Pedido desde otro sitio: rechazado.")
        if metodo == "OPTIONS":
            return await _responder(send, 405, "Método no permitido.")

        # 3. Límite de pedidos
        espera = _excede_limite(direccion(scope, cab), ruta, metodo)
        if espera:
            return await _responder(send, 429, f"Demasiados pedidos seguidos. Espera {espera} s e intenta de nuevo.",
                                    [(b"retry-after", str(espera).encode())])

        # 4. Clave de acceso
        if CLAVE and not ruta.startswith(PUBLICAS):
            token = None
            for parte in cab.get("cookie", "").split(";"):
                k, _, v = parte.strip().partition("=")
                if k == COOKIE:
                    token = v
            if not sesion_valida(token):
                if metodo == "GET" and not ruta.startswith("/api/"):
                    destino = "/entrar?volver=" + ruta
                    await send({"type": "http.response.start", "status": 303,
                                "headers": [(b"location", destino.encode("latin-1", "ignore"))] + CABECERAS})
                    return await send({"type": "http.response.body", "body": b""})
                return await _responder(send, 401, "Inicia sesión para continuar.")

        # 5. Tamaño del cuerpo
        maximo = MAX_CUERPO.get(ruta, MAX_CUERPO_DEFECTO)
        largo = cab.get("content-length")
        if largo is not None:
            if not largo.isdigit():
                return await _responder(send, 400, "Pedido mal formado.")
            if int(largo) > maximo:
                return await _responder(send, 413, f"El envío pesa más de {maximo // MB or 1} MB.")
        recibido, cortado = 0, False

        async def recibir():
            # Envío sin largo declarado (por trozos): se cuenta lo recibido y, pasado el máximo, se responde 413
            # y la app ve una desconexión (deja de leer). Nada más del envío se guarda en memoria.
            nonlocal recibido, cortado
            if cortado:
                return {"type": "http.disconnect"}
            mensaje = await receive()
            if mensaje["type"] == "http.request":
                recibido += len(mensaje.get("body", b""))
                if recibido > maximo:
                    cortado = True
                    if not iniciada:
                        await _responder(send, 413, f"El envío pesa más de {maximo // MB or 1} MB.")
                    return {"type": "http.disconnect"}
            return mensaje

        # 6. Cabeceras de seguridad (y sin caché para los datos)
        iniciada = False

        async def enviar(mensaje):
            nonlocal iniciada
            if cortado:            # ya se respondió 413: lo que la app intente responder se descarta
                return
            if mensaje["type"] == "http.response.start":
                iniciada = True
                h = [(k, v) for k, v in mensaje.get("headers", []) if k.lower() != b"server"] + CABECERAS
                if ruta.startswith("/api/"):
                    h.append((b"cache-control", b"no-store"))
                elif not any(k.lower() == b"cache-control" for k, _ in h):
                    # páginas y archivos de la app: el navegador los guarda, pero pregunta si cambiaron antes de
                    # usarlos (con la ETag responde "sin cambios" al tiro). Así una versión nueva se ve al recargar.
                    h.append((b"cache-control", b"no-cache"))
                if es_https(scope, cab):
                    h.append((b"strict-transport-security", b"max-age=31536000"))
                mensaje = {**mensaje, "headers": h}
            await send(mensaje)

        try:
            await self.app(scope, recibir, enviar)
        except Exception:
            if not cortado:
                raise
