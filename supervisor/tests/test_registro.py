"""Pruebas del registro persistente de cámaras y de la purga de evidencia."""

from __future__ import annotations

import unittest
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from app.almacen import Almacen
from app.config import Config
from app.registro import RegistroCamaras


class PruebasRegistro(unittest.TestCase):
    def test_sobrevive_al_reinicio(self) -> None:
        with TemporaryDirectory() as tmp:
            primero = RegistroCamaras(Path(tmp))
            primero.registrar(
                {"camara_id": "cam01", "nombre": "Entrada", "zona_horaria": "Europe/Madrid"}
            )

            # Nueva instancia = reinicio del proceso.
            segundo = RegistroCamaras(Path(tmp))
            self.assertEqual(segundo.zona("cam01"), "Europe/Madrid")
            self.assertEqual(len(segundo.todos()), 1)

    def test_zona_por_defecto_para_camara_desconocida(self) -> None:
        with TemporaryDirectory() as tmp:
            registro = RegistroCamaras(Path(tmp))
            self.assertEqual(registro.zona("inexistente"), "America/Santiago")

    def test_zona_por_defecto_al_registrar_sin_zona(self) -> None:
        with TemporaryDirectory() as tmp:
            registro = RegistroCamaras(Path(tmp))
            entrada = registro.registrar({"camara_id": "cam02"})
            self.assertEqual(entrada["zona_horaria"], "America/Santiago")

    def test_sin_camara_id_falla(self) -> None:
        with TemporaryDirectory() as tmp:
            registro = RegistroCamaras(Path(tmp))
            with self.assertRaises(ValueError):
                registro.registrar({"nombre": "sin id"})

    def test_archivo_corrupto_no_revienta(self) -> None:
        with TemporaryDirectory() as tmp:
            (Path(tmp) / "camaras.json").write_text("{roto", encoding="utf-8")
            registro = RegistroCamaras(Path(tmp))
            self.assertEqual(registro.todos(), [])


def config(tmp: Path) -> Config:
    return Config(
        host="127.0.0.1",
        puerto=0,
        vlm_url="http://127.0.0.1:1",
        vlm_modelo="x",
        espera_app_s=1.0,
        espera_vlm_s=1.0,
        cola_max=2,
        dir_evidencia=tmp / "evidence",
        dir_cache=tmp / "cache",
        ttl_cache_h=1.0,
        imagen_max_lado=448,
        dir_datos=tmp / "data",
        retencion_dias=7,
    )


class PruebasPurga(unittest.TestCase):
    def _crear(self, base: Path, camara: str, fecha: date) -> Path:
        carpeta = base / camara / fecha.strftime("%Y-%m-%d") / "evt_x"
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "frame.jpg").write_bytes(b"x")
        return carpeta

    def test_purga_lo_viejo_y_conserva_lo_reciente(self) -> None:
        with TemporaryDirectory() as tmp:
            almacen = Almacen(config(Path(tmp)))
            base = Path(tmp) / "evidence"
            viejo = self._crear(base, "cam01", date.today() - timedelta(days=30))
            reciente = self._crear(base, "cam01", date.today() - timedelta(days=1))

            borradas = almacen.purgar()

            self.assertEqual(borradas, 1)
            self.assertFalse(viejo.parent.exists())
            self.assertTrue(reciente.exists())

    def test_purga_desactivada_con_cero(self) -> None:
        with TemporaryDirectory() as tmp:
            almacen = Almacen(config(Path(tmp)))
            base = Path(tmp) / "evidence"
            viejo = self._crear(base, "cam01", date.today() - timedelta(days=300))
            self.assertEqual(almacen.purgar(dias=0), 0)
            self.assertTrue(viejo.exists())

    def test_carpeta_con_nombre_raro_se_ignora(self) -> None:
        with TemporaryDirectory() as tmp:
            almacen = Almacen(config(Path(tmp)))
            base = Path(tmp) / "evidence"
            rara = base / "cam01" / "no-es-fecha"
            rara.mkdir(parents=True, exist_ok=True)
            self.assertEqual(almacen.purgar(), 0)
            self.assertTrue(rara.exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
