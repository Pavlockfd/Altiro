"""Servidor HTTP de AlTiro: uvicorn con defensas contra conexiones lentas o abusivas.

Uvicorn no pone un tiempo máximo para recibir las cabeceras de un pedido. Un atacante puede abrir cientos de
conexiones y mandar las cabeceras de a una letra ("slowloris"): ocupa todos los cupos y nadie más entra.
Aquí cada conexión:
- tiene 10 s para mandar las cabeceras de cada pedido, y 120 s para mandar el cuerpo (una foto por 3G alcanza);
- cuenta para un máximo de 30 conexiones abiertas a la vez por dirección (salvo detrás de un proxy propio, donde
  todas llegan desde la misma dirección y el proxy hace ese control).

Lo usa iniciar.py:  python -m app.servidor --host 127.0.0.1 --port 8000
"""
from __future__ import annotations

import argparse
import os
from collections import Counter

import h11
import uvicorn
from uvicorn.protocols.http.h11_impl import H11Protocol

TIEMPO_CABECERAS = 10
TIEMPO_CUERPO = 120
MAX_CONEXIONES_POR_IP = 30
REVISAR_CADA = 2
DETRAS_DE_PROXY = os.getenv("ALTIRO_PROXY", "0") == "1"


class ProtocoloSeguro(H11Protocol):
    _por_ip: Counter = Counter()

    def connection_made(self, transport) -> None:
        super().connection_made(transport)
        self._ip = (self.client or ("?", 0))[0]
        self._contada = False
        self._estado, self._segundos = None, 0
        if not DETRAS_DE_PROXY:
            if ProtocoloSeguro._por_ip[self._ip] >= MAX_CONEXIONES_POR_IP:
                transport.close()
                return
            ProtocoloSeguro._por_ip[self._ip] += 1
            self._contada = True
        self._reloj = self.loop.call_later(REVISAR_CADA, self._revisar)

    def _revisar(self) -> None:
        if self.transport.is_closing():
            return
        estado = self.conn.their_state
        self._segundos = self._segundos + REVISAR_CADA if estado is self._estado else 0
        self._estado = estado
        # IDLE: esperando (o recibiendo a medias) las cabeceras de un pedido. SEND_BODY: recibiendo el cuerpo.
        if (estado is h11.IDLE and self._segundos >= TIEMPO_CABECERAS) or \
           (estado is h11.SEND_BODY and self._segundos >= TIEMPO_CUERPO):
            self.transport.close()
            return
        self._reloj = self.loop.call_later(REVISAR_CADA, self._revisar)

    def connection_lost(self, exc) -> None:
        if getattr(self, "_reloj", None):
            self._reloj.cancel()
        if getattr(self, "_contada", False):
            ProtocoloSeguro._por_ip[self._ip] -= 1
            if ProtocoloSeguro._por_ip[self._ip] <= 0:
                del ProtocoloSeguro._por_ip[self._ip]
            self._contada = False
        super().connection_lost(exc)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    a = ap.parse_args()
    uvicorn.run("app.main:app", host=a.host, port=a.port, http=ProtocoloSeguro,
                workers=1,                       # un solo proceso: los archivos de datos no se escriben a la vez
                server_header=False,             # no anuncia qué servidor es
                limit_concurrency=1000,          # tope global de conexiones (cada dirección tiene su propio tope)
                timeout_keep_alive=5,            # conexiones abiertas sin uso se cierran pronto
                h11_max_incomplete_event_size=16 * 1024)   # cabeceras gigantes se cortan


if __name__ == "__main__":
    main()
