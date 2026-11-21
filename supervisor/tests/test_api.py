"""Prueba de humo del servicio completo (sin VLM: debe caer a reglas)."""

from __future__ import annotations

import io
import json
import unittest

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app


def jpeg(ancho: int = 320, alto: int = 240) -> bytes:
    memoria = io.BytesIO()
    Image.new("RGB", (ancho, alto), (40, 80, 120)).save(memoria, format="JPEG")
    return memoria.getvalue()


META = {
    "evento_id": "evt_api_0001",
    "camara_id": "cam01",
    "ts_dispositivo": "2026-11-20T15:00:00-03:00",
    "clase": "person",
    "confianza": 0.82,
    "bbox_norm": [0.4, 0.2, 0.6, 0.65],
    "detecciones_en_frame": 1,
}


class PruebasAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cliente = TestClient(app)
        cls.cliente.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.cliente.__exit__(None, None, None)

    def test_salud(self) -> None:
        respuesta = self.cliente.get("/api/v1/health")
        self.assertEqual(respuesta.status_code, 200)
        datos = respuesta.json()
        self.assertEqual(datos["estado"], "ok")
        self.assertEqual(datos["modelo"], "qwen2-vl-2b")
        self.assertIn("cola", datos)

    def test_evento_sin_vlm_cae_a_reglas(self) -> None:
        respuesta = self.cliente.post(
            "/api/v1/eventos",
            data={"meta": json.dumps(META)},
            files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        datos = respuesta.json()
        self.assertEqual(datos["evento_id"], META["evento_id"])
        self.assertIn(datos["fuente"], ("reglas", "vlm"))
        self.assertIn(datos["riesgo"], ("bajo", "medio", "alto"))
        self.assertTrue(datos["descripcion"])
        if datos["fuente"] == "reglas":
            self.assertIn("vlm_no_disponible", datos["avisos"])

    def test_meta_invalida(self) -> None:
        respuesta = self.cliente.post(
            "/api/v1/eventos",
            data={"meta": "{esto no es json"},
            files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
        )
        self.assertEqual(respuesta.status_code, 422)

    def test_frame_no_es_imagen(self) -> None:
        respuesta = self.cliente.post(
            "/api/v1/eventos",
            data={"meta": json.dumps(META)},
            files={"frame": ("frame.jpg", b"no soy una imagen", "image/jpeg")},
        )
        self.assertEqual(respuesta.status_code, 415)

    def test_registrar_camara(self) -> None:
        respuesta = self.cliente.post(
            "/api/v1/camaras",
            json={"camara_id": "cam01", "nombre": "Entrada", "rtsp": "rtsp://x"},
        )
        self.assertEqual(respuesta.status_code, 201)
        self.assertTrue(respuesta.json()["creada"])

    def test_camara_sin_id(self) -> None:
        respuesta = self.cliente.post("/api/v1/camaras", json={"nombre": "sin id"})
        self.assertEqual(respuesta.status_code, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
