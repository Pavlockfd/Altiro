"""Inicia AlTiro para uso real en un local, con un vigilante que lo vuelve a levantar si se cae o se cuelga.

    python iniciar.py                  # solo este computador (http://localhost:8000)
    python iniciar.py --red            # también desde el celular en la misma red wifi

Antes, en backend/.env (ver .env.example):
    MODO_PRUEBAS=0                     # apaga el modo demo (fecha simulada, volver a cero, /docs)
    ALTIRO_CLAVE=una-clave-larga       # pide clave para entrar (obligatoria con --red)

El vigilante pregunta cada 20 s a /api/salud. Si el servidor se cayó o no responde 3 veces seguidas, lo reinicia.
Los datos están en disco, así que un reinicio no pierde nada.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
PUERTO = int(os.getenv("ALTIRO_PUERTO", "8000"))


def _leer_env() -> dict[str, str]:
    env = {}
    ruta = AQUI / ".env"
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            k, sep, v = linea.strip().partition("=")
            if sep and not k.startswith("#"):
                env[k.strip()] = v.strip().strip('"').strip("'")
    return {**env, **os.environ}


def _comando(red: bool) -> list[str]:
    # uvicorn con defensas contra conexiones lentas y abusivas (ver app/servidor.py)
    return [sys.executable, "-m", "app.servidor", "--host", "0.0.0.0" if red else "127.0.0.1", "--port", str(PUERTO)]


def _vivo() -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{PUERTO}/api/salud", timeout=10) as r:
            return r.status == 200
    except urllib.error.HTTPError:
        return True          # respondió (aunque sea "ocupado"): está vivo
    except Exception:
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Inicia AlTiro con reinicio automático.")
    ap.add_argument("--red", action="store_true", help="aceptar conexiones de la red local (celular por wifi)")
    red = ap.parse_args().red
    sys.stdout.reconfigure(line_buffering=True)   # los avisos se ven al tiro (también en un registro)

    env = _leer_env()
    if env.get("MODO_PRUEBAS", "1") != "0":
        print("Aviso: el modo demo está activo. Para un local real pon MODO_PRUEBAS=0 en backend/.env")
    if red and not env.get("ALTIRO_CLAVE"):
        sys.exit("Para abrir AlTiro a la red define ALTIRO_CLAVE (8 caracteres o más) en backend/.env")

    reinicios = 0
    while True:
        proceso = subprocess.Popen(_comando(red), cwd=AQUI)
        print(f"AlTiro en http://localhost:{PUERTO}  (Ctrl+C para detener)")
        fallos = 0
        try:
            time.sleep(5)
            while proceso.poll() is None:
                fallos = 0 if _vivo() else fallos + 1
                if fallos >= 3:
                    print("El servidor no responde: se reinicia.")
                    proceso.kill()
                    break
                time.sleep(20)
        except KeyboardInterrupt:
            proceso.terminate()
            proceso.wait(timeout=10)
            return
        proceso.wait()
        reinicios += 1
        espera = min(30, 2 * reinicios)        # si se cae una y otra vez, espera un poco más cada vez
        print(f"Se detuvo (código {proceso.returncode}). Reinicio {reinicios} en {espera} s.")
        time.sleep(espera)


if __name__ == "__main__":
    main()
