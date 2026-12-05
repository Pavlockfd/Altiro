"""
API de AlTiro.  Correr:  uvicorn app.main:app --reload   (desde backend/)
Docs interactivas en http://localhost:8000/docs  ·  tablero en http://localhost:8000/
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

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import barras, catalogo, lecturas, llm, pruebas, riesgo  # noqa: E402

app = FastAPI(title="AlTiro · copiloto anti-merma", version="0.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
FRONT = FRONTEND / "index.html"
REVISION = FRONTEND / "revision.html"
app.mount("/static", StaticFiles(directory=FRONTEND), name="static")   # comun.css, comun.js
MAX_FOTO_MB = float(os.getenv("MAX_FOTO_MB", "8"))

# Registro de decisiones en memoria (en piloto: base de datos). Toda acción queda trazada.
DECISIONES: list[dict] = []


def _hoy(hoy: str | None) -> date:
    return date.fromisoformat(hoy) if hoy else date.today()


@app.get("/", include_in_schema=False)
def tablero():
    return FileResponse(FRONT)


@app.get("/api/riesgo")
def obtener_riesgo(hoy: str | None = None):
    """Lotes ordenados por urgencia, con explicación y acciones sugeridas."""
    return riesgo.analizar(_hoy(hoy))


class Decision(BaseModel):
    lote_id: str
    accion_tipo: str
    decision: str                  # aprobada | ajustada | descartada
    precio_final: int | None = None
    responsable: str = "encargado"
    hoy: str | None = None


@app.post("/api/decisiones")
def registrar_decision(d: Decision):
    """La IA sugiere, la persona decide. Si aprueba, se generan cartel y mensaje con el precio aprobado."""
    analisis = riesgo.analizar(_hoy(d.hoy))
    lote = next((l for l in analisis["lotes"] if l["lote_id"] == d.lote_id), None)
    if not lote:
        raise HTTPException(404, "Lote no encontrado")
    accion = next((a for a in lote["acciones"] if a["tipo"] == d.accion_tipo), None)
    if not accion:
        raise HTTPException(400, "Acción no sugerida para este lote")
    if d.precio_final is not None:
        accion = {**accion, "precio_sugerido": d.precio_final}

    registro = {**d.model_dump(), "timestamp": datetime.now().isoformat(timespec="seconds"),
                "producto": lote["nombre"]}
    if d.decision in ("aprobada", "ajustada") and accion["tipo"] in ("descuento", "pack"):
        precio_normal = int(riesgo.cargar()["productos"].set_index("producto_id")
                            .loc[lote["producto_id"], "precio"])
        registro["piezas"] = llm.redactar_mensajes(lote, accion, precio_normal)
    DECISIONES.append(registro)
    return registro


@app.get("/api/decisiones")
def listar_decisiones():
    return DECISIONES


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
    return datos, tipo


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
    datos, tipo = await _leer_foto(foto)
    resultado = llm.leer_etiqueta(datos, tipo, _hoy(hoy))
    codigo = barras.identificar(datos, tipo, usar_ia=False) if resultado.get("ok") else None
    return lecturas.registrar(resultado, hashlib.sha256(datos).hexdigest(),
                              codigo if codigo and codigo["codigo"] else None, _hoy(hoy))


@app.post("/api/codigo-barras")
async def leer_codigo_barras(foto: UploadFile = File(...)):
    """Foto del código de barras -> producto del catálogo.

    Primero un lector local (gratis, sin IA). Si falla, la IA lee los dígitos y se validan con el dígito
    verificador. Si el producto no está en el catálogo, `sugerencia_externa` propone un nombre
    (Open Food Facts) para agregarlo.
    """
    datos, tipo = await _leer_foto(foto)
    return barras.identificar(datos, tipo)


@app.get("/api/productos")
def productos(q: str | None = None):
    """Catálogo del local (base + importado). `q` filtra por nombre o código de barras."""
    return catalogo.listar(q)


class ProductoNuevo(BaseModel):
    nombre: str
    categoria: str | None = None
    codigo_barras: str | None = None
    vida_util_dias: int | None = None
    precio: float | None = None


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
    contenido = await archivo.read(20 * 1024 * 1024 + 1)
    if len(contenido) > 20 * 1024 * 1024:
        raise HTTPException(413, "El archivo pesa más de 20 MB.")
    try:
        return catalogo.importar(contenido, archivo.filename or "", confirmar)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:
        raise HTTPException(400, "No se pudo leer el archivo. Usa Excel (.xlsx/.xls/.ods) o CSV.")


@app.get("/api/lecturas/{lectura_id}/evaluar")
def evaluar_lectura(lectura_id: str, producto_id: str | None = None, hoy: str | None = None):
    """Recalcula alertas y fecha precargada según el producto elegido (su vida útil real)."""
    try:
        return lecturas.evaluar_pendiente(lectura_id, producto_id, _hoy(hoy))
    except lecturas.ErrorConfirmacion as e:
        raise HTTPException(400, str(e))


class LoteManual(BaseModel):
    producto_id: str
    fecha: str
    cantidad: int
    hoy: str | None = None


@app.post("/api/lotes")
def crear_lote_manual(l: LoteManual):
    """Carga manual de un lote (respaldo si la IA no pudo leer la foto)."""
    try:
        fecha = date.fromisoformat(l.fecha).isoformat()
        return {"lote_id": lecturas._crear_lote(catalogo.obtener(l.producto_id), l.cantidad, fecha, _hoy(l.hoy))}
    except ValueError as e:
        raise HTTPException(400, str(e) if isinstance(e, lecturas.ErrorConfirmacion) else "Fecha inválida.")


class Confirmacion(BaseModel):
    producto_id: str | None = None   # producto del catálogo identificado por la persona
    producto_origen: str | None = None  # codigo | lista | nuevo
    fecha: str | None = None         # fecha confirmada AAAA-MM-DD; vacía = sin fecha visible
    fecha_mostrada: str | None = None  # lo que la pantalla precargó (para medir si se revisó)
    trampa: bool = False             # solo en /revision: fecha alterada a propósito para medir atención
    origen: str = "app"              # app | revision
    archivo: str | None = None
    crear_lote: bool = False
    cantidad: int | None = None
    responsable: str = "encargado"
    hoy: str | None = None


@app.post("/api/lecturas/{lectura_id}/confirmar")
def confirmar_lectura(lectura_id: str, c: Confirmacion):
    """Guarda lo que leyó la IA y lo que confirmó la persona, por separado. Opcionalmente crea el lote."""
    try:
        return lecturas.confirmar(lectura_id, c.model_dump(), _hoy(c.hoy))
    except lecturas.ErrorConfirmacion as e:
        raise HTTPException(400, str(e))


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
        raise HTTPException(404, "Panel de pruebas desactivado.")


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
    modo: str                      # real | simulada
    escenario: str | None = None   # clave de pruebas.ESCENARIOS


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
    que: list[str]   # lotes | lecturas | decisiones | cache | catalogo | catalogo_ejemplo


@app.post("/api/pruebas/reiniciar")
def reiniciar_pruebas(r: Reinicio):
    """Borra datos de prueba. Los datos base de la demo no se tocan."""
    _exigir_pruebas()
    return {"borrado": pruebas.reiniciar(r.que, DECISIONES), "estado": pruebas.estado()}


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
