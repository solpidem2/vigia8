"""Prueba la garantía más importante del contrato: la app nunca queda bloqueada.

Se usa un servidor "mudo" que acepta la conexión y no responde nunca, de modo que
el worker queda ocupado y el plazo de la app se cumple de forma determinista.
"""

from __future__ import annotations

import io
import json
import socket
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from PIL import Image

import app.main as modulo
from app.main import app


def jpeg() -> bytes:
    memoria = io.BytesIO()
    Image.new("RGB", (240, 180), (90, 20, 20)).save(memoria, format="JPEG")
    return memoria.getvalue()


class ServidorMudo:
    """Acepta conexiones y no responde: bloquea al cliente hasta su timeout."""

    def __init__(self) -> None:
        self._socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._socket.bind(("127.0.0.1", 0))
        self._socket.listen(8)
        self.puerto = self._socket.getsockname()[1]
        self._abiertas: list[socket.socket] = []
        self._parar = threading.Event()
        self._hilo = threading.Thread(target=self._aceptar, daemon=True)

    def _aceptar(self) -> None:
        while not self._parar.is_set():
            try:
                conexion, _ = self._socket.accept()
                self._abiertas.append(conexion)
            except OSError:
                return

    def __enter__(self) -> "ServidorMudo":
        self._hilo.start()
        return self

    def __exit__(self, *_) -> None:
        self._parar.set()
        for conexion in self._abiertas:
            try:
                conexion.close()
            except OSError:
                pass
        self._socket.close()
        self._hilo.join(timeout=2)


class PruebasNoBloqueo(unittest.TestCase):
    def setUp(self) -> None:
        self._original = modulo.CFG

    def tearDown(self) -> None:
        modulo.CFG = self._original

    def test_sin_respuesta_del_vlm_la_app_recibe_reglas(self) -> None:
        with ServidorMudo() as mudo, TemporaryDirectory() as tmp:
            modulo.CFG = replace(
                self._original,
                vlm_url=f"http://127.0.0.1:{mudo.puerto}",
                espera_app_s=0.15,
                espera_vlm_s=2.0,
                dir_evidencia=Path(tmp) / "evidence",
                dir_cache=Path(tmp) / "cache",
                dir_datos=Path(tmp) / "data",
            )

            cliente = TestClient(app)
            with cliente:
                inicio = time.perf_counter()
                respuesta = cliente.post(
                    "/api/v1/eventos",
                    data={
                        "meta": json.dumps(
                            {
                                "evento_id": "evt_cola_0001",
                                "camara_id": "cam01",
                                "clase": "person",
                                "confianza": 0.8,
                                "bbox_norm": [0.4, 0.2, 0.6, 0.6],
                            }
                        )
                    },
                    files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
                )
                transcurrido = time.perf_counter() - inicio

                self.assertEqual(respuesta.status_code, 200, respuesta.text)
                datos = respuesta.json()
                self.assertEqual(datos["fuente"], "reglas")
                self.assertTrue(datos["pendiente"])
                self.assertLess(transcurrido, 1.5, "la app quedó esperando al VLM")

                # El trabajo sigue en segundo plano y deja evidencia igualmente.
                carpeta = Path(tmp) / "evidence" / "cam01"
                limite = time.monotonic() + 6
                while time.monotonic() < limite:
                    if any(carpeta.rglob("frame.jpg")):
                        break
                    time.sleep(0.1)
                self.assertTrue(any(carpeta.rglob("frame.jpg")), "no se guardó la evidencia")


if __name__ == "__main__":
    unittest.main(verbosity=2)
