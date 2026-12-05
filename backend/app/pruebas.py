"""Panel de pruebas: ver el estado, elegir IA real o simulada y volver a cero sin tocar archivos a mano.

Se desactiva con MODO_PRUEBAS=0 (por ejemplo, en un piloto real).
"""
from __future__ import annotations

import os

import pandas as pd

from . import catalogo, lecturas, llm, riesgo

ACTIVO = os.getenv("MODO_PRUEBAS", "1") != "0"
CATALOGO_EJEMPLO = riesgo.DATA / "ejemplos" / "catalogo_almacen_ejemplo.xlsx"

# Respuestas simuladas de la IA. Las fechas se escriben relativas a la fecha de prueba ({+10} = 10 días después).
ESCENARIOS: dict[str, dict] = {
    "normal": {"titulo": "Fecha clara, sin problemas",
               "respuesta": {"fecha_vencimiento": "{+20}", "texto_fecha": "VENC {+20:dmy}",
                             "texto_leido": "VENC {+20:dmy} L2411", "confianza": "alta"}},
    "pronto": {"titulo": "Vence en 2 días (debería aparecer en Hoy)",
               "respuesta": {"fecha_vencimiento": "{+2}", "texto_fecha": "V:{+2:dmy}",
                             "texto_leido": "V:{+2:dmy} L118", "confianza": "alta"}},
    "vencida": {"titulo": "Fecha ya vencida (debe alertar)",
                "respuesta": {"fecha_vencimiento": "{-3}", "texto_fecha": "VENC {-3:dmy}",
                              "texto_leido": "VENC {-3:dmy}", "confianza": "alta"}},
    "lejana": {"titulo": "Fecha absurda para el producto (debe alertar)",
               "respuesta": {"fecha_vencimiento": "{+3000}", "texto_fecha": "{+3000:dmy}",
                             "texto_leido": "{+3000:dmy}", "confianza": "media"}},
    "mes_anio": {"titulo": "Solo mes y año (usa el último día del mes)",
                 "respuesta": {"fecha_vencimiento": "{+200:m01}", "solo_mes_anio": True,
                               "texto_fecha": "EXP {+200:my}", "texto_leido": "EXP {+200:my}", "confianza": "alta"}},
    "elaboracion": {"titulo": "Elaboración posterior al vencimiento (debe alertar)",
                    "respuesta": {"fecha_vencimiento": "{+5}", "fecha_elaboracion": "{+9}",
                                  "texto_fecha": "{+5:dmy}", "texto_leido": "ELAB {+9:dmy} VENC {+5:dmy}",
                                  "confianza": "media"}},
    "baja": {"titulo": "Confianza baja (pide escribirla mirando el envase)",
             "respuesta": {"fecha_vencimiento": "{+15}", "texto_fecha": "{+15:dmy}?",
                           "texto_leido": "borroso", "confianza": "baja"}},
    "sin_fecha": {"titulo": "La foto no muestra fecha",
                  "respuesta": {"fecha_vencimiento": None, "texto_leido": "", "confianza": "baja"}},
    "error": {"titulo": "La IA no responde (caída o sin cuota)", "error": True},
}


def estado() -> dict:
    def filas(ruta) -> int:
        return len(pd.read_csv(ruta)) if ruta.exists() else 0

    return {
        "ia": {**llm.uso(), "modo": llm.modo(), "escenario": llm.ESCENARIO["clave"],
               "real_disponible": llm.PROVEEDOR_CONFIGURADO != "mock",
               "proveedor_configurado": llm.PROVEEDOR_CONFIGURADO,
               "fotos_en_memoria": len(llm._CACHE)},
        "catalogo": {"base": filas(catalogo.ARCHIVO_BASE), "importados": filas(catalogo.ARCHIVO_IMPORTADO)},
        "lotes": {"demo": filas(riesgo.DATA / "lotes.csv"), "cargados": filas(lecturas.ARCHIVO_LOTES)},
        "lecturas": {"guardadas": len(lecturas.listar()), "pendientes": len(lecturas._PENDIENTES)},
        "escenarios": {k: v["titulo"] for k, v in ESCENARIOS.items()},
    }


def usar_ia(modo: str, escenario: str | None = None) -> None:
    if modo == "real":
        if llm.PROVEEDOR_CONFIGURADO == "mock":
            raise ValueError("No hay clave de IA configurada en .env: solo se puede simular.")
        llm.cambiar_modo("real")
    elif modo == "simulada":
        if escenario not in ESCENARIOS:
            raise ValueError("Escenario desconocido.")
        llm.cambiar_modo("simulada", escenario, ESCENARIOS[escenario])
    else:
        raise ValueError("Modo debe ser 'real' o 'simulada'.")


def imagen_codigo(codigo: str) -> bytes:
    """PNG con un código EAN-13 (con margen blanco, como en un envase) para probar el lector sin envase a mano."""
    import io

    import numpy as np
    import zxingcpp
    from PIL import Image, ImageOps

    codigo = catalogo.limpiar_codigo(codigo) or ""
    if not catalogo.ean_valido(codigo) or len(codigo) != 13:
        raise ValueError("Código EAN-13 inválido.")
    barras = Image.fromarray(np.array(zxingcpp.create_barcode(codigo, zxingcpp.BarcodeFormat.EAN13).to_image(scale=4)))
    buf = io.BytesIO()
    ImageOps.expand(barras.convert("L"), border=40, fill=255).save(buf, "PNG")
    return buf.getvalue()


def reiniciar(que: list[str], decisiones: list) -> list[str]:
    """Borra lo pedido. Nunca toca los datos base de la demo (productos, lotes y ventas sintéticas)."""
    hecho = []
    if "lotes" in que and lecturas.ARCHIVO_LOTES.exists():
        lecturas.ARCHIVO_LOTES.unlink()
        hecho.append("lotes cargados")
    if "lecturas" in que:
        if lecturas.ARCHIVO_LECTURAS.exists():
            lecturas.ARCHIVO_LECTURAS.unlink()
        lecturas._PENDIENTES.clear()
        hecho.append("lecturas y revisiones")
    if "decisiones" in que:
        decisiones.clear()
        hecho.append("decisiones")
    if "cache" in que:
        llm._CACHE.clear()
        hecho.append("memoria de fotos ya leídas")
    if "catalogo" in que and catalogo.ARCHIVO_IMPORTADO.exists():
        catalogo.ARCHIVO_IMPORTADO.unlink()
        hecho.append("catálogo importado")
    if "catalogo_ejemplo" in que:
        if catalogo.ARCHIVO_IMPORTADO.exists():
            catalogo.ARCHIVO_IMPORTADO.unlink()
        r = catalogo.importar(CATALOGO_EJEMPLO.read_bytes(), CATALOGO_EJEMPLO.name, confirmar=True)
        hecho.append(f"catálogo de ejemplo ({r['productos_nuevos']} productos)")
    return hecho
