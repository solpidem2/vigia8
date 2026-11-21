"""Prueba el enriquecido diferido por WebSocket.

Escenario real: la app recibe las reglas al instante (pendiente) y, cuando el VLM
termina, el resultado llega por `/ws/alertas` como `tipo: "enriquecido"`.
"""

from __future__ import annotations

import io
import json
import threading
import time
import unittest
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from PIL import Image

import app.main as modulo
from app.main import app

ANALISIS = {
    "descripcion": "Dos personas junto a la puerta trasera.",
    "riesgo": "medio",
    "motivo": "Presencia no identificada.",
    "accion_sugerida": "Revisar la grabación",
    "confianza": 0.66,
}


def jpeg() -> bytes:
    memoria = io.BytesIO()
    Image.new("RGB", (240, 180), (10, 90, 40)).save(memoria, format="JPEG")
    return memoria.getvalue()


class _Manejador(BaseHTTPRequestHandler):
    demora = 0.4

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:  # /health
        self.send_response(200)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"{}")

    def do_POST(self) -> None:
        largo = int(self.headers.get("Content-Length", 0) or 0)
        if largo:
            self.rfile.read(largo)
        time.sleep(self.demora)  # simula el tiempo de inferencia en CPU
        cuerpo = json.dumps(
            {"choices": [{"message": {"content": json.dumps(ANALISIS)}}]}
        ).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


class VLMLento:
    def __init__(self) -> None:
        self.servidor = ThreadingHTTPServer(("127.0.0.1", 0), _Manejador)
        self.hilo = threading.Thread(target=self.servidor.serve_forever, daemon=True)

    @property
    def url(self) -> str:
        host, puerto = self.servidor.server_address[:2]
        return f"http://{host}:{puerto}"

    def __enter__(self) -> "VLMLento":
        self.hilo.start()
        return self

    def __exit__(self, *_) -> None:
        self.servidor.shutdown()
        self.servidor.server_close()
        self.hilo.join(timeout=3)


class PruebasWebSocket(unittest.TestCase):
    def test_enriquecido_llega_por_websocket(self) -> None:
        original = modulo.CFG
        with VLMLento() as vlm, TemporaryDirectory() as tmp:
            modulo.CFG = replace(
                original,
                vlm_url=vlm.url,
                espera_app_s=0.05,   # la app no espera: recibe reglas
                espera_vlm_s=10.0,   # el worker sí espera al modelo
                dir_evidencia=Path(tmp) / "evidence",
                dir_cache=Path(tmp) / "cache",
                dir_datos=Path(tmp) / "data",
            )
            try:
                with TestClient(app) as cliente:
                    with cliente.websocket_connect("/ws/alertas?camara_id=cam01") as ws:
                        respuesta = cliente.post(
                            "/api/v1/eventos",
                            data={
                                "meta": json.dumps(
                                    {
                                        "evento_id": "evt_ws_0001",
                                        "camara_id": "cam01",
                                        "clase": "person",
                                        "confianza": 0.66,
                                        "bbox_norm": [0.3, 0.2, 0.7, 0.9],
                                        "detecciones_en_frame": 2,
                                    }
                                )
                            },
                            files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
                        )
                        self.assertEqual(respuesta.status_code, 200, respuesta.text)
                        self.assertTrue(respuesta.json()["pendiente"])

                        mensaje = ws.receive_json()
                        self.assertEqual(mensaje["tipo"], "enriquecido")
                        self.assertEqual(mensaje["evento_id"], "evt_ws_0001")
                        self.assertEqual(mensaje["fuente"], "vlm")
                        self.assertEqual(mensaje["riesgo"], "medio")
                        self.assertIn("personas", mensaje["descripcion"])
            finally:
                modulo.CFG = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
