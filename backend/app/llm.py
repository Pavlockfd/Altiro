"""
IA de visión de AlTiro: lee la fecha de vencimiento (y, de respaldo, los dígitos del código de barras) en una foto.

Proveedor (variable de entorno LLM_PROVIDER):
  - "gemini"  Google AI Studio (GEMINI_API_KEY, LLM_MODEL; por defecto gemini-3.5-flash-lite).
  - "mock"    sin clave: respuesta de ejemplo, sin red. Sirve para desarrollar y como respaldo en la demo.

Regla de diseño: la IA solo LEE. Los precios los calcula el motor (riesgo.py) y los aprueba una persona; los
mensajes y carteles salen de plantillas con el precio aprobado, así que la IA no puede cambiar un precio.
"""
from __future__ import annotations

import json
import os
import re

PROVIDER = os.getenv("LLM_PROVIDER", "mock").lower()   # el equipo usa "gemini" (Flash-Lite)
MODEL = os.getenv("LLM_MODEL", "")
# Tope diario propio, por debajo de la cuota del proveedor (Flash-Lite gratis: ~500/día por proyecto)
MAX_DIARIO = int(os.getenv("LLM_MAX_DIARIO", "400"))

# Ajustes de lectura de etiquetas (medidos con backend/eval/evaluar.py)
PROMPT_VERSION = os.getenv("LLM_PROMPT", "v2")                     # v1 = prompt original, v2 = formatos ampliados
VALIDAR_TEXTO = os.getenv("LLM_VALIDAR_TEXTO", "1") == "1"         # revisa la fecha contra el texto transcrito
RESPUESTA_JSON = os.getenv("LLM_JSON", "1") == "1"                 # Gemini: fuerza respuesta JSON
RESOLUCION = os.getenv("LLM_RESOLUCION", "").lower()               # Gemini: low | medium | high ("" = por defecto)

import calendar
import hashlib
import time
from datetime import date as _date
_CACHE: dict[str, dict] = {}          # misma foto => misma respuesta, sin gastar cuota
MAX_CACHE = 2000
_USO = {"dia": _date.today(), "n": 0}


PROVEEDOR_CONFIGURADO = PROVIDER
# Panel de pruebas: con un escenario activo, la lectura de fechas devuelve una respuesta simulada (sin gastar cuota)
ESCENARIO: dict = {"clave": None, "datos": None}


def modo() -> str:
    if ESCENARIO["clave"]:
        return "simulada"
    return "ejemplo" if PROVIDER == "mock" else "real"


def cambiar_modo(nuevo: str, clave: str | None = None, datos: dict | None = None) -> None:
    global PROVIDER
    if nuevo == "real":
        PROVIDER = PROVEEDOR_CONFIGURADO
        ESCENARIO.update(clave=None, datos=None)
    else:
        ESCENARIO.update(clave=clave, datos=datos)


def uso() -> dict:
    return {"proveedor": PROVIDER, "modelo": MODEL, "llamadas_hoy": _USO["n"], "tope_diario": MAX_DIARIO,
            "modo": modo()}


def _resolver_fechas(valor, hoy: _date):
    """'{+10}' -> fecha a 10 días; ':dmy' -> 15/12/26; ':my' -> 12/2026; ':m01' -> primer día de ese mes."""
    from datetime import timedelta
    if isinstance(valor, dict):
        return {k: _resolver_fechas(v, hoy) for k, v in valor.items()}
    if not isinstance(valor, str):
        return valor

    def sub(m):
        f = hoy + timedelta(days=int(m.group(1)))
        fmt = m.group(2)
        return {"dmy": f.strftime("%d/%m/%y"), "my": f.strftime("%m/%Y"),
                "m01": f.replace(day=1).isoformat()}.get(fmt, f.isoformat())
    return re.sub(r"\{([+-]\d+)(?::(\w+))?\}", sub, valor)


def _gastar_cuota() -> None:
    if _USO["dia"] != _date.today():
        _USO.update(dia=_date.today(), n=0)
    if _USO["n"] >= MAX_DIARIO:
        raise RuntimeError("tope diario")
    _USO["n"] += 1

# ---------------------------------------------------------------- prompts

PROMPT_ETIQUETA = """Lees fechas impresas en envases de productos para un almacén chileno.
El producto ya lo identifica la persona; tu única tarea es la FECHA DE VENCIMIENTO que se ve en la foto.

Responde únicamente con JSON válido, sin texto adicional:
{"fecha_vencimiento": "AAAA-MM-DD"|null, "solo_mes_anio": bool, "fecha_elaboracion": "AAAA-MM-DD"|null,
 "texto_fecha": str|null, "texto_leido": str, "producto_visible": str|null, "confianza": "alta"|"media"|"baja"}

Reglas:
- Vencimiento se indica con "Vence", "Venc.", "VEN", "V:", "FV:", "F.V.", "Consumir antes de",
  "Consumir preferentemente antes de", "Caducidad", "Best before", "BB", "EXP", "Validade".
- "Elaborado", "Elab.", "Envasado", "ENV", "Fabricación", "FAB", "E:", "FE:", "PRO" NO son vencimiento:
  esa fecha va en "fecha_elaboracion".
- Si hay una sola fecha sin rótulo, úsala como vencimiento con confianza "media".
- Formato chileno: día/mes/año (DD/MM/AA o DD-MM-AAAA). Convierte a AAAA-MM-DD. Años de 2 dígitos son 20AA.
- Meses en letras: ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC (o en inglés).
- Si solo aparecen mes y año (ej. "MAY 2027", "05/27", "EXP 09/2030"): "solo_mes_anio": true y usa el día 01.
  NO inventes el día.
- "texto_fecha": copia EXACTA de la fecha de vencimiento tal como está impresa (ej. "V:02/04/27").
- "texto_leido": todo el texto con fechas, lotes y horas que se vea cerca de la fecha.
- "producto_visible": nombre o marca si se lee en la foto; si no, null.
- Si la fecha no se lee con claridad, usa null y confianza "baja". Nunca adivines dígitos.
- Ojo con horas (14:25) y números de lote: no son fechas.
"""

PROMPT_ETIQUETA_V2 = """Lees fechas impresas en envases de productos para un almacén chileno.
El producto ya lo identifica la persona; tu única tarea es la FECHA DE VENCIMIENTO que se ve en la foto.
La foto puede venir rotada, sobre vidrio, metal o plástico brillante, y la fecha suele estar impresa con
puntitos (inyección de tinta) junto a un número de lote y una hora.

Responde únicamente con JSON válido, sin texto adicional:
{"fecha_vencimiento": "AAAA-MM-DD"|null, "solo_mes_anio": bool, "fecha_elaboracion": "AAAA-MM-DD"|null,
 "texto_fecha": str|null, "texto_leido": str, "producto_visible": str|null, "confianza": "alta"|"media"|"baja"}

Rótulos:
- Vencimiento: "Vence", "Venc.", "VEN", "V:", "FV:", "F.V.", "Consumir antes de",
  "Consumir preferentemente antes (del fin) de", "Caducidad", "Best before", "BB", "EXP", "Validade".
- "Elaborado", "Elab.", "Envasado", "ENV", "Fabricación", "FAB", "E:", "FE:", "PRO" NO son vencimiento:
  esa fecha va en "fecha_elaboracion".
- Muchas fechas vienen SIN rótulo. Si hay una sola fecha en la foto, es el vencimiento.

Formato: en Chile SIEMPRE es día, mes, año (nunca mes/día). Convierte a AAAA-MM-DD; años de 2 dígitos son 20AA.
Los separadores pueden ser "/", "-", ".", espacios o ninguno. Ejemplos:
  "VENC:03/09/29" -> 2029-09-03      "25 10 27 08:30 CP02" -> 2027-10-25
  "0612 27 11:05" -> 2027-12-06      "170328 4B" -> 2028-03-17 (DDMMAA pegado)
  "15-04-2028 M2" -> 2028-04-15      "21 ENE 27 06:40" -> 2027-01-21
  "2028.06.30" -> 2028-06-30 (si el año de 4 dígitos va primero, es año-mes-día)
- Meses en letras: ENE FEB MAR ABR MAY JUN JUL AGO SEP OCT NOV DIC (o en inglés).
- Si solo aparecen mes y año (ej. "02 2029", "MAY 2027", "05/27", "EXP 09/2030"): "solo_mes_anio": true y usa
  el día 01. NO inventes el día.

Qué NO es fecha: horas (14:25), números de lote (suelen empezar con L o mezclar letras: "L118B4",
"3107K1004C", "CP03") y códigos de planta.

Campos:
- "texto_fecha": copia EXACTA de la fecha de vencimiento tal como está impresa, con sus separadores
  (ej. "V:22/03/27", "1408 27"). Llénalo siempre que veas una fecha, aunque dudes de algún dígito.
- "texto_leido": todo el texto con fechas, lotes y horas que se vea cerca de la fecha.
- "producto_visible": nombre o marca si se lee en la foto; si no, null.
- En impresión de puntitos se confunden 0/8, 1/7, 3/8 y 5/6: si dudas entre dos dígitos, confianza "baja".
- Si la fecha no se lee, "fecha_vencimiento": null y confianza "baja". Nunca adivines dígitos.
"""


def prompt_etiqueta() -> str:
    return PROMPT_ETIQUETA_V2 if PROMPT_VERSION == "v2" else PROMPT_ETIQUETA

PROMPT_CODIGO = """En la foto hay un código de barras de un producto. Lee los dígitos impresos bajo las barras.
Responde únicamente con JSON: {"codigo": "solo dígitos"|null}. Si no se leen todos con claridad, null."""

# ---------------------------------------------------------------- llamada al modelo


def _llamar(prompt: str, imagen: bytes | None = None, media_type: str = "image/jpeg") -> str:
    if PROVIDER != "mock":
        _gastar_cuota()
    if PROVIDER == "gemini":
        from google import genai
        from google.genai import types
        cliente = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        partes = ([types.Part.from_bytes(data=imagen, mime_type=media_type)] if imagen else []) + [prompt]
        config = {}
        if RESPUESTA_JSON:
            config["response_mime_type"] = "application/json"
        if imagen and RESOLUCION in ("low", "medium", "high"):
            config["media_resolution"] = f"MEDIA_RESOLUTION_{RESOLUCION.upper()}"
        return cliente.models.generate_content(model=MODEL or "gemini-3.5-flash-lite", contents=partes,
                                               config=types.GenerateContentConfig(**config) if config else None).text

    raise RuntimeError("mock")


def _json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto, re.S)
    return json.loads(m.group(0) if m else texto)


# ---------------------------------------------------------------- funciones públicas


ESPERAS_REINTENTO = (1.0, 3.0)   # segundos entre intentos ante fallas pasajeras (2 reintentos)
# Error 429 por límite POR MINUTO del plan gratis: se espera lo que Gemini sugiera (o esto), con un tope
ESPERAS_LIMITE_MINUTO = (10.0, 25.0)
TOPE_ESPERA_LIMITE = 40.0


def _codigo(e: Exception):
    return getattr(e, "code", None) or getattr(e, "status_code", None)


def _es_limite_diario(e: Exception) -> bool:
    """429 por cuota DIARIA agotada: reintentar no sirve hasta mañana."""
    texto = str(e).lower()
    return _codigo(e) == 429 and ("perday" in texto or "per day" in texto or "per_day" in texto)


def _es_limite_minuto(e: Exception) -> bool:
    """429 por demasiadas solicitudes por minuto: se resuelve esperando unos segundos."""
    return _codigo(e) == 429 and not _es_limite_diario(e)


def _espera_sugerida(e: Exception) -> float | None:
    """Gemini suele decir cuánto esperar: 'Please retry in 17.3s' o retryDelay '17s'."""
    m = re.search(r"retry(?:delay)?\W+(?:in\s+)?(\d+(?:\.\d+)?)s", str(e), re.I)
    return float(m.group(1)) if m else None


def _es_pasajero(e: Exception) -> bool:
    """Fallas que suelen resolverse solas: caída del servidor del proveedor, red, o respuesta mal formada."""
    if isinstance(e, (json.JSONDecodeError, ConnectionError, TimeoutError)):
        return True
    codigo = getattr(e, "code", None) or getattr(e, "status_code", None)
    if isinstance(codigo, int):
        return codigo >= 500
    return e.__class__.__name__ in ("ServerError", "ConnectError", "ReadTimeout", "ConnectTimeout",
                                    "RemoteProtocolError", "ServiceUnavailable")


def _mensaje_error(e: Exception) -> str:
    """Explicación para la persona que usa la app (encargado o jurado)."""
    codigo = getattr(e, "code", None) or getattr(e, "status_code", None)
    if str(e) == "tope diario":
        return "Se alcanzó el límite diario de lecturas con IA. Ingresa la fecha de vencimiento a mano."
    if _es_limite_diario(e):
        return "Se acabó la cuota diaria de lecturas con IA. Ingresa la fecha a mano; mañana vuelve a funcionar."
    if codigo == 429:
        return ("Llegaron muchas fotos seguidas y la IA pidió esperar. Ya se reintentó sin éxito: "
                "espera un minuto o ingresa la fecha a mano.")
    if codigo in (400, 401, 403, 404):
        return "El servicio de lectura no está bien configurado (clave o modelo). Ingresa la fecha a mano y avisa al equipo."
    if isinstance(e, json.JSONDecodeError):
        return "La IA respondió algo que no se pudo interpretar. Intenta con otra foto o ingresa la fecha a mano."
    return "El servicio de lectura no respondió. Intenta de nuevo en unos segundos o ingresa la fecha a mano."


def _llamar_con_reintentos(prompt: str, imagen: bytes | None, media_type: str) -> dict:
    """Reintenta las fallas que se resuelven solas: caídas del proveedor (esperas cortas) y el límite por minuto
    del plan gratis (espera lo que pida Gemini, con tope). La cuota diaria agotada no se reintenta."""
    caidas = limites = 0
    while True:
        try:
            return _json(_llamar(prompt, imagen, media_type))
        except Exception as e:
            if _es_limite_minuto(e) and limites < len(ESPERAS_LIMITE_MINUTO):
                espera = _espera_sugerida(e) or ESPERAS_LIMITE_MINUTO[limites]
                time.sleep(min(espera + 1, TOPE_ESPERA_LIMITE) if ESPERAS_LIMITE_MINUTO[limites] else 0)
                limites += 1
            elif _es_pasajero(e) and caidas < len(ESPERAS_REINTENTO):
                time.sleep(ESPERAS_REINTENTO[caidas])
                caidas += 1
            else:
                raise


def _fecha_valida(f) -> str | None:
    try:
        return _date.fromisoformat(str(f)).isoformat() if f else None
    except ValueError:
        return None


_MARCAS_ES = re.compile(r"venc|vence|\bven\b|\bv\s*:|\bfv\b|f\.\s*v|consumir|caducidad|elab|envas|fecha", re.I)
_MARCAS_EN = re.compile(r"best|\bbb\b|use by|\bexp\b|expir|sell by", re.I)
_NUM_FECHA = re.compile(r"(\d{1,2})\s*[./\-\s]\s*(\d{1,2})\s*[./\-\s]\s*(\d{2,4})")


def _es_ambigua(texto_fecha: str | None, texto_leido: str | None) -> bool:
    """¿Día y mes podrían estar invertidos? Solo si la etiqueta NO está en español y ambos son <= 12.

    En Chile el orden es día/mes; la duda real es en importados con rótulos en inglés (ej. "BEST BEFORE 03/04/26").
    """
    m = _NUM_FECHA.search(texto_fecha or "")
    if not m:
        return False
    a, b = int(m.group(1)), int(m.group(2))
    if a > 12 or b > 12 or a == b:
        return False
    texto = f"{texto_fecha} {texto_leido}"
    return bool(_MARCAS_EN.search(texto)) and not _MARCAS_ES.search(texto)


def _ultimo_dia(f: str) -> str:
    d = _date.fromisoformat(f)
    return d.replace(day=calendar.monthrange(d.year, d.month)[1]).isoformat()


_MESES = {m: i for i, ms in enumerate([("ENE", "JAN"), ("FEB",), ("MAR",), ("ABR", "APR"), ("MAY",), ("JUN",),
                                        ("JUL",), ("AGO", "AUG"), ("SEP", "SET"), ("OCT",), ("NOV",),
                                        ("DIC", "DEC")], 1) for m in ms}
_MES_TXT = "|".join(_MESES)
_SEP = r"[./\-\s]+"
# Orden importa: del formato más específico al más general. Los ":" nunca separan fechas (son horas).
_PATRONES_TEXTO = [
    ("ymd", re.compile(rf"(?<!\d)(20\d\d){_SEP}(\d{{1,2}}){_SEP}(\d{{1,2}})(?!\d)")),
    ("dmy", re.compile(rf"(?<!\d)(\d{{1,2}}){_SEP}(\d{{1,2}}){_SEP}(\d{{4}}|\d{{2}})(?![\d:])")),
    ("dMy", re.compile(rf"(?<!\d)(\d{{1,2}})[./\-\s]*({_MES_TXT})[A-Z]*[./\-\s]*(\d{{4}}|\d{{2}})(?![\d:])", re.I)),
    ("ddmm_y", re.compile(r"(?<!\d)(\d{2})(\d{2})\s+(\d{2}|\d{4})(?![\d:])")),          # "1408 27"
    ("ddmmyy", re.compile(r"(?<![\d:])(\d{2})(\d{2})(\d{2}|20\d\d)(?![\d:])")),          # "220227"
    ("My", re.compile(rf"(?<!\d)({_MES_TXT})[A-Z]*[./\-\s]*(\d{{4}}|\d{{2}})(?![\d:])", re.I)),
    ("my", re.compile(rf"(?<!\d)(\d{{1,2}}){_SEP}(20\d\d)(?![\d:])")),                    # "02 2029"
    ("my2", re.compile(rf"(?<!\d)(\d{{1,2}}){_SEP}(\d{{2}})(?![\d:])")),                  # "05/27": dudoso
]


def fecha_desde_texto(texto: str | None) -> tuple[str, bool] | None:
    """Interpreta la fecha transcrita con la convención chilena (día/mes/año), sin IA.

    Devuelve (AAAA-MM-DD, solo_mes_anio) o None si no se reconoce una fecha válida.
    """
    r = _interpretar_texto(texto)
    return (r[0], r[1]) if r else None


def _interpretar_texto(texto: str | None) -> tuple[str, bool, str] | None:
    """Como fecha_desde_texto, pero indica además qué formato se reconoció."""
    if not texto:
        return None
    for tipo, patron in _PATRONES_TEXTO:
        for m in patron.finditer(texto):
            g = m.groups()
            try:
                if tipo == "ymd":
                    a, mes, d = int(g[0]), int(g[1]), int(g[2])
                elif tipo in ("dmy", "ddmm_y", "ddmmyy"):
                    d, mes, a = int(g[0]), int(g[1]), int(g[2])
                elif tipo == "dMy":
                    d, mes, a = int(g[0]), _MESES[g[1].upper()[:3]], int(g[2])
                elif tipo == "My":
                    d, mes, a = 1, _MESES[g[0].upper()[:3]], int(g[1])
                else:  # my, my2
                    d, mes, a = 1, int(g[0]), int(g[1])
                a = a + 2000 if a < 100 else a
                f = _date(a, mes, d)
            except (ValueError, KeyError):
                continue
            if 2000 <= f.year <= 2100:
                return f.isoformat(), tipo in ("My", "my", "my2"), tipo
    return None


def _normalizar(datos: dict) -> dict:
    """Valida la respuesta de la IA: fechas reales, sin día inventado, y señales para revisar."""
    venc_original = datos.get("fecha_vencimiento")
    venc = _fecha_valida(venc_original)
    elab = _fecha_valida(datos.get("fecha_elaboracion"))
    solo_mes = bool(datos.get("solo_mes_anio")) and bool(venc)
    confianza = datos.get("confianza") if datos.get("confianza") in ("alta", "media", "baja") else "baja"
    if venc_original and not venc:
        confianza = "baja"
    discrepancia = None
    if VALIDAR_TEXTO:
        # La IA transcribe bien más seguido de lo que interpreta bien (ej. "VENC:11/07/30" leído como 7 de nov.).
        # Se interpreta el texto con reglas fijas; si no cuadra con la fecha de la IA, manda el texto y se alerta.
        desde_texto = _interpretar_texto(datos.get("texto_fecha"))
        if desde_texto:
            f_txt, solo_mes_txt, tipo_txt = desde_texto
            if solo_mes_txt:
                solo_mes = True
            if tipo_txt == "my2" and confianza == "alta":
                # "05 27" puede ser mes/año... o un "18 05 27" al que la IA se le comió el día. Siempre se revisa.
                confianza = "media"
            mismo = venc and (venc[:7] == f_txt[:7] if solo_mes else venc == f_txt)
            if not mismo:
                discrepancia = {"fecha_ia": venc, "fecha_texto": f_txt}
                # Si la IA solo invirtió día y mes en una etiqueta chilena, el texto manda sin dudas
                # (en etiquetas en inglés la duda es real y la marca _es_ambigua).
                solo_invertida = bool(venc) and venc[:4] == f_txt[:4] and venc[5:7] == f_txt[8:10] \
                    and venc[8:10] == f_txt[5:7] \
                    and not _es_ambigua(datos.get("texto_fecha"), datos.get("texto_leido"))
                venc = f_txt
                if confianza == "alta" and not solo_invertida:
                    confianza = "media"
    if solo_mes and venc:   # "MAY 2027": el producto es apto hasta fin de mes; no se inventa el día
        venc = _ultimo_dia(venc)
    out = {"ok": True, "fecha_vencimiento": venc, "solo_mes_anio": solo_mes, "fecha_elaboracion": elab,
           "fecha_ambigua": _es_ambigua(datos.get("texto_fecha"), datos.get("texto_leido")),
           "elaboracion_posterior": bool(venc and elab and elab > venc),
           "texto_fecha": datos.get("texto_fecha"), "texto_leido": datos.get("texto_leido") or "",
           "producto_visible": datos.get("producto_visible"), "confianza": confianza}
    if discrepancia:
        out["discrepancia_texto"] = discrepancia
    if not venc:
        out["aviso"] = ("No se encontró una fecha de vencimiento legible en la foto "
                        "(ojo: 'elaborado' o 'envasado' no cuentan). Escríbela a mano.")
    return out


def leer_etiqueta(imagen: bytes, media_type: str = "image/jpeg", hoy: _date | None = None) -> dict:
    """Foto de la fecha -> fecha de vencimiento propuesta. Siempre requiere confirmación humana.

    Si la IA falla, NUNCA devuelve una fecha inventada: responde ok=false con un mensaje claro.
    """
    if ESCENARIO["clave"]:   # panel de pruebas: respuesta simulada, no se lee la foto
        esc = ESCENARIO["datos"]
        if esc.get("error"):
            return {"ok": False, "fecha_vencimiento": None, "modo": "simulada", "requiere_confirmacion": True,
                    "error": "SIMULACIÓN: la IA no respondió. Escribe la fecha a mano o vuelve a intentar."}
        datos = _normalizar(_resolver_fechas(esc["respuesta"], hoy or _date.today()))
        return {**datos, "modo": "simulada", "requiere_confirmacion": True,
                "aviso_simulacion": f"SIMULACIÓN: «{esc['titulo']}». La foto no se leyó."}
    # La clave incluye proveedor, modelo y prompt: si cambian, la misma foto se vuelve a leer
    prompt = prompt_etiqueta()
    clave = hashlib.sha256(imagen + f"|{PROVIDER}|{MODEL}|{RESOLUCION}|{RESPUESTA_JSON}|{VALIDAR_TEXTO}|{prompt}"
                           .encode()).hexdigest()
    if clave in _CACHE:
        return {**_CACHE[clave], "desde_cache": True}
    try:
        datos = _normalizar(_llamar_con_reintentos(prompt, imagen, media_type))
        while len(_CACHE) >= MAX_CACHE:   # memoria acotada: se olvida la foto más antigua
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[clave] = datos
    except Exception as e:
        if str(e) == "mock":   # modo desarrollo sin clave: ejemplo fijo, marcado como tal
            datos = {**_normalizar({"fecha_vencimiento": "2026-12-12", "texto_fecha": "VENC 12/12/26",
                                    "texto_leido": "VENC 12/12/26 L2411", "confianza": "media"}),
                     "modo": "ejemplo", "aviso": "MODO EJEMPLO: no se leyó la foto, estos datos son de muestra."}
        else:
            datos = {"ok": False, "error": _mensaje_error(e), "fecha_vencimiento": None,
                     "modo": f"respaldo ({e.__class__.__name__})"}
    datos["requiere_confirmacion"] = True
    return datos


def leer_codigo(imagen: bytes, media_type: str = "image/jpeg") -> str | None:
    """Respaldo cuando el lector local no decodifica las barras: la IA lee los dígitos impresos.

    Solo se acepta si el dígito verificador cuadra, así un dígito mal leído no pasa.
    """
    from .catalogo import ean_valido
    clave = hashlib.sha256(imagen + f"|{PROVIDER}|{MODEL}|{PROMPT_CODIGO}".encode()).hexdigest()
    if clave in _CACHE:
        return _CACHE[clave]
    try:
        codigo = re.sub(r"\D", "", str(_llamar_con_reintentos(PROMPT_CODIGO, imagen, media_type).get("codigo") or ""))
    except Exception:
        return None
    codigo = codigo if ean_valido(codigo) else None
    while len(_CACHE) >= MAX_CACHE:   # memoria acotada: se olvida la foto más antigua
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[clave] = codigo
    return codigo


def redactar_mensajes(lote: dict, accion: dict, precio_normal: int | None, local: dict | None = None,
                      precio_oferta: int | None = None) -> dict:
    """Textos listos para usar al aprobar una acción. La persona los envía o imprime; AlTiro no envía nada solo.

    descuento / pack: cartel + WhatsApp a suscritos con el precio aprobado.
    aviso: WhatsApp a suscritos (con el precio si hoy hay un descuento aprobado para ese lote, `precio_oferta`).
    """
    local = local or {}
    datos = {"producto": accion.get("producto_oferta") or lote["nombre"], "precio_normal": precio_normal,
             "precio_oferta": accion.get("precio_sugerido") or precio_oferta, "tipo_accion": accion["tipo"],
             "detalle": accion["detalle"], "vence": lote["fecha_vencimiento"],
             "local": local.get("nombre") or ""}
    out = _plantilla(datos)
    # Datos sueltos para que la pantalla arme el cartel imprimible sin interpretar el texto
    out["datos"] = {k: datos[k] for k in ("producto", "precio_normal", "precio_oferta", "tipo_accion", "vence",
                                          "local")}
    if datos["precio_normal"] and datos["precio_oferta"]:
        out["datos"]["descuento"] = round(1 - datos["precio_oferta"] / datos["precio_normal"], 3)
    return out


def _fmt(n) -> str:
    return f"${n:,.0f}".replace(",", ".")


_NOMBRES_MES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
          "noviembre", "diciembre"]


def _fecha_larga(iso: str) -> str:
    try:
        f = _date.fromisoformat(iso)
    except (TypeError, ValueError):
        return str(iso or "")
    return f"{f.day} de {_NOMBRES_MES[f.month - 1]}"


def _plantilla(d: dict) -> dict:
    p, tipo = d["precio_oferta"], d["tipo_accion"]
    donde = f"en {d['local']}" if d.get("local") else "en el almacén"
    baja = "Responde BAJA para no recibir más avisos."
    if tipo == "aviso":
        if p and d.get("precio_normal"):
            texto = (f"¡Hola! Hoy {donde}: {d['producto']} a {_fmt(p)} (antes {_fmt(d['precio_normal'])}), "
                     f"hasta agotar stock 🛒 {baja}")
        else:
            texto = (f"¡Hola! Hoy {donde} tenemos {d['producto']} para consumir pronto "
                     f"(vence el {_fecha_larga(d['vence'])}). {baja}")
        return {"whatsapp": texto}
    return {
        "whatsapp": f"¡Hola! Hoy {donde}: {d['producto']} a {_fmt(p)} (antes {_fmt(d['precio_normal'])}), "
                    f"hasta agotar stock 🛒 {baja}",
        "cartel": f"{d['producto']}\nAntes {_fmt(d['precio_normal'])} · HOY {_fmt(p)}\nIdeal para consumir pronto",
        "nombre_pack": "Pack del día" if d["tipo_accion"] == "pack" else None,
    }
