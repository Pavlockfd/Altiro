"""
Capa de IA generativa y de visión de AlTiro.

Proveedores (variable de entorno LLM_PROVIDER):
  - "mock"      (por defecto) respuestas de plantilla, sin red. Sirve para desarrollar y como respaldo en la demo.
  - "anthropic" API de Anthropic (ANTHROPIC_API_KEY, LLM_MODEL).
  - "bedrock"   Amazon Bedrock vía boto3 Converse (credenciales AWS, AWS_REGION, LLM_MODEL = model id de Bedrock).
  - "gemini"    Google AI Studio, plan gratuito (GEMINI_API_KEY, LLM_MODEL = id de un modelo Flash visto en AI Studio).
  - "groq"      GroqCloud, plan gratuito sin tarjeta (GROQ_API_KEY, LLM_MODEL por defecto qwen/qwen3.6-27b, con visión).

Regla de diseño: la IA REDACTA y LEE; los precios los calcula el motor (riesgo.py) y los aprueba una persona.
La IA nunca inventa un precio: solo puede usar el que recibe.
"""
from __future__ import annotations

import base64
import json
import os
import re

PROVIDER = os.getenv("LLM_PROVIDER", "mock").lower()   # el equipo usa "gemini" (Flash-Lite)
MODEL = os.getenv("LLM_MODEL", "")
# Cuidar la cuota gratuita: por defecto la IA solo se usa para LEER FOTOS; los mensajes salen de plantilla.
REDACCION_CON_IA = os.getenv("LLM_REDACCION", "plantilla") == "ia"
# Tope diario propio, por debajo de la cuota del proveedor (Flash-Lite gratis: ~500/día por proyecto)
MAX_DIARIO = int(os.getenv("LLM_MAX_DIARIO", "400"))

import calendar
import hashlib
import time
from datetime import date as _date
_CACHE: dict[str, dict] = {}          # misma foto => misma respuesta, sin gastar cuota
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

PROMPT_CODIGO = """En la foto hay un código de barras de un producto. Lee los dígitos impresos bajo las barras.
Responde únicamente con JSON: {"codigo": "solo dígitos"|null}. Si no se leen todos con claridad, null."""

PROMPT_MENSAJES = """Eres el redactor de un minimarket de barrio en Chile. Tono cercano y honesto, sin exagerar.
Con estos datos ya aprobados por el encargado, escribe:
1) "whatsapp": mensaje para clientes que ACEPTARON recibir avisos. Máximo 300 caracteres, 1 emoji como máximo.
   Debe decir el precio exacto, que es por tiempo limitado/hasta agotar stock y terminar con
   "Responde BAJA para no recibir más avisos."
2) "cartel": texto para cartel impreso en góndola. Máximo 3 líneas cortas. Incluye precio antes y ahora.
3) "nombre_pack": solo si la acción es un pack, un nombre atractivo de máximo 4 palabras; si no, null.

Reglas estrictas: usa EXACTAMENTE los precios entregados, no inventes otros ni descuentos adicionales.
No digas que el producto está "por vencer" de forma alarmista; puedes decir "consumo preferente pronto" o
"ideal para hoy". Responde solo con JSON: {"whatsapp": str, "cartel": str, "nombre_pack": str|null}

Datos:
"""

# ---------------------------------------------------------------- llamada al modelo


def _llamar(prompt: str, imagen: bytes | None = None, media_type: str = "image/jpeg") -> str:
    if PROVIDER != "mock":
        _gastar_cuota()
    if PROVIDER == "anthropic":
        import anthropic
        cliente = anthropic.Anthropic()
        contenido: list[dict] = []
        if imagen:
            contenido.append({"type": "image", "source": {
                "type": "base64", "media_type": media_type,
                "data": base64.b64encode(imagen).decode()}})
        contenido.append({"type": "text", "text": prompt})
        r = cliente.messages.create(model=MODEL or "claude-sonnet-5-5", max_tokens=1024,
                                    messages=[{"role": "user", "content": contenido}])
        return r.content[0].text

    if PROVIDER == "bedrock":
        import boto3
        brt = boto3.client("bedrock-runtime", region_name=os.getenv("AWS_REGION", "us-east-1"))
        contenido = []
        if imagen:
            contenido.append({"image": {"format": media_type.split("/")[-1].replace("jpg", "jpeg"),
                                        "source": {"bytes": imagen}}})
        contenido.append({"text": prompt})
        r = brt.converse(modelId=MODEL, messages=[{"role": "user", "content": contenido}],
                         inferenceConfig={"maxTokens": 1024, "temperature": 0.3})
        return r["output"]["message"]["content"][0]["text"]

    if PROVIDER == "gemini":
        from google import genai
        from google.genai import types
        cliente = genai.Client(api_key=os.environ["GEMINI_API_KEY"])
        partes = ([types.Part.from_bytes(data=imagen, mime_type=media_type)] if imagen else []) + [prompt]
        return cliente.models.generate_content(model=MODEL or "gemini-3.5-flash-lite", contents=partes).text

    if PROVIDER == "groq":   # API compatible con OpenAI
        import httpx
        contenido: list[dict] = [{"type": "text", "text": prompt}]
        if imagen:
            contenido.append({"type": "image_url", "image_url": {
                "url": f"data:{media_type};base64,{base64.b64encode(imagen).decode()}"}})
        r = httpx.post("https://api.groq.com/openai/v1/chat/completions", timeout=60,
                       headers={"Authorization": f"Bearer {os.environ['GROQ_API_KEY']}"},
                       json={"model": MODEL or "qwen/qwen3.6-27b", "temperature": 0.3,
                             "messages": [{"role": "user", "content": contenido}]})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    raise RuntimeError("mock")


def _json(texto: str) -> dict:
    m = re.search(r"\{.*\}", texto, re.S)
    return json.loads(m.group(0) if m else texto)


# ---------------------------------------------------------------- funciones públicas


ESPERAS_REINTENTO = (1.0, 3.0)   # segundos entre intentos ante fallas pasajeras (2 reintentos)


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
    if codigo == 429:
        return "El servicio de lectura está saturado o sin cuota por ahora. Espera un minuto o ingresa la fecha a mano."
    if codigo in (400, 401, 403, 404):
        return "El servicio de lectura no está bien configurado (clave o modelo). Ingresa la fecha a mano y avisa al equipo."
    if isinstance(e, json.JSONDecodeError):
        return "La IA respondió algo que no se pudo interpretar. Intenta con otra foto o ingresa la fecha a mano."
    return "El servicio de lectura no respondió. Intenta de nuevo en unos segundos o ingresa la fecha a mano."


def _llamar_con_reintentos(prompt: str, imagen: bytes | None, media_type: str) -> dict:
    for i in range(len(ESPERAS_REINTENTO) + 1):
        try:
            return _json(_llamar(prompt, imagen, media_type))
        except Exception as e:
            if i == len(ESPERAS_REINTENTO) or not _es_pasajero(e):
                raise
            time.sleep(ESPERAS_REINTENTO[i])
    raise AssertionError("inalcanzable")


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


def _normalizar(datos: dict) -> dict:
    """Valida la respuesta de la IA: fechas reales, sin día inventado, y señales para revisar."""
    venc_original = datos.get("fecha_vencimiento")
    venc = _fecha_valida(venc_original)
    elab = _fecha_valida(datos.get("fecha_elaboracion"))
    solo_mes = bool(datos.get("solo_mes_anio")) and bool(venc)
    if solo_mes:            # "MAY 2027": el producto es apto hasta fin de mes; no se inventa el día
        venc = _ultimo_dia(venc)
    confianza = datos.get("confianza") if datos.get("confianza") in ("alta", "media", "baja") else "baja"
    if venc_original and not venc:
        confianza = "baja"
    out = {"ok": True, "fecha_vencimiento": venc, "solo_mes_anio": solo_mes, "fecha_elaboracion": elab,
           "fecha_ambigua": _es_ambigua(datos.get("texto_fecha"), datos.get("texto_leido")),
           "elaboracion_posterior": bool(venc and elab and elab > venc),
           "texto_fecha": datos.get("texto_fecha"), "texto_leido": datos.get("texto_leido") or "",
           "producto_visible": datos.get("producto_visible"), "confianza": confianza}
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
    clave = hashlib.sha256(imagen + f"|{PROVIDER}|{MODEL}|{PROMPT_ETIQUETA}".encode()).hexdigest()
    if clave in _CACHE:
        return {**_CACHE[clave], "desde_cache": True}
    try:
        datos = _normalizar(_llamar_con_reintentos(PROMPT_ETIQUETA, imagen, media_type))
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
    _CACHE[clave] = codigo
    return codigo


def redactar_mensajes(lote: dict, accion: dict, precio_normal: int) -> dict:
    datos = {"producto": lote["nombre"], "precio_normal": precio_normal,
             "precio_oferta": accion.get("precio_sugerido"), "tipo_accion": accion["tipo"],
             "detalle": accion["detalle"], "vence": lote["fecha_vencimiento"]}
    try:
        if not REDACCION_CON_IA:
            raise RuntimeError("mock")
        out = _json(_llamar(PROMPT_MENSAJES + json.dumps(datos, ensure_ascii=False)))
    except Exception as e:
        out = _plantilla(datos)
        out["modo"] = "plantilla" if str(e) == "mock" else f"respaldo ({e.__class__.__name__})"
    return _verificar_precios(out, datos)


def _fmt(n) -> str:
    return f"${n:,.0f}".replace(",", ".")


def _plantilla(d: dict) -> dict:
    p = d["precio_oferta"]
    return {
        "whatsapp": f"¡Hola! Hoy en el minimarket: {d['producto']} a {_fmt(p)} (antes {_fmt(d['precio_normal'])}), "
                    f"hasta agotar stock 🛒 Responde BAJA para no recibir más avisos.",
        "cartel": f"{d['producto']}\nAntes {_fmt(d['precio_normal'])} · HOY {_fmt(p)}\nIdeal para consumir pronto",
        "nombre_pack": "Pack del día" if d["tipo_accion"] == "pack" else None,
    }


def _verificar_precios(out: dict, d: dict) -> dict:
    """Control: si el texto generado menciona un precio distinto a los aprobados, se descarta y se usa plantilla."""
    permitidos = {d["precio_normal"], d["precio_oferta"]}
    for campo in ("whatsapp", "cartel"):
        montos = {int(m.replace(".", "")) for m in re.findall(r"\$\s?([\d.]+)", out.get(campo) or "")}
        if montos - permitidos:
            seguro = _plantilla(d)
            out[campo] = seguro[campo]
            out.setdefault("alertas", []).append(f"{campo}: precio no aprobado detectado, se usó plantilla")
    return out
