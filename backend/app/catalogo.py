"""
Catálogo de productos del local.

Cada comercio trae su lista como la tenga (Excel, CSV, planilla exportada de su sistema de caja).
Solo el nombre es obligatorio; precio, costo, categoría, código de barras y vida útil son opcionales.
Lo que falte se completa con valores típicos por categoría, que el local puede ajustar.

Archivos:
  data/productos.csv            catálogo base de la demo (con ventas sintéticas)
  data/catalogo_importado.csv   productos importados o agregados desde la app (se suman al base)
"""
from __future__ import annotations

import io
import re
import threading
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd

from . import archivos

DATA = Path(__file__).resolve().parent.parent / "data"
ARCHIVO_BASE = DATA / "productos.csv"
ARCHIVO_IMPORTADO = DATA / "catalogo_importado.csv"
COLUMNAS = ["producto_id", "nombre", "categoria", "codigo_barras", "costo", "precio", "vida_util_dias",
            "venta_base_diaria", "complemento_id"]

# Límites de la planilla que sube el local (contra archivos gigantes o "bombas zip": un Excel es un zip, y uno
# pequeño puede descomprimirse en gigas y botar el servidor)
MAX_ARCHIVO = 6 * 1024 * 1024
MAX_DESCOMPRIMIDO = 40 * 1024 * 1024
MAX_PIEZAS_ZIP = 300
MAX_FILAS = 20_000
MAX_TEXTO = 120

# Vida útil típica en días (supuesto inicial, ajustable por el local). Se usa solo si el catálogo no la trae.
VIDA_UTIL_CATEGORIA = {
    "Lácteos": 21, "Panadería": 7, "Fiambres": 15, "Carnes": 5, "Frutas y verduras": 7, "Preparados": 3,
    "Conservas": 1095, "Abarrotes": 365, "Salsas y untables": 270, "Bebidas": 270, "Snacks y galletas": 180,
    "Congelados": 180, "Otros": 365,
}

# Palabras que delatan la categoría cuando el catálogo no la trae (se busca en el nombre).
# El orden importa: lo más específico va primero ("mantequilla de maní" es untable, no lácteo).
PALABRAS_CATEGORIA = {
    "Salsas y untables": "mani mayo mayonesa ketchup mostaza salsa mermelada untable",
    "Conservas": "atun jurel lata conserva palmito palmitos almibar choclo arveja sardina",
    "Lácteos": "leche yogur yoghurt yogurt quesillo queso mantequilla crema postre jalea manjar kefir",
    "Panadería": "pan marraqueta hallulla queque torta pascua molde amasado",
    "Fiambres": "jamon salame mortadela salchicha longaniza pate",
    "Carnes": "pollo trutro carne vacuno cerdo pavo molida chuleta",
    "Frutas y verduras": "fruta verdura palta tomate lechuga platano manzana cebolla limon frutilla durazno",
    "Preparados": "empanada sandwich ensalada preparado",
    "Abarrotes": "arroz fideo harina semola azucar sal te cafe avena legumbre lenteja poroto garbanzo bicarbonato",
    "Bebidas": "bebida jugo agua gaseosa cerveza vino licor",
    "Snacks y galletas": "galleta alfajor chocolate snack papas cereal barra",
    "Congelados": "congelado helado",
}

# Cómo puede llamarse cada columna en la planilla del local (sin tildes, en minúsculas)
ALIAS_COLUMNAS = {
    "nombre": ["nombre", "producto", "descripcion", "detalle", "articulo", "item", "glosa", "nombre producto"],
    "codigo_barras": ["codigo de barras", "codigo barras", "cod barras", "ean", "ean13", "barcode", "upc", "gtin",
                      "codigo", "cod"],
    "categoria": ["categoria", "familia", "rubro", "seccion", "tipo", "grupo", "departamento"],
    "precio": ["precio", "precio venta", "pvp", "valor", "precio unitario", "p venta"],
    "costo": ["costo", "precio costo", "costo unitario", "p costo", "precio compra", "compra"],
    "vida_util_dias": ["vida util", "vida util dias", "duracion", "dias", "vencimiento dias"],
}

_LOCK = threading.Lock()


def _norm(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", s).split())


def categoria_por_nombre(nombre: str) -> str:
    palabras = set(_norm(nombre).split())
    palabras |= {p[:-2] for p in palabras if p.endswith("es")} | {p[:-1] for p in palabras if p.endswith("s")}  # plurales
    for cat, claves in PALABRAS_CATEGORIA.items():
        if palabras & set(claves.split()):
            return cat
    return "Otros"


def limpiar_codigo(c) -> str | None:
    if c is None or (isinstance(c, float) and pd.isna(c)):
        return None
    s = str(c).strip()
    if re.fullmatch(r"\d+\.0", s):          # Excel guarda códigos como número: 7802920000978.0
        s = s[:-2]
    s = re.sub(r"\D", "", s)
    return s if 8 <= len(s) <= 14 else None


def ean_valido(codigo: str) -> bool:
    """Dígito verificador de EAN-8/UPC-A/EAN-13/GTIN-14: detecta casi cualquier dígito mal leído."""
    if not codigo or not codigo.isdigit() or len(codigo) not in (8, 12, 13, 14):
        return False
    d = [int(x) for x in codigo]
    cuerpo = d[:-1][::-1]
    suma = sum(x * (3 if i % 2 == 0 else 1) for i, x in enumerate(cuerpo))
    return (10 - suma % 10) % 10 == d[-1]


# ---------------------------------------------------------------- lectura del catálogo

def cargar() -> pd.DataFrame:
    """Catálogo completo (base + importado), con columnas normalizadas y valores por defecto."""
    from . import riesgo
    # el catálogo base es el del minimarket de ejemplo: en un local real no se usa
    partes = [pd.read_csv(ARCHIVO_BASE, dtype={"codigo_barras": str}, nrows=None if riesgo.DEMO else 0)]
    if ARCHIVO_IMPORTADO.exists():
        imp = archivos.leer_csv(ARCHIVO_IMPORTADO, COLUMNAS, dtype={"codigo_barras": str})
        imp = imp.dropna(subset=["producto_id", "nombre"])
        partes.append(imp)
    df = pd.concat([x for x in partes if len(x)] or partes[:1], ignore_index=True)
    for c in ("costo", "precio", "vida_util_dias", "venta_base_diaria"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in COLUMNAS:
        if c not in df.columns:
            df[c] = None
    df["codigo_barras"] = df["codigo_barras"].map(limpiar_codigo)
    df["categoria"] = [c if isinstance(c, str) and c.strip() else categoria_por_nombre(n)
                       for c, n in zip(df["categoria"], df["nombre"])]
    df["vida_util_dias"] = [int(min(max(v, 1), 3650)) if pd.notna(v) and v else VIDA_UTIL_CATEGORIA.get(c, 365)
                            for v, c in zip(df["vida_util_dias"], df["categoria"])]
    return df.drop_duplicates("producto_id", keep="last")[COLUMNAS]


def listar(q: str | None = None) -> list[dict]:
    df = cargar()
    if q:
        nq = _norm(q)
        df = df[[bool(nq in _norm(n) or (c and nq in c)) for n, c in zip(df["nombre"], df["codigo_barras"])]]
    out = df[["producto_id", "nombre", "categoria", "codigo_barras", "vida_util_dias"]]
    return out.astype(object).where(out.notna(), None).to_dict("records")


def buscar_por_codigo(codigo: str) -> dict | None:
    for p in listar():
        if p["codigo_barras"] and p["codigo_barras"].lstrip("0") == codigo.lstrip("0"):
            return p
    return None


def obtener(producto_id: str) -> dict | None:
    return next((p for p in listar() if p["producto_id"] == producto_id), None)


# ---------------------------------------------------------------- agregar e importar

def _siguiente_id(df: pd.DataFrame, n: int = 1) -> list[str]:
    usados = [int(m.group(1)) for x in df["producto_id"].astype(str) if (m := re.fullmatch(r"C(\d+)", x))]
    base = max(usados, default=0)
    return [f"C{base + i:05d}" for i in range(1, n + 1)]


def _guardar_importados(nuevos: pd.DataFrame) -> None:
    nuevos = nuevos[COLUMNAS]
    if ARCHIVO_IMPORTADO.exists():
        previos = archivos.leer_csv(ARCHIVO_IMPORTADO, COLUMNAS, dtype={"codigo_barras": str})[COLUMNAS]
        nuevos = pd.concat([previos, nuevos], ignore_index=True)
    archivos.escribir_atomico(ARCHIVO_IMPORTADO, nuevos.to_csv(index=False))


def agregar(nombre: str, categoria: str | None = None, codigo_barras: str | None = None,
            vida_util_dias: int | None = None, precio: float | None = None) -> dict:
    nombre = _texto(nombre)
    if len(nombre) < 2:
        raise ValueError("Escribe el nombre del producto.")
    codigo = limpiar_codigo(codigo_barras)
    if codigo and (existe := buscar_por_codigo(codigo)):
        return existe
    with _LOCK:
        df = cargar()
        fila = {"producto_id": _siguiente_id(df)[0], "nombre": nombre,
                "categoria": categoria or categoria_por_nombre(nombre), "codigo_barras": codigo,
                "precio": precio, "vida_util_dias": vida_util_dias}
        _guardar_importados(pd.DataFrame([fila]).reindex(columns=COLUMNAS))
    return obtener(fila["producto_id"])


def _revisar_zip(contenido: bytes) -> None:
    """Un .xlsx/.ods es un zip: se mira cuánto pesaría descomprimido ANTES de abrirlo."""
    try:
        with zipfile.ZipFile(io.BytesIO(contenido)) as z:
            piezas = z.infolist()
    except zipfile.BadZipFile:
        raise ValueError("No se pudo abrir la planilla. Revisa que sea un Excel válido (.xlsx, .xls u .ods) "
                         "o guárdala como CSV.")
    if len(piezas) > MAX_PIEZAS_ZIP or sum(i.file_size for i in piezas) > MAX_DESCOMPRIMIDO:
        raise ValueError("La planilla es demasiado grande. Deja solo la hoja con los productos o guárdala como CSV.")


def _leer_planilla(contenido: bytes, nombre_archivo: str) -> pd.DataFrame:
    if len(contenido) > MAX_ARCHIVO:
        raise ValueError(f"El archivo pesa más de {MAX_ARCHIVO // (1024 * 1024)} MB.")
    ext = Path(nombre_archivo or "").suffix.lower()
    if ext in (".xlsx", ".xlsm", ".xls", ".ods"):
        if ext != ".xls":
            _revisar_zip(contenido)
        try:
            return pd.read_excel(io.BytesIO(contenido), dtype=str, nrows=MAX_FILAS + 1,
                                 engine="odf" if ext == ".ods" else None)
        except Exception:
            raise ValueError("No se pudo abrir la planilla. Revisa que sea un Excel válido (.xlsx, .xls u .ods) "
                             "o guárdala como CSV.")
    for enc in ("utf-8-sig", "latin-1"):           # CSV: se prueban separador y codificación
        try:
            texto = contenido.decode(enc)
            return pd.read_csv(io.StringIO(texto), sep=None, engine="python", dtype=str, nrows=MAX_FILAS + 1)
        except (UnicodeDecodeError, pd.errors.ParserError):
            continue
    raise ValueError("No se pudo leer el archivo. Usa Excel (.xlsx/.xls/.ods) o CSV.")


def _texto(x) -> str:
    """Texto de una celda: sin caracteres de control, sin espacios de sobra y con largo acotado."""
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return ""
    s = re.sub(r"[\x00-\x1f\x7f]", " ", str(x))
    return re.sub(r"\s+", " ", s).strip()[:MAX_TEXTO]


def _mapear_columnas(cols: list[str]) -> dict[str, str]:
    """Para cada campo de AlTiro, qué columna de la planilla le corresponde."""
    normal = {c: _norm(c) for c in cols}
    mapa: dict[str, str] = {}
    for campo, alias in ALIAS_COLUMNAS.items():
        for a in alias:                                    # primero coincidencia exacta, luego parcial
            hit = next((c for c, n in normal.items() if n == a and c not in mapa.values()), None) or \
                  next((c for c, n in normal.items() if a in n and c not in mapa.values()), None)
            if hit:
                mapa[campo] = hit
                break
    return mapa


def _numero(x):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return None
    s = re.sub(r"[^\d,.\-]", "", str(x))
    if not s:
        return None
    if "," in s and "." in s:            # 1.290,50 -> 1290.50
        s = s.replace(".", "").replace(",", ".")
    elif s.count(".") > 1 or re.fullmatch(r"\d{1,3}\.\d{3}", s):   # 1.290 (miles chilenos)
        s = s.replace(".", "")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return None


def importar(contenido: bytes, nombre_archivo: str, confirmar: bool = False) -> dict:
    """Lee la planilla del local. Sin confirmar devuelve una vista previa; confirmando, agrega los productos.

    Productos ya existentes (mismo código de barras o mismo nombre) no se duplican.
    """
    df = _leer_planilla(contenido, nombre_archivo)
    df = df.dropna(how="all")
    if len(df) > MAX_FILAS:
        raise ValueError(f"La planilla tiene más de {MAX_FILAS:,} filas. Divídela en partes.".replace(",", "."))
    df.columns = [_texto(c)[:60] or f"columna {i + 1}" for i, c in enumerate(df.columns)]
    mapa = _mapear_columnas(list(df.columns))
    if "nombre" not in mapa:
        raise ValueError(f"No encontré la columna con el nombre del producto. Columnas del archivo: {list(df.columns)}")

    actual = cargar()
    codigos = {c.lstrip("0") for c in actual["codigo_barras"] if c}
    nombres = {_norm(n) for n in actual["nombre"]}
    filas, repetidos, sin_nombre = [], 0, 0
    for _, r in df.iterrows():
        nombre = _texto(r[mapa["nombre"]])
        if not nombre:
            sin_nombre += 1
            continue
        codigo = limpiar_codigo(r[mapa["codigo_barras"]]) if "codigo_barras" in mapa else None
        if (codigo and codigo.lstrip("0") in codigos) or _norm(nombre) in nombres:
            repetidos += 1
            continue
        cat = _texto(r[mapa["categoria"]])[:40] if "categoria" in mapa else None
        vida = _numero(r[mapa["vida_util_dias"]]) if "vida_util_dias" in mapa else None
        filas.append({"nombre": nombre, "categoria": cat or categoria_por_nombre(nombre), "codigo_barras": codigo,
                      "precio": _numero(r[mapa["precio"]]) if "precio" in mapa else None,
                      "costo": _numero(r[mapa["costo"]]) if "costo" in mapa else None,
                      "vida_util_dias": int(vida) if vida else None})
        if codigo:
            codigos.add(codigo.lstrip("0"))
        nombres.add(_norm(nombre))

    resumen = {"columnas_detectadas": mapa, "productos_nuevos": len(filas), "ya_existian": repetidos,
               "filas_sin_nombre": sin_nombre, "con_codigo_barras": sum(bool(f["codigo_barras"]) for f in filas),
               "muestra": filas[:5], "importado": False}
    faltan = [c for c in ("codigo_barras", "precio", "categoria") if c not in mapa]
    if faltan:
        resumen["aviso"] = (f"La planilla no trae: {', '.join(faltan)}. Se puede usar igual; "
                            "la categoría se deduce del nombre y la vida útil usa valores típicos.")
    if confirmar and filas:
        with _LOCK:
            nuevos = pd.DataFrame(filas)
            nuevos["producto_id"] = _siguiente_id(cargar(), len(nuevos))
            _guardar_importados(nuevos.reindex(columns=COLUMNAS))
        resumen["importado"] = True
    return resumen
