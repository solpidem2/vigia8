"""Pruebas de la subida de clips y frames adicionales (docs/protocolo.md §4)."""

from __future__ import annotations

import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from fastapi.testclient import TestClient
from PIL import Image

import app.main as modulo
from app.main import app


def jpeg(color: tuple[int, int, int] = (30, 30, 30)) -> bytes:
    memoria = io.BytesIO()
    Image.new("RGB", (160, 120), color).save(memoria, format="JPEG")
    return memoria.getvalue()


class PruebasEvidencia(unittest.TestCase):
    def setUp(self) -> None:
        self._original = modulo.CFG

    def tearDown(self) -> None:
        modulo.CFG = self._original

    def test_clip_se_guarda_en_la_carpeta_del_evento(self) -> None:
        from dataclasses import replace

        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            modulo.CFG = replace(
                self._original,
                dir_evidencia=base / "evidence",
                dir_cache=base / "cache",
                dir_datos=base / "data",
            )
            with TestClient(app) as cliente:
                # Primero el evento, para que exista su carpeta.
                cliente.post(
                    "/api/v1/eventos",
                    data={
                        "meta": json.dumps(
                            {
                                "evento_id": "evt_clip_0001",
                                "camara_id": "cam01",
                                "clase": "person",
                                "confianza": 0.7,
                            }
                        )
                    },
                    files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
                )

                respuesta = cliente.post(
                    "/api/v1/evidencia/evt_clip_0001?camara_id=cam01",
                    files={"clip": ("clip.mp4", b"\x00\x00\x00\x18ftypmp42", "video/mp4")},
                )
                self.assertEqual(respuesta.status_code, 200, respuesta.text)
                datos = respuesta.json()
                self.assertTrue(datos["guardada"])
                self.assertIn("clip.mp4", datos["archivos"])

                encontrados = list((base / "evidence").rglob("clip.mp4"))
                self.assertEqual(len(encontrados), 1, "el clip no quedó junto al frame")

    def test_frames_adicionales(self) -> None:
        from dataclasses import replace

        with TemporaryDirectory() as tmp:
            base = Path(tmp)
            modulo.CFG = replace(
                self._original,
                dir_evidencia=base / "evidence",
                dir_cache=base / "cache",
                dir_datos=base / "data",
            )
            with TestClient(app) as cliente:
                respuesta = cliente.post(
                    "/api/v1/evidencia/evt_frames_1?camara_id=cam01",
                    files=[
                        ("frames", ("a.jpg", jpeg((10, 10, 10)), "image/jpeg")),
                        ("frames", ("b.jpg", jpeg((20, 20, 20)), "image/jpeg")),
                    ],
                )
                self.assertEqual(respuesta.status_code, 200, respuesta.text)
                self.assertEqual(len(respuesta.json()["archivos"]), 2)
                self.assertEqual(len(list((base / "evidence").rglob("frame_*.jpg"))), 2)

    def test_evento_id_con_ruta_se_rechaza(self) -> None:
        with TestClient(app) as cliente:
            respuesta = cliente.post(
                "/api/v1/evidencia/..%2F..%2Fevil?camara_id=cam01",
                files={"clip": ("clip.mp4", b"x", "video/mp4")},
            )
            self.assertIn(respuesta.status_code, (404, 422))

    def test_camara_id_invalido_se_rechaza(self) -> None:
        with TestClient(app) as cliente:
            respuesta = cliente.post(
                "/api/v1/evidencia/evt_ok?camara_id=../..",
                files={"clip": ("clip.mp4", b"x", "video/mp4")},
            )
            self.assertEqual(respuesta.status_code, 422)

    def test_sin_archivos_se_rechaza(self) -> None:
        with TestClient(app) as cliente:
            respuesta = cliente.post("/api/v1/evidencia/evt_vacio?camara_id=cam01")
            self.assertEqual(respuesta.status_code, 422)


if __name__ == "__main__":
    unittest.main(verbosity=2)
