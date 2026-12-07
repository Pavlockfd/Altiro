"""Idea de receta para el WhatsApp a clientes suscritos.

Si lo que hay que mover es un ingrediente (carne molida, tomate, pan…), se propone un plato conocido que lo use y
que se pueda hacer con lo que vende el local; gana el que además usa otro producto que también hay que mover.
Si es algo que se come solo (bebida, helado, empanada…), va una frase de antojo. Chicles, golosinas y alcohol no
llevan nada: solo el precio. El mensaje no dice que el producto está por vencer.

Los clásicos vienen en data/recetas.json (texto propio). El local puede agregar las suyas (data/recetas_propias.json),
que tienen prioridad sobre los clásicos.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
import unicodedata
import uuid
from functools import lru_cache

from . import riesgo

ARCHIVO_BASE = riesgo.DATA / "recetas.json"
ARCHIVO_PROPIAS = riesgo.DATA / "recetas_propias.json"
MAX_PROPIAS = 200
MAX_INGREDIENTES = 8
# Lo que se da por hecho que hay en cualquier casa: si el local no lo vende, la receta igual vale
DE_LA_CASA = {"huevo", "harina", "azucar", "aceite", "sal", "canela", "oregano", "pimienta"}
_LOCK = threading.Lock()


@lru_cache(maxsize=8192)
def _n(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower()).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s).strip()


@lru_cache(maxsize=1)
def _base() -> dict:
    return json.loads(ARCHIVO_BASE.read_text(encoding="utf-8"))


def _empieza(nombre: str, palabra: str) -> bool:
    """¿El producto ES esa cosa? Calza el comienzo del nombre ("Tomate (kg)" es tomate; "Yogur batido frutilla"
    no es frutilla). Acepta plural (tomates, fideos)."""
    patron = _patron(palabra)
    return patron is not None and patron.match(nombre) is not None


@lru_cache(maxsize=4096)
def _patron(palabra: str):
    palabra = _n(palabra)
    return re.compile(rf"{re.escape(palabra)}(s|es)?\b") if palabra else None


def _algun(nombre: str, palabras) -> bool:
    return any(_empieza(nombre, p) for p in palabras)


def _grupo(texto: str) -> tuple[list[str], bool]:
    """"tallarin|fideo?" -> (["tallarin", "fideo"], opcional=True)."""
    opcional = texto.strip().endswith("?")
    return [a.strip() for a in texto.strip().rstrip("?").split("|") if a.strip()], opcional


def _corto(nombre: str) -> str:
    """"Palta hass (kg)" -> "palta hass"; "Carne molida 5% (500 g)" -> "carne molida"."""
    s = re.sub(r"\(.*?\)", "", nombre)
    s = re.sub(r"(?<!\w)\d+([.,]\d+)?\s*%", "", s)
    s = re.sub(r"\b\d+([.,]\d+)?\s*%?\s*(kg|g|gr|grs|l|lt|ml|cc|u|un|unid)?\b\.?", "", s, flags=re.I)
    s = re.sub(r"\s+", " ", s).strip(" -·,")
    # en minúscula para ir dentro de la frase, salvo marcas escritas con mayúsculas por dentro ("Coca-Cola")
    return " ".join(w if any(c.isupper() for c in w[1:]) else w.lower() for w in s.split(" "))


def _generico(nombre: str, alts: list[str]) -> str:
    """Lo que se nombra en "También tenemos…": el ingrediente, sin la marca ni el tamaño, con las tildes del
    catálogo ("Mayonesa Kraft 380 g" -> "mayonesa"; "Plátano (kg)" -> "plátano")."""
    corto = _corto(nombre)
    alt = next((a for a in alts if _empieza(_n(nombre), a)), alts[0])
    palabras = corto.split(" ")
    return " ".join(palabras[:len(alt.split())]) if len(palabras) >= len(alt.split()) else corto


# ------------------------------------------------------------------ recetas del local
def propias() -> list[dict]:
    if not ARCHIVO_PROPIAS.exists():
        return []
    try:
        datos = json.loads(ARCHIVO_PROPIAS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in datos if isinstance(r, dict) and r.get("plato") and isinstance(r.get("usa"), list)] \
        if isinstance(datos, list) else []


def _guardar(lista: list[dict]) -> None:
    from . import archivos
    archivos.escribir_atomico(ARCHIVO_PROPIAS, json.dumps(lista, ensure_ascii=False, indent=2))


def agregar(plato: str, ingredientes: list[str]) -> dict:
    plato = re.sub(r"\s+", " ", plato or "").strip()[:60]
    limpios = []
    for i in ingredientes:
        # «|» y «?» tienen significado en la base (alternativa, opcional): en lo que escribe el local no cuentan
        i = re.sub(r"\s+", " ", re.sub(r"[|?¿]", " ", str(i or ""))).strip().strip(".")[:40]
        if i and _n(i) not in [_n(x) for x in limpios]:
            limpios.append(i)
    if len(plato) < 3:
        raise ValueError("Escribe el nombre del plato.")
    if not limpios:
        raise ValueError("Anota al menos un ingrediente que vendas.")
    if len(limpios) > MAX_INGREDIENTES:
        raise ValueError(f"Hasta {MAX_INGREDIENTES} ingredientes por receta.")
    nueva = {"id": uuid.uuid4().hex[:10], "plato": plato, "usa": limpios}
    with _LOCK:
        lista = propias()
        if len(lista) >= MAX_PROPIAS:
            raise ValueError(f"Ya hay {MAX_PROPIAS} recetas tuyas: borra alguna para agregar otra.")
        _guardar(lista + [nueva])
    return nueva


def borrar(receta_id: str) -> bool:
    with _LOCK:
        lista = propias()
        nueva = [r for r in lista if r.get("id") != receta_id]
        if len(nueva) == len(lista):
            return False
        _guardar(nueva)
    return True


def borrar_todas() -> None:
    ARCHIVO_PROPIAS.unlink(missing_ok=True)


def resumen() -> dict:
    return {"clasicas": len(_base()["recetas"]), "propias": propias()}


# ------------------------------------------------------------------ la idea para el mensaje
@lru_cache(maxsize=8192)
def tipo(nombre: str, categoria: str = "") -> str:
    """"alcohol", "solo" (se come o toma solo) o "ingrediente". Manda el nombre; la categoría del catálogo
    ayuda con las marcas ("Coca-Cola 1,5 L" está en Bebidas)."""
    n, b = _n(nombre), _base()
    if _algun(n, b["alcohol"]) or any(re.search(rf"\b{re.escape(_n(a).strip())}\b", n) for a in b["alcohol"]):
        return "alcohol"
    if _algun(n, b["se_come_solo"]) or categoria in b["categorias_solas"]:
        return "solo"
    return "ingrediente"


def idea(nombre: str, catalogo: list[tuple[str, str]], por_mover: set[str] = frozenset(), semilla: str = "",
         categoria: str = "") -> str | None:
    """Línea para el WhatsApp, o None si no corresponde (golosinas, alcohol, nada que calce).

    nombre: el producto que hay que mover. catalogo: (nombre, categoría) de lo que vende el local.
    por_mover: nombres de otros productos que también conviene mover (la receta que los use gana).
    semilla: para que entre recetas igual de buenas no salga siempre la misma (p. ej. lote + día).
    """
    n, b = _n(nombre), _base()
    t = tipo(nombre, categoria)
    if t == "alcohol":
        return None
    if t == "solo":
        for a in b["antojos"]:
            if _algun(n, a["si"]) or categoria in a.get("categorias", []):
                return a["frase"].format(p=_corto(nombre))
        return None
    cat = [(_n(c), c) for c, k in catalogo if tipo(c, k) == "ingrediente"]
    mover = {_n(x) for x in por_mover}
    candidatas = []
    fuentes = [(r, True) for r in propias()] + [(r, False) for r in b["recetas"]]
    for r, es_propia in fuentes:
        grupos = [_grupo(g) for g in r["usa"]]
        if not any(_algun(n, alts) for alts, opcional in grupos if not opcional):
            continue          # el producto no es un ingrediente principal (la palta "opcional" no hace una ensalada de palta)
        otros, falta, completo = [], False, True
        for alts, opcional in grupos:
            if _algun(n, alts):
                continue
            hay = next((orig for cn, orig in cat if _algun(cn, alts)), None)
            if hay:
                otros.append((_generico(hay, alts), _n(hay) in mover))
            elif not opcional:
                completo = False                           # p. ej. harina o huevos, que el local no vende
                if not es_propia and not DE_LA_CASA & {_n(a) for a in alts}:
                    falta = True                           # el local no vende algo indispensable
                    break
        if falta:
            continue
        rescata = sum(1 for _, m in otros if m)
        azar = hashlib.sha1(f"{semilla}|{r['plato']}".encode()).hexdigest()
        candidatas.append(((es_propia, rescata, completo, len(otros), azar), r["plato"], otros, completo))
    if not candidatas:
        return None
    _, plato, otros, completo = max(candidatas)
    if plato[:1].isupper() and not plato[1:2].isupper():   # va dentro de la frase: "Idea para hoy: pan con…"
        plato = plato[0].lower() + plato[1:]
    # Sin listar ingredientes ("también tenemos tomate" sobra). "Está todo aquí" solo si es verdad: si falta algo
    # de la casa (harina, huevos) que el local no vende, no se promete.
    return f"Idea para hoy: {plato}." + (" ¡Aquí encuentras todo para prepararlo!" if otros and completo else "")
