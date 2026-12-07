"""
API de AlTiro.  Correr en un local:  python iniciar.py   (desde backend/; ver README, sección Seguridad)
Para programar: uvicorn app.main:app --reload  ·  tablero en http://localhost:8000/
"""
from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

try:
    from dotenv import load_dotenv; load_dotenv()
except ImportError:
    pass

import hashlib
import os
from contextlib import asynccontextmanager

from typing import Annotated, Literal

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi import Path as RutaParam
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints

from . import (barras, catalogo, decisiones, inventario, lecturas, llm, local, pruebas,  # noqa: E402
               recetas, resultados, riesgo, seguridad, ventas)

# Textos con largo máximo: nadie puede guardar megas en un campo (llenaría el disco y la memoria)
Texto = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Id = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
Fecha = Annotated[str, StringConstraints(strip_whitespace=True, max_length=10)]
Unidades = Annotated[int, Field(ge=0, le=100_000)]
Segundos = Annotated[float, Field(allow_inf_nan=False)]
# "app" o una sesión de /revision (revision-AAAAMMDDhhmmss)
Origen = Annotated[str, StringConstraints(pattern=r"^(app|revision(-[0-9A-Za-z]{1,30})?)$")]

@asynccontextmanager
async def _al_iniciar(_app):
    # Instalación nueva en modo demo: se carga el catálogo de ejemplo (26 productos reales fotografiados por el
    # equipo), para que las fotos de productos chilenos encuentren su producto. En un local real no se toca.
    if pruebas.ACTIVO and not catalogo.ARCHIVO_IMPORTADO.exists():
        pruebas.reiniciar(["catalogo_ejemplo"])
    # y un historial de ejemplo, para que «Resultados» muestre cómo se ve con datos (sintético y marcado como tal)
    if pruebas.ACTIVO and not inventario.ARCHIVO_CIERRES.exists():
        pruebas.reiniciar(["historial_ejemplo"])
    yield


# La documentación interactiva (/docs) solo en modo demo: en un local no hace falta mostrar la API
app = FastAPI(title="AlTiro · copiloto anti-merma", version="0.3.0", lifespan=_al_iniciar,
              docs_url="/docs" if pruebas.ACTIVO else None, redoc_url=None,
              openapi_url="/openapi.json" if pruebas.ACTIVO else None)
app.add_middleware(seguridad.Barrera)   # host, mismo origen, límites, clave, tamaño y cabeceras (ver seguridad.py)


@app.exception_handler(RequestValidationError)
async def _datos_invalidos(_req: Request, e: RequestValidationError):
    campos = sorted({str(err["loc"][-1]) for err in e.errors() if err.get("loc")})
    return JSONResponse({"detail": "Datos inválidos" + (f" en: {', '.join(campos)}." if campos else ".")}, 422)


@app.exception_handler(Exception)
async def _error_inesperado(_req: Request, e: Exception):
    # Nunca se muestran detalles internos al usuario (solo quedan en el registro del servidor)
    seguridad_log.exception("Error no controlado: %s", e)
    return JSONResponse({"detail": "Error del servidor. Intenta de nuevo."}, 500)

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
FRONT = FRONTEND / "index.html"
REVISION = FRONTEND / "revision.html"
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")   # comun.css, comun.js
MAX_FOTO_MB = float(os.getenv("MAX_FOTO_MB", "8"))
MAX_PIXELES = 50_000_000          # una foto de celular tiene ~12 millones; más que esto es sospechoso
seguridad_log = __import__("logging").getLogger("altiro")
RANGO_FECHA_PRUEBA = 3 * 366      # la fecha de prueba no puede estar a más de 3 años de hoy


def _hoy(hoy: str | None) -> date:
    """Fecha de análisis. La que manda la pantalla solo se usa en modo demo; en un local real, siempre hoy."""
    if not hoy or not pruebas.ACTIVO:
        return date.today()
    try:
        dia = date.fromisoformat(hoy)
    except ValueError:
        raise HTTPException(400, "Fecha inválida: usa el formato AAAA-MM-DD.")
    if abs((dia - date.today()).days) > RANGO_FECHA_PRUEBA:
        # Sin este tope, una fecha como 9999-12-31 haría calcular el stock día por día durante siglos
        raise HTTPException(400, "La fecha de prueba debe estar a menos de 3 años de hoy.")
    return dia


@app.get("/", include_in_schema=False)
def tablero():
    return FileResponse(FRONT)


@app.get("/entrar", include_in_schema=False)
def pagina_entrar():
    return FileResponse(FRONTEND / "entrar.html")


class Ingreso(BaseModel):
    clave: Annotated[str, StringConstraints(max_length=200)]


@app.get("/api/sesion")
def estado_sesion(request: Request):
    """Si la app pide clave y si esta sesión ya entró."""
    return {"requiere_clave": bool(seguridad.CLAVE),
            "activa": seguridad.sesion_valida(request.cookies.get(seguridad.COOKIE))}


@app.post("/api/sesion")
async def iniciar_sesion(i: Ingreso, request: Request):
    """Entrar con la clave del local (ALTIRO_CLAVE). Máximo 10 intentos por minuto y por dirección."""
    if not seguridad.CLAVE:
        return {"ok": True}
    if seguridad.demasiados_fallos():
        raise HTTPException(429, "Demasiados intentos fallidos. Espera unos minutos.")
    if not seguridad.clave_correcta(i.clave):
        import asyncio
        seguridad.anotar_fallo()
        await asyncio.sleep(1)          # frena a quien intenta adivinar
        raise HTTPException(401, "Clave incorrecta.")
    r = JSONResponse({"ok": True})
    cab = {k.lower(): v for k, v in request.headers.items()}
    r.headers["set-cookie"] = seguridad.cookie_sesion(seguridad.crear_sesion(), seguridad.es_https(request.scope, cab))
    return r


@app.delete("/api/sesion")
def cerrar_sesion(request: Request):
    r = JSONResponse({"ok": True})
    cab = {k.lower(): v for k, v in request.headers.items()}
    r.headers["set-cookie"] = seguridad.cookie_sesion("", seguridad.es_https(request.scope, cab), borrar=True)
    return r


@app.get("/api/salud", include_in_schema=False)
def salud():
    """Para el vigilante (iniciar.py o un monitor): responde si el servidor está vivo."""
    return {"ok": True}


# El análisis se recalcula solo si cambió algún archivo de datos (o el día): recargar el tablero muchas veces,
# o una avalancha de pedidos, no repite el cálculo.
_CACHE_ANALISIS: dict[tuple, dict] = {}


def _huella() -> tuple:
    rutas = [riesgo.DATA / f"{n}.csv" for n in ("productos", "ventas", "lotes", "clientes", "lotes_cargados")]
    rutas += [catalogo.ARCHIVO_IMPORTADO, inventario.ARCHIVO_CONTEOS, inventario.ARCHIVO_CIERRES, lecturas.ARCHIVO_LOTES,
              ventas.ARCHIVO]
    marcas = []
    for r in rutas:
        try:
            st = r.stat()
            marcas.append((str(r), st.st_mtime_ns, st.st_size))
        except OSError:
            marcas.append((str(r), None, None))
    return (id(riesgo.analizar), id(riesgo.cargar), tuple(marcas))


def _analizar(dia: date) -> dict:
    import copy
    clave = (dia, _huella())
    if clave not in _CACHE_ANALISIS:
        if len(_CACHE_ANALISIS) >= 8:
            _CACHE_ANALISIS.clear()
        _CACHE_ANALISIS[clave] = riesgo.analizar(dia)
    return copy.deepcopy(_CACHE_ANALISIS[clave])


@app.get("/api/riesgo")
def obtener_riesgo(hoy: str | None = None):
    """Lotes ordenados por urgencia, con explicación, acciones sugeridas y lo que ya se decidió sobre ellas."""
    dia = _hoy(hoy)
    return decisiones.anotar(_analizar(dia), dia)


class Decision(BaseModel):
    lote_id: Id
    accion_tipo: Literal["descuento", "pack", "aviso", "retirar"]
    decision: Literal["aprobada", "ajustada", "descartada"]
    precio_final: Annotated[int, Field(ge=1, le=100_000_000)] | None = None   # solo con "ajustada"
    responsable: Texto = "encargado"
    hoy: Fecha | None = None


@app.post("/api/decisiones")
def registrar_decision(d: Decision):
    """La IA sugiere, la persona decide. Si aprueba, se generan cartel y mensaje con el precio aprobado.
    Queda guardada (sobrevive a reinicios) y el tablero la muestra como decidida."""
    dia = _hoy(d.hoy)
    analisis = _analizar(dia)
    lote = next((l for l in analisis["lotes"] if l["lote_id"] == d.lote_id), None)
    if not lote:
        raise HTTPException(404, "Lote no encontrado")
    accion = next((a for a in lote["acciones"] if a["tipo"] == d.accion_tipo), None)
    if not accion:
        raise HTTPException(400, "Acción no sugerida para este lote")
    sugerido = accion.get("precio_sugerido")
    if d.decision == "ajustada":
        # La persona puede cambiar el precio, pero no bajar del piso ni dejarlo igual o más caro que el normal
        if sugerido is None or d.precio_final is None:
            raise HTTPException(400, "Solo se ajusta el precio de un descuento o pack, indicando el precio nuevo.")
        minimo, normal = accion.get("precio_minimo") or 1, accion["precio_referencia"]
        if not minimo <= d.precio_final < normal:
            raise HTTPException(400, f"El precio debe estar entre ${minimo:,} (piso) y menos de ${normal:,} "
                                     f"(precio normal).".replace(",", "."))
        accion = {**accion, "precio_sugerido": d.precio_final}
    elif d.precio_final is not None:
        raise HTTPException(400, "El precio solo se indica al ajustar (decisión «ajustada»).")

    registro = {**d.model_dump(), "hoy": dia.isoformat(), "timestamp": datetime.now().isoformat(timespec="seconds"),
                "producto": lote["nombre"], "precio_sugerido": sugerido}
    if d.decision in ("aprobada", "ajustada") and accion.get("merma_evitada"):
        # Lo que el motor estimaba al aprobar (con el precio sugerido): es estimación, se guarda como tal
        registro["estimado"] = {k: accion[k] for k in ("unidades_rescatadas", "merma_evitada", "ganancia_neta")}
    if d.decision in ("aprobada", "ajustada"):
        registro["piezas"] = _piezas(lote, accion, dia, analisis)
    return decisiones.registrar(registro)


def _idea(lote: dict, dia: date, analisis: dict | None) -> str | None:
    """Idea de receta (o antojo) para el WhatsApp: con lo que vende el local, prefiriendo lo que también hay que mover."""
    try:
        prods = riesgo.cargar()["productos"]
        catalogo = list(zip(prods["nombre"].astype(str), prods["categoria"].fillna("").astype(str)))
        mover = {l["nombre"] for l in (analisis or {}).get("lotes", [])
                 if l.get("nivel") in ("rojo", "amarillo") and l["lote_id"] != lote["lote_id"]}
        return recetas.idea(lote["nombre"], catalogo, mover, f"{lote['lote_id']}|{dia.isoformat()}",
                            lote.get("categoria") or "")
    except Exception:   # la idea es un extra: si algo falla, el mensaje sale igual, sin ella
        return None


def _piezas(lote: dict, accion: dict, dia: date, analisis: dict | None = None) -> dict | None:
    """Textos listos al aprobar: cartel y WhatsApp (descuento, pack) o WhatsApp a suscritos (aviso).
    La persona los envía o imprime: AlTiro no envía nada por su cuenta."""
    precio = riesgo.cargar()["productos"].set_index("producto_id").loc[lote["producto_id"], "precio"]
    precio = None if precio != precio else int(precio)          # NaN: producto importado sin precio
    datos_local = local.leer()
    idea = _idea(lote, dia, analisis) if accion["tipo"] in ("descuento", "pack", "aviso") else None
    if accion["tipo"] in ("descuento", "pack"):
        return llm.redactar_mensajes(lote, accion, accion.get("precio_referencia") or precio, datos_local, idea=idea)
    if accion["tipo"] == "aviso":
        # Si hoy se aprobó un descuento para este lote, el aviso lo menciona con ese precio
        oferta = None
        for x in decisiones.listar():
            if (x["lote_id"], x["accion_tipo"], x.get("hoy")) == (lote["lote_id"], "descuento", dia.isoformat()):
                oferta = (x.get("precio_final") or x.get("precio_sugerido")) if x["decision"] != "descartada" else None
        return llm.redactar_mensajes(lote, accion, precio, datos_local, precio_oferta=oferta, idea=idea)
    return None


@app.get("/api/decisiones")
def listar_decisiones():
    return decisiones.listar()


class DatosLocal(BaseModel):
    nombre: Annotated[str, StringConstraints(strip_whitespace=True, max_length=80)] = ""   # cartel y mensajes


@app.get("/api/local")
def leer_local():
    """Nombre del local: lo usan el cartel y los mensajes."""
    return local.leer()


@app.put("/api/local")
def guardar_local(d: DatosLocal):
    return local.guardar(d.model_dump())


class RecetaNueva(BaseModel):
    plato: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=60)]
    ingredientes: Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]],
                            Field(min_length=1, max_length=recetas.MAX_INGREDIENTES)]


@app.get("/api/recetas")
def listar_recetas():
    """Cuántos clásicos trae AlTiro y las recetas que agregó el local (opcional; tienen prioridad)."""
    return recetas.resumen()


@app.post("/api/recetas")
def agregar_receta(r: RecetaNueva):
    try:
        return recetas.agregar(r.plato, r.ingredientes)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/recetas/{receta_id}")
def borrar_receta(receta_id: Annotated[str, RutaParam(pattern=r"^[0-9a-f]{10}$")]):
    if not recetas.borrar(receta_id):
        raise HTTPException(404, "Esa receta ya no está.")
    return {"ok": True}


@app.get("/cartel", include_in_schema=False)
def pagina_cartel():
    """Cartel imprimible de un descuento o pack aprobado (/cartel?lote=L0037&tipo=descuento)."""
    return FileResponse(FRONTEND / "cartel.html")


@app.get("/api/uso-ia")
def uso_ia():
    """Cuántas llamadas a la IA van hoy (para vigilar la cuota gratuita)."""
    return {**llm.uso(), "panel_pruebas": pruebas.ACTIVO}


def _tipo_imagen(b: bytes) -> str | None:
    """Reconoce la imagen por su contenido (no por el nombre): JPEG, PNG, WEBP o HEIC/HEIF."""
    if b[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b[4:8] == b"ftyp" and b[8:12] in (b"heic", b"heix", b"mif1", b"msf1", b"heif"):
        return "image/heic"
    return None


async def _leer_foto(foto: UploadFile) -> tuple[bytes, str]:
    datos = await foto.read(int(MAX_FOTO_MB * 1024 * 1024) + 1)
    if not datos:
        raise HTTPException(400, "El archivo está vacío.")
    if len(datos) > MAX_FOTO_MB * 1024 * 1024:
        raise HTTPException(413, f"La foto pesa más de {MAX_FOTO_MB:g} MB. Sácala con menor resolución.")
    tipo = _tipo_imagen(datos)
    if not tipo:
        raise HTTPException(415, "El archivo no es una foto (se aceptan JPEG, PNG, WEBP o HEIC).")
    if _pixeles(datos) > MAX_PIXELES:
        # "Bomba" de imagen: pesa poco pero al abrirla ocupa gigas de memoria
        raise HTTPException(413, "La foto tiene demasiada resolución. Sácala de nuevo con la cámara normal.")
    return datos, tipo


def _pixeles(datos: bytes) -> int:
    """Ancho × alto leyendo solo el encabezado (sin descomprimir la imagen). 0 si no se puede saber."""
    try:
        from PIL import Image
        import io as _io
        with Image.open(_io.BytesIO(datos)) as im:
            return im.width * im.height
    except Image.DecompressionBombError:   # Pillow ya la reconoce como "bomba"
        return MAX_PIXELES + 1
    except Exception:
        return 0


@app.post("/api/etiqueta")
async def leer_etiqueta(foto: UploadFile = File(...), hoy: str | None = None):
    """Foto de la fecha de vencimiento -> fecha propuesta por la IA, que la persona confirma o corrige.

    - `ok: true`: trae `fecha_vencimiento`, `alertas` y `revisar`. Si `revisar` es true, `fecha_precargada`
      viene vacía a propósito: la persona escribe la fecha mirando el envase.
    - Si en la misma foto se ve un código de barras, `codigo_barras` trae el producto del catálogo.
    - `ok: false`: la lectura falló (se reintenta sola ante caídas pasajeras); `error` explica qué hacer.
      Nunca se devuelve una fecha inventada.
    - Luego: `GET /api/lecturas/{lectura_id}/evaluar?producto_id=...` y `POST /api/lecturas/{lectura_id}/confirmar`.
    - Solo acepta fotos JPEG, PNG, WEBP o HEIC de hasta 8 MB; otros archivos se rechazan sin gastar cuota.
    """
    dia = _hoy(hoy)
    datos, tipo = await _leer_foto(foto)
    # La IA puede tardar (y esperar ante el límite por minuto): se hace aparte para no congelar a los demás
    resultado = await run_in_threadpool(llm.leer_etiqueta, datos, tipo, dia)
    codigo = await run_in_threadpool(barras.identificar, datos, tipo, False) if resultado.get("ok") else None
    return lecturas.registrar(resultado, hashlib.sha256(datos).hexdigest(),
                              codigo if codigo and codigo["codigo"] else None, dia)


@app.post("/api/codigo-barras")
async def leer_codigo_barras(foto: UploadFile = File(...)):
    """Foto del código de barras -> producto del catálogo.

    Primero un lector local (gratis, sin IA). Si falla, la IA lee los dígitos y se validan con el dígito
    verificador. Si el producto no está en el catálogo, `sugerencia_externa` propone un nombre
    (Open Food Facts) para agregarlo.
    """
    datos, tipo = await _leer_foto(foto)
    return await run_in_threadpool(barras.identificar, datos, tipo)


@app.get("/api/codigo-barras/{codigo}")
async def buscar_codigo_barras(codigo: Annotated[str, RutaParam(pattern=r"^\d{8,14}$")]):
    """Código leído en vivo por la cámara del celular -> producto del catálogo (misma respuesta que con foto).
    Solo se acepta si el dígito verificador cuadra: un código mal leído no elige un producto equivocado."""
    if not catalogo.ean_valido(codigo):
        raise HTTPException(422, "El código no es válido (no cuadra su dígito verificador).")
    return await run_in_threadpool(barras.por_codigo, codigo)


@app.get("/api/productos")
def productos(q: str | None = None):
    """Catálogo del local (base + importado). `q` filtra por nombre o código de barras."""
    return catalogo.listar(q)


@app.get("/api/productos/vencimientos")
def vencimientos(hoy: str | None = None):
    """Por producto: sus lotes con stock, del que vence primero al último. `dias_restantes` y `fecha_vencimiento`
    son los del primero (negativo si ya venció)."""
    out: dict[str, dict] = {}
    for l in _analizar(_hoy(hoy))["lotes"]:
        out.setdefault(l["producto_id"], {"lotes": []})["lotes"].append(
            {k: l[k] for k in ("lote_id", "fecha_vencimiento", "dias_restantes", "vence_en", "cantidad",
                               "stock_origen", "nivel")})
    for v in out.values():
        v["lotes"].sort(key=lambda x: x["fecha_vencimiento"])
        v["dias_restantes"], v["fecha_vencimiento"] = v["lotes"][0]["dias_restantes"], v["lotes"][0]["fecha_vencimiento"]
    return out


class ProductoNuevo(BaseModel):
    nombre: Texto
    categoria: Texto | None = None
    codigo_barras: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] | None = None
    vida_util_dias: Annotated[int, Field(ge=1, le=3650)] | None = None
    precio: Annotated[float, Field(ge=0, le=100_000_000)] | None = None


@app.post("/api/productos")
def agregar_producto(p: ProductoNuevo):
    """Agrega un producto que no estaba en el catálogo (por ejemplo, al escanear un código nuevo)."""
    try:
        return catalogo.agregar(**p.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/categorias")
def categorias():
    """Categorías con su vida útil típica en días (se usa si el catálogo del local no la trae)."""
    return catalogo.VIDA_UTIL_CATEGORIA


@app.post("/api/catalogo/importar")
async def importar_catalogo(archivo: UploadFile = File(...), confirmar: bool = False):
    """Importa la lista de productos del local desde Excel (.xlsx/.xls/.ods) o CSV.

    Reconoce las columnas por su nombre (producto/descripción, código/EAN, precio, costo, categoría/familia,
    vida útil). Solo el nombre es obligatorio. Sin `confirmar=true` devuelve una vista previa.
    """
    contenido = await archivo.read(catalogo.MAX_ARCHIVO + 1)
    if len(contenido) > catalogo.MAX_ARCHIVO:
        raise HTTPException(413, f"El archivo pesa más de {catalogo.MAX_ARCHIVO // 1024 // 1024} MB.")
    try:
        return await run_in_threadpool(catalogo.importar, contenido, (archivo.filename or "")[:200], confirmar)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "No se pudo leer el archivo. Usa Excel (.xlsx/.xls/.ods) o CSV.")


@app.post("/api/ventas/importar")
async def importar_ventas(archivo: UploadFile = File(...), confirmar: bool = False, hoy: str | None = None):
    """Importa las ventas del local desde la planilla que exporta la caja (Excel o CSV).

    Reconoce las columnas fecha, producto (nombre o código de barras) y cantidad. Sirve con una fila por boleta o por
    día: se suman por producto y día. Sin `confirmar=true` devuelve una vista previa.
    """
    dia = _hoy(hoy)
    contenido = await archivo.read(catalogo.MAX_ARCHIVO + 1)
    if len(contenido) > catalogo.MAX_ARCHIVO:
        raise HTTPException(413, f"El archivo pesa más de {catalogo.MAX_ARCHIVO // 1024 // 1024} MB.")
    try:
        return await run_in_threadpool(ventas.importar, contenido, (archivo.filename or "")[:200], dia, confirmar)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "No se pudo leer el archivo. Usa Excel (.xlsx/.xls/.ods) o CSV.")


class VentaManual(BaseModel):
    producto_id: Id
    unidades: Annotated[float, Field(ge=0, le=100_000, allow_inf_nan=False)]
    fecha: Fecha | None = None      # vacía = el día de hoy
    hoy: Fecha | None = None


@app.post("/api/ventas")
def anotar_venta(v: VentaManual):
    """Venta anotada a mano ("hoy vendí 12"), para quien no tiene caja con exportación."""
    dia = _hoy(v.hoy)
    try:
        fecha = date.fromisoformat(v.fecha) if v.fecha else dia
        return ventas.registrar(v.producto_id, v.unidades, fecha, dia)
    except ValueError as e:
        raise HTTPException(400, str(e) if isinstance(e, ventas.ErrorVentas) else "Fecha inválida.")


class VentaCaja(BaseModel):
    producto_id: Id
    unidades: Annotated[float, Field(gt=0, le=ventas.MAX_UNIDADES_VENTA, allow_inf_nan=False)] = 1
    hoy: Fecha | None = None


class DeshacerVenta(BaseModel):
    producto_id: Id
    registrado: Annotated[str, StringConstraints(max_length=40)]
    hoy: Fecha | None = None


def _stock_producto(producto_id: str, dia: date) -> dict:
    """Lo que queda del producto según AlTiro, sumando sus lotes con stock (los vencidos aparte)."""
    lotes = [l for l in _analizar(dia)["lotes"] if l["producto_id"] == producto_id]
    vigentes = [l for l in lotes if l["dias_restantes"] >= 0]
    return {"stock": sum(l["cantidad"] for l in vigentes), "lotes": len(vigentes),
            "vencidas": sum(l["cantidad"] for l in lotes if l["dias_restantes"] < 0)}


@app.post("/api/ventas/caja")
def vender(v: VentaCaja):
    """Venta en el momento (manual o con código de barras): se suma a lo vendido hoy y baja el stock al tiro."""
    dia = _hoy(v.hoy)
    try:
        fila = ventas.vender(v.producto_id, v.unidades, dia)
    except ventas.ErrorVentas as e:
        raise HTTPException(400, str(e))
    return {**fila, "nombre": catalogo.obtener(v.producto_id)["nombre"], **_stock_producto(v.producto_id, dia)}


@app.post("/api/ventas/caja/deshacer")
def deshacer_venta(d: DeshacerVenta):
    """Borra una venta en caja de hoy (por ejemplo, un código escaneado dos veces)."""
    dia = _hoy(d.hoy)
    if not ventas.deshacer(d.producto_id, d.registrado, dia):
        raise HTTPException(404, "Esa venta ya no está (o no es de hoy).")
    return {"ok": True, **_stock_producto(d.producto_id, dia)}


@app.get("/api/ventas/hoy")
def ventas_de_hoy(hoy: str | None = None):
    """Ventas en caja de hoy, la más reciente primero, con el nombre del producto."""
    dia = _hoy(hoy)
    nombres = {p["producto_id"]: p["nombre"] for p in catalogo.listar()}
    return [{**r, "nombre": nombres.get(r["producto_id"], r["producto_id"])} for r in ventas.de_hoy(dia)]


@app.get("/api/ventas/resumen")
def resumen_ventas(hoy: str | None = None):
    """Qué ventas reales tiene cargadas el local (días, productos, período)."""
    return ventas.resumen(_hoy(hoy))


@app.get("/api/lecturas/{lectura_id}/evaluar")
def evaluar_lectura(lectura_id: str, producto_id: str | None = None, hoy: str | None = None):
    """Recalcula alertas y fecha precargada según el producto elegido (su vida útil real)."""
    try:
        return lecturas.evaluar_pendiente(lectura_id, producto_id, _hoy(hoy))
    except lecturas.ErrorConfirmacion as e:
        raise HTTPException(400, str(e))


class LoteManual(BaseModel):
    producto_id: Id
    fecha: Fecha
    cantidad: Unidades
    segundos_carga: Segundos | None = None   # desde que se empezó a cargar el lote hasta crearlo (lo mide la pantalla)
    hoy: Fecha | None = None


@app.post("/api/lotes")
def crear_lote_manual(l: LoteManual):
    """Carga manual de un lote (respaldo si la IA no pudo leer la foto)."""
    try:
        fecha = date.fromisoformat(l.fecha).isoformat()
        lote_id = lecturas._crear_lote(catalogo.obtener(l.producto_id), l.cantidad, fecha, _hoy(l.hoy))
    except ValueError as e:
        raise HTTPException(400, str(e) if isinstance(e, lecturas.ErrorConfirmacion) else "Fecha inválida.")
    resultados.registrar_carga(lote_id, l.segundos_carga, "manual", _hoy(l.hoy))
    return {"lote_id": lote_id}


class Conteo(BaseModel):
    cantidad: Unidades
    responsable: Texto = "encargado"
    hoy: Fecha | None = None


@app.post("/api/lotes/{lote_id}/conteo")
def contar_lote(lote_id: str, c: Conteo):
    """"Quedan X": la persona cuenta el lote y ese número reemplaza al stock estimado. 0 cierra el lote (agotado)."""
    try:
        return inventario.registrar_conteo(lote_id, c.cantidad, _hoy(c.hoy), c.responsable)
    except inventario.ErrorInventario as e:
        raise HTTPException(400, str(e))


class Cierre(BaseModel):
    motivo: Literal["agotado", "retirado"]
    botadas: Unidades = 0          # solo si se retiró: unidades a la basura (la merma real)
    donadas: Unidades = 0          # solo si se retiró: unidades donadas
    responsable: Texto = "encargado"
    hoy: Fecha | None = None


@app.post("/api/lotes/{lote_id}/cierre")
def cerrar_lote(lote_id: str, c: Cierre):
    """Cierra un lote: se agotó, o se retiró vencido registrando cuántas unidades se botaron o donaron."""
    try:
        return inventario.registrar_cierre(lote_id, c.motivo, c.botadas, c.donadas, _hoy(c.hoy), c.responsable)
    except inventario.ErrorInventario as e:
        raise HTTPException(400, str(e))


class Confirmacion(BaseModel):
    producto_id: Id | None = None    # producto del catálogo identificado por la persona
    producto_origen: Literal["codigo", "lista", "nuevo"] | None = None
    fecha: Fecha | None = None       # fecha confirmada AAAA-MM-DD; vacía = sin fecha visible
    fecha_mostrada: Fecha | None = None  # lo que la pantalla precargó (para medir si se revisó)
    trampa: bool = False             # solo en /revision: fecha alterada a propósito para medir atención
    origen: Origen = "app"
    archivo: Texto | None = None
    crear_lote: bool = False
    cantidad: Unidades | None = None
    segundos_carga: Segundos | None = None
    responsable: Texto = "encargado"
    hoy: Fecha | None = None


@app.post("/api/lecturas/{lectura_id}/confirmar")
def confirmar_lectura(lectura_id: str, c: Confirmacion):
    """Guarda lo que leyó la IA y lo que confirmó la persona, por separado. Opcionalmente crea el lote."""
    try:
        r = lecturas.confirmar(lectura_id, c.model_dump(), _hoy(c.hoy))
    except lecturas.ErrorConfirmacion as e:
        raise HTTPException(400, str(e))
    if r.get("lote_id"):
        resultados.registrar_carga(r["lote_id"], c.segundos_carga, "foto", _hoy(c.hoy))
    return r


@app.get("/api/resultados")
def obtener_resultados(hoy: str | None = None, dias: int = 28):
    """Lo que pasó de verdad en los últimos `dias`: merma real registrada (botado y donado, a costo), acciones
    aprobadas con lo que se estimaba evitar, tiempo de carga de lotes, serie por día y por categoría."""
    dia = _hoy(hoy)
    return resultados.calcular(dia, dias, _analizar(dia))


@app.get("/api/lecturas")
def listar_lecturas(origen: str | None = None):
    return lecturas.listar(origen)


@app.get("/api/lecturas.csv", response_class=PlainTextResponse)
def lecturas_csv(origen: str | None = None):
    """Planilla (separada por ;) para abrir en Excel."""
    return PlainTextResponse("﻿" + lecturas.csv_lecturas(origen), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": "attachment; filename=lecturas.csv"})


@app.get("/api/metricas-lectura")
def metricas_lectura(origen: str | None = None):
    """Precisión real de la IA según las confirmaciones: total, por confianza, errores sin alerta y trampas."""
    return lecturas.metricas(origen)


@app.get("/revision", include_in_schema=False)
def revision():
    return FileResponse(REVISION)


# ---------------------------------------------------------------- panel de pruebas (MODO_PRUEBAS=0 lo apaga)

def _exigir_pruebas():
    if not pruebas.ACTIVO:
        raise HTTPException(404, "Modo demo desactivado.")


@app.get("/demo", include_in_schema=False)
@app.get("/pruebas", include_in_schema=False)
def pagina_pruebas():
    _exigir_pruebas()
    return FileResponse(FRONTEND / "pruebas.html")


@app.get("/api/pruebas/estado")
def estado_pruebas():
    """Qué hay cargado y en qué modo está la IA."""
    _exigir_pruebas()
    return pruebas.estado()


class ModoIA(BaseModel):
    modo: Literal["real", "simulada"]
    escenario: Id | None = None    # clave de pruebas.ESCENARIOS


@app.post("/api/pruebas/ia")
def modo_ia(m: ModoIA):
    """IA real (gasta cuota) o simulada con un escenario fijo (gratis, no lee la foto)."""
    _exigir_pruebas()
    try:
        pruebas.usar_ia(m.modo, m.escenario)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return pruebas.estado()


class Reinicio(BaseModel):
    que: Annotated[list[Literal["lotes", "lecturas", "decisiones", "inventario", "local", "cache", "catalogo",
                                "catalogo_ejemplo", "ventas", "historial_ejemplo", "sin_historial", "demo"]],
                    Field(max_length=10)]


@app.post("/api/pruebas/reiniciar")
def reiniciar_pruebas(r: Reinicio):
    """Borra datos de prueba. Los datos base de la demo no se tocan."""
    _exigir_pruebas()
    return {"borrado": pruebas.reiniciar(r.que), "estado": pruebas.estado()}


@app.get("/api/pruebas/codigo-ejemplo.png", include_in_schema=False)
def codigo_ejemplo(codigo: str = "0041789002977"):
    """Imagen de un código de barras (por defecto, la sopa Maruchan del catálogo de ejemplo) para probar el lector."""
    _exigir_pruebas()
    try:
        return Response(pruebas.imagen_codigo(codigo), media_type="image/png")
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/pruebas/catalogo-ejemplo.xlsx", include_in_schema=False)
def descargar_catalogo_ejemplo():
    _exigir_pruebas()
    return FileResponse(pruebas.CATALOGO_EJEMPLO, filename="catalogo_almacen_ejemplo.xlsx")


@app.get("/api/pruebas/ventas-ejemplo.csv", include_in_schema=False)
def descargar_ventas_ejemplo():
    """Planilla de la caja de ejemplo, con sus fechas corridas al día real (termina ayer, igual que la demo)."""
    import re
    from datetime import datetime
    _exigir_pruebas()
    corre = riesgo.desfase_demo()

    def mover(m: re.Match) -> str:
        return (datetime.strptime(m.group(0), "%d-%m-%Y") + corre).strftime("%d-%m-%Y")

    texto = re.sub(r"\b\d{2}-\d{2}-\d{4}\b", mover, pruebas.VENTAS_EJEMPLO.read_text(encoding="utf-8"))
    return Response(texto.encode("utf-8"), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="ventas_caja_ejemplo.csv"'})
