"""
Código de barras -> producto del catálogo.

1. Lector local (zxing-cpp): gratis, sin internet, en milisegundos.
2. Si falla (foto borrosa o comprimida), la IA lee los dígitos impresos bajo las barras. Solo se acepta
   si el dígito verificador cuadra.
3. Se busca en el catálogo del local. Si no está, se consulta Open Food Facts (base abierta y gratuita)
   para sugerir el nombre al agregarlo. Es solo una ayuda: su cobertura de productos chilenos es parcial.
"""
from __future__ import annotations

import io
import os

from . import catalogo, llm

BUSCAR_EXTERNO = os.getenv("BUSCAR_CODIGOS_EXTERNOS", "1") == "1"
_CACHE_EXTERNO: dict[str, dict | None] = {}
MAX_PIXELES = 50_000_000
LADO_MAXIMO = 2400


def decodificar_local(imagen: bytes) -> list[str]:
    """Códigos de producto (EAN/UPC) que el lector encuentra en la foto. Vacío si no hay o no se puede."""
    try:
        import zxingcpp
        from PIL import Image, ImageOps
    except ImportError:
        return []
    Image.MAX_IMAGE_PIXELS = MAX_PIXELES       # una imagen "bomba" se rechaza en vez de llenar la memoria
    try:
        img = Image.open(io.BytesIO(imagen))
        img.draft("L", (LADO_MAXIMO, LADO_MAXIMO))  # JPEG grande: se decodifica ya reducido (más rápido)
        img = ImageOps.exif_transpose(img).convert("L")
    except Exception:
        return []
    if max(img.size) > LADO_MAXIMO:            # fotos enormes: se achican; el código sigue siendo legible
        img.thumbnail((LADO_MAXIMO, LADO_MAXIMO))
    intentos = [img]
    if max(img.size) < 2000:          # fotos comprimidas (ej. WhatsApp): probar también ampliada
        intentos.append(img.resize((img.width * 2, img.height * 2)))
    for im in intentos:
        codigos = [r.text for r in zxingcpp.read_barcodes(im)
                   if r.text.isdigit() and catalogo.ean_valido(r.text)]
        if codigos:
            return list(dict.fromkeys(codigos))
    return []


def buscar_externo(codigo: str) -> dict | None:
    """Nombre y marca en Open Food Facts (si está). Nunca bloquea: ante cualquier error devuelve None."""
    if not BUSCAR_EXTERNO:
        return None
    if not codigo.isdigit() or len(codigo) > 14:
        return None
    if codigo in _CACHE_EXTERNO:
        return _CACHE_EXTERNO[codigo]
    if len(_CACHE_EXTERNO) > 5000:
        _CACHE_EXTERNO.clear()
    res = None
    try:
        import httpx
        r = httpx.get(f"https://world.openfoodfacts.org/api/v2/product/{codigo}.json",
                      params={"fields": "product_name,brands,quantity"}, timeout=6,
                      headers={"User-Agent": "AlTiro/0.2 (hackathon)"}).json()
        if r.get("status") == 1:
            p = r["product"]
            nombre = " ".join(x for x in (p.get("product_name"), p.get("brands"), p.get("quantity")) if x)
            if nombre.strip():
                res = {"nombre": nombre.strip(), "fuente": "Open Food Facts",
                       "categoria_sugerida": catalogo.categoria_por_nombre(nombre)}
    except Exception:
        res = None
    _CACHE_EXTERNO[codigo] = res
    return res


def identificar(imagen: bytes, media_type: str = "image/jpeg", usar_ia: bool = True) -> dict:
    codigos = decodificar_local(imagen)
    origen = "lector"
    if not codigos and usar_ia:
        c = llm.leer_codigo(imagen, media_type)
        codigos, origen = ([c], "ia") if c else ([], None)
    if not codigos:
        return {"codigo": None, "origen": None, "producto": None, "sugerencia_externa": None}
    codigo = codigos[0]
    producto = catalogo.buscar_por_codigo(codigo)
    return {"codigo": codigo, "origen": origen, "producto": producto,
            "sugerencia_externa": None if producto else buscar_externo(codigo)}


def por_codigo(codigo: str) -> dict:
    """Código ya leído en el celular (cámara en vivo) -> producto del catálogo. Misma respuesta que `identificar`."""
    producto = catalogo.buscar_por_codigo(codigo)
    return {"codigo": codigo, "origen": "camara", "producto": producto,
            "sugerencia_externa": None if producto else buscar_externo(codigo)}
