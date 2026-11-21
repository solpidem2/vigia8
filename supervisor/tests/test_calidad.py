"""Pruebas del control de calidad de descripciones.

El caso real que motivó esto: SmolVLM-256M respondió `"person"` a una escena con
una persona. JSON válido, información nula.
"""

from __future__ import annotations

import unittest

from app.calidad import descripcion_util


class PruebasCalidad(unittest.TestCase):
    def test_respuesta_real_del_256m_es_pobre(self) -> None:
        self.assertFalse(descripcion_util("person", "person"))

    def test_repetir_la_clase_con_puntuacion(self) -> None:
        self.assertFalse(descripcion_util("Person.", "person"))
        self.assertFalse(descripcion_util("persona", "person"))

    def test_solo_dos_palabras(self) -> None:
        self.assertFalse(descripcion_util("una persona", "person"))

    def test_descripcion_util_de_verdad(self) -> None:
        self.assertTrue(
            descripcion_util(
                "Una persona camina hacia la puerta con una mochila al hombro.",
                "person",
            )
        )

    def test_descripcion_corta_pero_con_contenido(self) -> None:
        self.assertTrue(descripcion_util("Dos personas junto al portón.", "person"))

    def test_vacia_o_espacios(self) -> None:
        self.assertFalse(descripcion_util("", "person"))
        self.assertFalse(descripcion_util("    ", "person"))

    def test_clase_distinta_no_importa(self) -> None:
        self.assertTrue(descripcion_util("Un coche rojo aparcado en doble fila.", "car"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
