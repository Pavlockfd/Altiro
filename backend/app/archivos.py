"""Lectura y escritura de los archivos de datos, a prueba de cortes.

Si el servidor se apaga a mitad de una escritura (corte de luz, cierre a la fuerza), puede quedar una línea cortada.
Con estas funciones:
- una línea dañada se salta al leer, en vez de botar el tablero entero;
- antes de agregar una línea se cierra la anterior si quedó cortada, para no estropear también la nueva;
- los archivos que se reescriben completos se escriben aparte y se reemplazan de una vez (nunca quedan a medias).
"""
from __future__ import annotations

import csv
import io
import json
import logging
import os
import tempfile
from pathlib import Path

import pandas as pd

log = logging.getLogger("altiro")


def _cerrar_linea(f) -> None:
    """Si el archivo no termina en salto de línea (escritura cortada), lo agrega."""
    f.seek(0, os.SEEK_END)
    if f.tell():
        f.seek(f.tell() - 1)
        if f.read(1) != b"\n":
            f.write(b"\n")


def json_linea(registro: dict) -> str:
    return json.dumps(registro, ensure_ascii=False) + "\n"


def anexar_json(ruta: Path, registro: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with open(ruta, "a+b") as f:
        _cerrar_linea(f)
        f.write(json_linea(registro).encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def leer_json(ruta: Path) -> list[dict]:
    """Registros de un archivo de una línea JSON por registro. Las líneas dañadas se saltan (y se avisa)."""
    if not ruta.exists():
        return []
    regs, malas = [], 0
    with open(ruta, encoding="utf-8", errors="replace") as f:
        for linea in f:
            if not linea.strip():
                continue
            try:
                r = json.loads(linea)
            except ValueError:
                malas += 1
                continue
            if isinstance(r, dict):
                regs.append(r)
            else:
                malas += 1
    if malas:
        log.warning("%s: %d línea(s) dañada(s) se ignoraron", ruta.name, malas)
    return regs


def anexar_csv(ruta: Path, columnas: list[str], fila: dict) -> None:
    ruta.parent.mkdir(parents=True, exist_ok=True)
    texto = io.StringIO()
    w = csv.DictWriter(texto, fieldnames=columnas, extrasaction="ignore", lineterminator="\n")
    with open(ruta, "a+b") as f:
        f.seek(0, os.SEEK_END)
        if f.tell() == 0:
            w.writeheader()
        else:
            _cerrar_linea(f)
        w.writerow(fila)
        f.write(texto.getvalue().encode("utf-8"))
        f.flush()
        os.fsync(f.fileno())


def leer_csv(ruta: Path, columnas: list[str], numericas: tuple[str, ...] = (), fechas: tuple[str, ...] = (),
             **kw) -> pd.DataFrame:
    """Tabla de un CSV propio. Filas dañadas (campos de más, números o fechas ilegibles, campos obligatorios
    vacíos) se saltan. Las fechas quedan como texto AAAA-MM-DD."""
    if not ruta.exists():
        return pd.DataFrame(columns=columnas)
    try:
        df = pd.read_csv(ruta, on_bad_lines="skip", encoding_errors="replace", **kw)
    except (pd.errors.EmptyDataError, pd.errors.ParserError, UnicodeDecodeError, ValueError) as e:
        log.warning("%s no se pudo leer (%s): se usa vacío", ruta.name, e.__class__.__name__)
        return pd.DataFrame(columns=columnas)
    for c in columnas:
        if c not in df.columns:
            df[c] = None
    antes = len(df)
    for c in numericas:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in fechas:
        df[c] = pd.to_datetime(df[c].astype(str).str[:10], errors="coerce", format="%Y-%m-%d")
    obligatorias = [c for c in (numericas + fechas + ("lote_id",)) if c in df.columns]
    df = df.dropna(subset=obligatorias)
    for c in fechas:
        df[c] = df[c].dt.strftime("%Y-%m-%d")
    if len(df) < antes:
        log.warning("%s: %d fila(s) dañada(s) se ignoraron", ruta.name, antes - len(df))
    return df


def escribir_atomico(ruta: Path, texto: str) -> None:
    """Escribe en un archivo temporal y lo pone en su lugar de una vez: o queda el archivo viejo o el nuevo."""
    ruta.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=ruta.parent, prefix=f".{ruta.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
            f.write(texto)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, ruta)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def celda_segura(valor) -> str:
    """Para planillas que se abren en Excel: un texto que empieza con = + - @ se tomaría como fórmula
    (podría abrir enlaces o ejecutar acciones). Se le antepone un apóstrofo para que sea solo texto."""
    s = "" if valor is None else str(valor)
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s
