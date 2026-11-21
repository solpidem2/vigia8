"""Pruebas de las reglas deterministas (sin red, sin VLM)."""

from __future__ import annotations

import unittest
from datetime import datetime

from app.esquema import MetaEvento
from app.reglas import area_normalizada, es_nocturno, evaluar


def meta(**cambios) -> MetaEvento:
    base = {
        "evento_id": "evt_test_0001",
        "camara_id": "cam01",
        "clase": "person",
        "confianza": 0.82,
        "bbox_norm": [0.40, 0.20, 0.60, 0.65],
        "detecciones_en_frame": 1,
        "ts_dispositivo": "2026-11-20T15:00:00-03:00",
    }
    return MetaEvento(**{**base, **cambios})


class PruebasReglas(unittest.TestCase):
    def test_area_normalizada(self) -> None:
        self.assertAlmostEqual(area_normalizada(meta()), 0.2 * 0.45, places=6)
        self.assertEqual(area_normalizada(meta(bbox_norm=[])), 0.0)

    def test_nocturno(self) -> None:
        self.assertTrue(es_nocturno(datetime(2026, 11, 20, 23, 0)))
        self.assertTrue(es_nocturno(datetime(2026, 11, 20, 3, 0)))
        self.assertFalse(es_nocturno(datetime(2026, 11, 20, 12, 0)))
        self.assertFalse(es_nocturno(None))

    def test_persona_normal(self) -> None:
        resultado = evaluar(meta())
        self.assertEqual(resultado.riesgo, "bajo")
        self.assertIn("person", resultado.descripcion)

    def test_persona_nocturna(self) -> None:
        resultado = evaluar(meta(ts_dispositivo="2026-11-20T23:30:00-03:00"))
        self.assertEqual(resultado.riesgo, "medio")

    def test_persona_muy_cerca(self) -> None:
        resultado = evaluar(meta(bbox_norm=[0.1, 0.1, 0.95, 0.95], confianza=0.9))
        self.assertEqual(resultado.riesgo, "alto")

    def test_varias_personas(self) -> None:
        resultado = evaluar(meta(detecciones_en_frame=4))
        self.assertEqual(resultado.riesgo, "medio")

    def test_objeto_sensible(self) -> None:
        resultado = evaluar(meta(clase="knife", confianza=0.6))
        self.assertEqual(resultado.riesgo, "alto")

    def test_confianza_baja(self) -> None:
        resultado = evaluar(meta(confianza=0.2))
        self.assertEqual(resultado.riesgo, "medio")

    def test_clase_desconocida(self) -> None:
        resultado = evaluar(meta(clase="desconocido"))
        self.assertEqual(resultado.riesgo, "medio")

    def test_nunca_rebaja_un_alto(self) -> None:
        resultado = evaluar(meta(clase="car", riesgo_preliminar="alto"))
        self.assertEqual(resultado.riesgo, "alto")

    def test_limites_de_longitud(self) -> None:
        resultado = evaluar(meta(clase="x" * 60))
        self.assertLessEqual(len(resultado.motivo), 200)


if __name__ == "__main__":
    unittest.main(verbosity=2)
