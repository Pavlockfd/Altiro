"""Panel de pruebas: ver el estado, elegir IA real o simulada y volver a cero sin tocar archivos a mano.

Se desactiva con MODO_PRUEBAS=0 (por ejemplo, en un piloto real).
"""
from __future__ import annotations

import os
import random
from datetime import date, datetime, timedelta

import pandas as pd

from . import archivos, catalogo, decisiones, inventario, lecturas, llm, local, recetas, resultados, riesgo, ventas

ACTIVO = os.getenv("MODO_PRUEBAS", "1") != "0"
CATALOGO_EJEMPLO = riesgo.DATA / "ejemplos" / "catalogo_almacen_ejemplo.xlsx"
VENTAS_EJEMPLO = riesgo.DATA / "ejemplos" / "ventas_caja_ejemplo.csv"   # como la exporta una caja: una fila por boleta
DIA_DEMO = riesgo.DIA_BASE_DEMO         # día fijo de los CSV de ejemplo (la app los corre al día real)
ORIGEN_HISTORIAL = "historial_ejemplo"  # marca de los lotes del historial de ejemplo (lote_id H0001…)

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
        try:
            return len(pd.read_csv(ruta, on_bad_lines="skip")) if ruta.exists() else 0
        except (ValueError, pd.errors.ParserError, pd.errors.EmptyDataError):
            return 0

    return {
        "ia": {**llm.uso(), "modo": llm.modo(), "escenario": llm.ESCENARIO["clave"],
               "real_disponible": llm.PROVEEDOR_CONFIGURADO != "mock",
               "proveedor_configurado": llm.PROVEEDOR_CONFIGURADO,
               "fotos_en_memoria": len(llm._CACHE)},
        "catalogo": {"base": filas(catalogo.ARCHIVO_BASE), "importados": filas(catalogo.ARCHIVO_IMPORTADO)},
        "lotes": {"demo": filas(riesgo.DATA / "lotes.csv"), "cargados": filas(lecturas.ARCHIVO_LOTES),
                  "conteos": filas(inventario.ARCHIVO_CONTEOS), "cerrados": filas(inventario.ARCHIVO_CIERRES)},
        "lecturas": {"guardadas": len(lecturas.listar()), "pendientes": len(lecturas._PENDIENTES)},
        "decisiones": len(decisiones.listar()),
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


def reiniciar(que: list[str]) -> list[str]:
    """Borra lo pedido. Nunca toca los datos base de la demo (productos, lotes y ventas sintéticas)."""
    hecho = []
    if "demo" in que:   # «Reiniciar demo», entre un juez y otro: todos parten desde la misma demo
        reiniciar_demo()
        hecho.append("lo hecho en la demo (aprobaciones, conteos, retiros, ventas, lotes y fotos cargados); "
                     "el historial de ejemplo, el nombre del local y el catálogo se mantienen")
    if "lotes" in que and lecturas.ARCHIVO_LOTES.exists():
        lecturas.ARCHIVO_LOTES.unlink()
        resultados.ARCHIVO_CARGAS.unlink(missing_ok=True)
        hecho.append("lotes cargados")
    if "lecturas" in que:
        for ruta in (lecturas.ARCHIVO_LECTURAS, lecturas.ARCHIVO_PENDIENTES):
            ruta.unlink(missing_ok=True)
        lecturas._PENDIENTES.clear()
        hecho.append("lecturas y revisiones")
    if "inventario" in que:
        for ruta in (inventario.ARCHIVO_CONTEOS, inventario.ARCHIVO_CIERRES):
            ruta.unlink(missing_ok=True)
        hecho.append("conteos y cierres de lotes")
    if "decisiones" in que:
        decisiones.borrar()
        hecho.append("decisiones")
    if "local" in que:
        local.borrar()
        recetas.borrar_todas()
        hecho.append("nombre del local y recetas propias")
    if "ventas" in que:
        ventas.borrar()
        hecho.append("ventas cargadas")
    if "sin_historial" in que or "historial_ejemplo" in que:
        quitar_historial()
        if "sin_historial" in que:
            hecho.append("historial de ejemplo")
    if "historial_ejemplo" in que:
        n = cargar_historial()
        hecho.append(f"historial de ejemplo cargado ({n} retiros en 4 semanas)")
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


# ---------------------------------------------------------------- historial de ejemplo (solo modo demo)
# Para que «Resultados» no se vea vacío en la demo: 4 semanas SINTÉTICAS de retiros, acciones aprobadas y tiempos
# de carga antes del día de la demo. Sin tendencia a propósito (no simula una mejora que no se ha medido).
# Sus lotes llevan origen_carga = "historial_ejemplo" y Resultados lo avisa en pantalla.

def _filtrar_historial(dejar_historial: bool) -> None:
    """En lotes cargados, cierres, tiempos de carga y decisiones deja solo lo del historial de ejemplo (lotes H…) o
    solo lo demás."""
    es_h = lambda x: str(x).startswith("H")
    queda = lambda x: es_h(x) == dejar_historial
    for ruta, cols in ((lecturas.ARCHIVO_LOTES, lecturas.COLS_LOTES), (inventario.ARCHIVO_CIERRES, inventario.COLS_CIERRES),
                       (resultados.ARCHIVO_CARGAS, resultados.COLS_CARGAS)):
        if ruta.exists():
            df = archivos.leer_csv(ruta, cols, dtype={"lote_id": str})
            archivos.escribir_atomico(ruta, df[[queda(x) for x in df["lote_id"]]][cols].to_csv(index=False))
    if decisiones.ARCHIVO_DECISIONES.exists():
        regs = [r for r in archivos.leer_json(decisiones.ARCHIVO_DECISIONES) if queda(r.get("lote_id"))]
        archivos.escribir_atomico(decisiones.ARCHIVO_DECISIONES, "".join(archivos.json_linea(r) for r in regs))


def quitar_historial() -> None:
    """Borra solo lo del historial de ejemplo (lotes H…, sus cierres, decisiones y tiempos de carga)."""
    _filtrar_historial(dejar_historial=False)


def reiniciar_demo() -> None:
    """Deja la demo como la encuentra un juez nuevo: borra lo que se hizo en ella (aprobaciones, conteos, retiros,
    ventas registradas, lotes y fotos cargados) y mantiene el historial de ejemplo, el nombre del local y el catálogo."""
    _filtrar_historial(dejar_historial=True)
    for ruta in (inventario.ARCHIVO_CONTEOS, lecturas.ARCHIVO_LECTURAS, lecturas.ARCHIVO_PENDIENTES):
        ruta.unlink(missing_ok=True)
    lecturas._PENDIENTES.clear()
    ventas.borrar()


def cargar_historial(hasta: date | None = None, dias: int = 28) -> int:
    hasta = hasta or riesgo.dia_demo()              # las 4 semanas anteriores al día real
    rng = random.Random(2026)                       # siempre el mismo historial
    prod = catalogo.cargar()
    perecibles = prod[prod["categoria"].isin(["Lácteos", "Panadería", "Fiambres", "Carnes", "Frutas y verduras",
                                              "Preparados"]) & prod["costo"].notna()]
    ids = list(perecibles["producto_id"])
    if not ids:
        return 0
    vida = dict(zip(perecibles["producto_id"], perecibles["vida_util_dias"]))
    lotes, cierres, decs, cargas = [], [], [], []
    ahora = datetime.now().isoformat(timespec="seconds")
    n = 0
    for k in range(dias, 0, -1):
        dia = hasta - timedelta(days=k)
        for _ in range(rng.choice([0, 1, 1, 2, 2, 3])):            # retiros de lotes vencidos ese día
            n += 1
            lid, pid = f"H{n:04d}", rng.choice(ids)
            cant = rng.randint(12, 40)
            lotes.append({"lote_id": lid, "producto_id": pid, "cantidad": cant,
                          "fecha_vencimiento": (dia - timedelta(days=1)).isoformat(), "origen_carga": ORIGEN_HISTORIAL,
                          "fecha_stock": (dia - timedelta(days=int(vida[pid]))).isoformat()})
            botadas = rng.randint(1, max(1, cant // 5))
            cierres.append({"lote_id": lid, "fecha": dia.isoformat(), "motivo": "retirado", "botadas": botadas,
                            "donadas": 0, "responsable": "encargado", "registrado": ahora})
            if rng.random() < 0.7:                                 # antes se aprobó una acción para ese lote
                tipo = rng.choice(["descuento", "descuento", "pack", "aviso"])
                evitada = rng.randint(3, 12) * 1000 if tipo != "aviso" else 0
                reg = {"lote_id": lid, "accion_tipo": tipo, "decision": "aprobada", "responsable": "encargado",
                       "hoy": (dia - timedelta(days=rng.randint(1, 3))).isoformat(), "timestamp": ahora,
                       "producto": str(prod.set_index("producto_id").loc[pid, "nombre"])}
                if evitada:
                    reg["estimado"] = {"unidades_rescatadas": rng.randint(3, 10), "merma_evitada": evitada,
                                       "ganancia_neta": int(evitada * rng.uniform(0.3, 0.8))}
                decs.append(reg)
            cargas.append({"lote_id": lid, "fecha": (dia - timedelta(days=int(vida[pid]))).isoformat(),
                           "segundos": round(rng.uniform(18, 75), 1), "via": rng.choice(["foto", "foto", "foto", "manual"]),
                           "registrado": ahora})
        for _ in range(rng.choice([0, 1])):                         # lotes que se agotaron a tiempo
            n += 1
            lid, pid = f"H{n:04d}", rng.choice(ids)
            lotes.append({"lote_id": lid, "producto_id": pid, "cantidad": rng.randint(10, 30),
                          "fecha_vencimiento": (dia + timedelta(days=2)).isoformat(), "origen_carga": ORIGEN_HISTORIAL,
                          "fecha_stock": (dia - timedelta(days=5)).isoformat()})
            cierres.append({"lote_id": lid, "fecha": dia.isoformat(), "motivo": "agotado", "botadas": 0, "donadas": 0,
                            "responsable": "encargado", "registrado": ahora})
    for ruta, cols, filas in ((lecturas.ARCHIVO_LOTES, lecturas.COLS_LOTES, lotes),
                              (inventario.ARCHIVO_CIERRES, inventario.COLS_CIERRES, cierres),
                              (resultados.ARCHIVO_CARGAS, resultados.COLS_CARGAS, cargas)):
        previo = archivos.leer_csv(ruta, cols, dtype={"lote_id": str})[cols] if ruta.exists() else pd.DataFrame(columns=cols)
        todo = pd.concat([x for x in (previo, pd.DataFrame(filas, columns=cols)) if len(x)] or [previo], ignore_index=True)
        archivos.escribir_atomico(ruta, todo.to_csv(index=False))
    for r in decs:
        archivos.anexar_json(decisiones.ARCHIVO_DECISIONES, r)
    return sum(1 for c in cierres if c["motivo"] == "retirado")
