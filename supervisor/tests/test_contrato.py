"""Verifica el contrato exacto entre el cliente Swift y el supervisor.

El JSON de `meta` se construye igual que lo hace `DatosEvento.json` en
ios/Sources/Network/ClienteSupervisor.swift, y se comprueba que la respuesta
trae todas las claves que espera `AnalisisRemoto` / `SaludSupervisor`.
"""

from __future__ import annotations

import io
import json
import unittest
from datetime import datetime, timezone

from fastapi.testclient import TestClient
from PIL import Image

from app.main import app

# Claves que exige AnalisisRemoto (todas obligatorias salvo pendiente).
CLAVES_RESPUESTA = {
    "evento_id",
    "descripcion",
    "riesgo",
    "motivo",
    "accion_sugerida",
    "confianza_modelo",
    "fuente",
    "latencia_ms",
    "modelo",
}

# Claves que exige SaludSupervisor.
CLAVES_SALUD = {"estado", "modelo", "vlm_disponible", "cola", "cola_max"}


def jpeg() -> bytes:
    memoria = io.BytesIO()
    Image.new("RGB", (320, 240), (12, 34, 56)).save(memoria, format="JPEG")
    return memoria.getvalue()


def meta_como_swift() -> str:
    """Réplica campo a campo de DatosEvento.json (incluye el formato de fecha)."""
    evento = {
        "evento_id": "evt_20261120_231500_123",
        "camara_id": "cam01",
        # Swift usa ISO8601DateFormatter().string(from: Date())
        "ts_dispositivo": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "clase": "person",
        "confianza": 0.87,
        "bbox_norm": [0.41, 0.22, 0.58, 0.71],
        "detecciones_en_frame": 1,
        "riesgo_preliminar": "bajo",
        "fps_actual": 9.4,
    }
    return json.dumps(evento)


class PruebasContrato(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cliente = TestClient(app)
        cls.cliente.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.cliente.__exit__(None, None, None)

    def test_meta_del_cliente_es_aceptada(self) -> None:
        respuesta = self.cliente.post(
            "/api/v1/eventos",
            data={"meta": meta_como_swift()},
            files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        datos = respuesta.json()
        faltan = CLAVES_RESPUESTA - set(datos)
        self.assertFalse(faltan, f"faltan claves para el cliente Swift: {faltan}")

    def test_tipos_que_espera_swift(self) -> None:
        respuesta = self.cliente.post(
            "/api/v1/eventos",
            data={"meta": meta_como_swift()},
            files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
        )
        datos = respuesta.json()
        self.assertIsInstance(datos["evento_id"], str)
        self.assertIsInstance(datos["descripcion"], str)
        self.assertIsInstance(datos["riesgo"], str)
        self.assertIn(datos["riesgo"], ("bajo", "medio", "alto"))
        self.assertIsInstance(datos["confianza_modelo"], float)
        self.assertIsInstance(datos["latencia_ms"], int)
        self.assertIn(datos["fuente"], ("vlm", "reglas"))

    def test_salud_tiene_claves_del_cliente(self) -> None:
        datos = self.cliente.get("/api/v1/health").json()
        faltan = CLAVES_SALUD - set(datos)
        self.assertFalse(faltan, f"faltan claves para SaludSupervisor: {faltan}")
        self.assertIsInstance(datos["vlm_disponible"], bool)
        self.assertIsInstance(datos["cola"], int)

    def test_fecha_sin_zona_horaria_real_del_cliente(self) -> None:
        """El iPhone manda ISO8601 con Z; el servidor debe aceptarlo y usarlo."""
        meta = json.loads(meta_como_swift())
        meta["evento_id"] = "evt_contrato_fecha"
        respuesta = self.cliente.post(
            "/api/v1/eventos",
            data={"meta": json.dumps(meta)},
            files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.text)

    def test_reglas_no_finge_confianza_de_modelo(self) -> None:
        """Sin VLM, confianza_modelo debe ser 0.0: nadie evaluó la imagen."""
        respuesta = self.cliente.post(
            "/api/v1/eventos",
            data={"meta": meta_como_swift()},
            files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
        )
        datos = respuesta.json()
        if datos["fuente"] == "reglas":
            self.assertEqual(datos["confianza_modelo"], 0.0)
            self.assertIn(datos["pendiente"], (True, False))
            self.assertTrue(datos["descripcion"])


class PruebasZonaHoraria(unittest.TestCase):
    """El iPhone manda UTC; la regla nocturna debe evaluarse en hora local."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.cliente = TestClient(app)
        cls.cliente.__enter__()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.cliente.__exit__(None, None, None)

    def test_conversion_utc_a_santiago(self) -> None:
        from app.esquema import MetaEvento
        from app.main import _a_hora_local

        original = MetaEvento(
            evento_id="evt_zona",
            camara_id="cam01",
            ts_dispositivo="2026-11-21T02:15:00Z",
        )
        local = _a_hora_local(original, "America/Santiago")
        assert local.ts_dispositivo is not None
        self.assertEqual((local.ts_dispositivo.day, local.ts_dispositivo.hour), (20, 23))

    def test_utc_nocturno_pero_local_diurno(self) -> None:
        """00:30 UTC = 21:30 en Santiago: todavía NO es horario nocturno."""
        meta = json.loads(meta_como_swift())
        meta["evento_id"] = "evt_zona_api"
        meta["ts_dispositivo"] = "2026-11-21T00:30:00Z"
        respuesta = self.cliente.post(
            "/api/v1/eventos",
            data={"meta": json.dumps(meta)},
            files={"frame": ("frame.jpg", jpeg(), "image/jpeg")},
        )
        self.assertEqual(respuesta.status_code, 200, respuesta.text)
        # Con la hora UTC mal interpretada esto daría "medio".
        self.assertEqual(respuesta.json()["riesgo"], "bajo")


if __name__ == "__main__":
    unittest.main(verbosity=2)
