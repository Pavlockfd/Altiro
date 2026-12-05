"""
Evaluación de la lectura de fechas con fotos reales.

Pasa cada foto de eval/fotos/ por el MISMO código que usa la app (llm.leer_etiqueta + lecturas.evaluar)
y compara con la fecha real anotada en eval/etiquetas.csv.

Uso (desde backend/):
    python eval/evaluar.py --variante actual
    python eval/evaluar.py --variante mejorada --solo "(4)" "(9)"

Cada foto gasta 1 llamada de la cuota de Gemini (usa la clave de backend/.env: altiro-dev).

Resultado por foto:
    OK automatico   la fecha es correcta y no hay alertas -> se precarga sola (lo ideal)
    OK con alerta   la fecha es correcta pero hay alerta -> la persona igual debe escribirla (fricción)
    ERROR atajado   la fecha es incorrecta y hay alerta -> la persona la corrige
    ERROR SIN ALERTA  la fecha es incorrecta y se precargaría como buena (lo peligroso)
    FALLO           la IA no respondió (ok=false)
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import date, datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
EVAL = BACKEND / "eval"
sys.path.insert(0, str(BACKEND))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(BACKEND / ".env")

from app import lecturas, llm  # noqa: E402  (después de cargar .env: llm lee el proveedor al importarse)


def tipo_imagen(b: bytes) -> str:
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "image/webp"
    if b[4:8] == b"ftyp":
        return "image/heic"
    return "image/jpeg"


def clasificar(r: dict, ev: dict, real: str) -> str:
    if not r.get("ok"):
        return "FALLO"
    correcta = r.get("fecha_vencimiento") == real
    if correcta:
        return "OK con alerta" if ev["revisar"] else "OK automatico"
    return "ERROR atajado" if ev["revisar"] else "ERROR SIN ALERTA"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variante", default="actual", help="nombre con que se guarda el resultado")
    ap.add_argument("--hoy", default=date.today().isoformat())
    ap.add_argument("--solo", nargs="*", help="solo fotos cuyo nombre contenga alguno de estos textos")
    ap.add_argument("--pausa", type=float, default=5.0,
                    help="segundos entre fotos (el plan gratis limita las solicitudes por minuto)")
    args = ap.parse_args()
    hoy = date.fromisoformat(args.hoy)

    if llm.PROVIDER == "mock":
        sys.exit("LLM_PROVIDER no está configurado (revisa backend/.env).")

    with open(EVAL / "etiquetas.csv", encoding="utf-8") as f:
        filas = list(csv.DictReader(f, delimiter=";"))
    if args.solo:
        filas = [x for x in filas if any(s in x["archivo"] for s in args.solo)]

    print(f"Variante: {args.variante} | modelo: {llm.MODEL} | hoy: {hoy} | fotos: {len(filas)}\n")
    resultados = []
    for i, fila in enumerate(filas, 1):
        if i > 1:
            time.sleep(args.pausa)
        img = (EVAL / "fotos" / fila["archivo"]).read_bytes()
        t0 = time.perf_counter()
        r = llm.leer_etiqueta(img, tipo_imagen(img), hoy)
        seg = time.perf_counter() - t0
        ev = lecturas.evaluar(r, None, hoy) if r.get("ok") else {"alertas": [r.get("error")], "revisar": True}
        res = clasificar(r, ev, fila["fecha_real"])
        resultados.append({
            "archivo": fila["archivo"], "producto": fila["producto"], "tipo_caso": fila["tipo_caso"],
            "fecha_real": fila["fecha_real"], "fecha_ia": r.get("fecha_vencimiento"),
            "texto_fecha": r.get("texto_fecha"), "texto_leido": r.get("texto_leido"),
            "discrepancia": json.dumps(r["discrepancia_texto"]) if r.get("discrepancia_texto") else "",
            "confianza": r.get("confianza"),
            "solo_mes_anio": r.get("solo_mes_anio"), "resultado": res,
            "alertas": " | ".join(a for a in ev["alertas"] if a), "segundos": round(seg, 1),
        })
        print(f"[{i:2}/{len(filas)}] {res:17} real {fila['fecha_real']}  IA {r.get('fecha_vencimiento')!s:10}  "
              f"conf {r.get('confianza')!s:5} {seg:4.1f}s  {fila['producto']}  «{r.get('texto_fecha')}»")

    n = len(resultados)
    cuenta = {k: sum(x["resultado"] == k for x in resultados)
              for k in ("OK automatico", "OK con alerta", "ERROR atajado", "ERROR SIN ALERTA", "FALLO")}
    correctas = cuenta["OK automatico"] + cuenta["OK con alerta"]
    resumen = {
        "variante": args.variante, "modelo": llm.MODEL, "hoy": hoy.isoformat(),
        "ts": datetime.now().isoformat(timespec="seconds"), "fotos": n,
        "fecha_correcta": correctas, "porcentaje": round(100 * correctas / n, 1) if n else None,
        **cuenta, "segundos_promedio": round(sum(x["segundos"] for x in resultados) / n, 1) if n else None,
        "llamadas_ia_hoy": llm.uso()["llamadas_hoy"],
    }
    print(f"\nFecha correcta: {correctas} de {n} ({resumen['porcentaje']}%)")
    for k, v in cuenta.items():
        print(f"  {k:17} {v}")
    print(f"  tiempo promedio  {resumen['segundos_promedio']} s")

    out = EVAL / "resultados"
    out.mkdir(exist_ok=True)
    base = out / f"{datetime.now():%Y%m%d_%H%M}_{args.variante}"
    with open(base.with_suffix(".csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=list(resultados[0].keys()), delimiter=";")
        w.writeheader()
        w.writerows(resultados)
    base.with_suffix(".json").write_text(json.dumps({"resumen": resumen, "fotos": resultados},
                                                    ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nGuardado en {base.with_suffix('.csv')}")


if __name__ == "__main__":
    main()
