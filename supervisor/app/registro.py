"""Registro de cámaras persistente.

Sin esto, cada reinicio del supervisor perdía la zona horaria de las cámaras y la
regla nocturna volvía al valor por defecto.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ZONA_POR_DEFECTO = "America/Santiago"


class RegistroCamaras:
    def __init__(self, carpeta: Path) -> None:
        self.carpeta = carpeta
        self.archivo = carpeta / "camaras.json"
        self._camaras: dict[str, dict[str, Any]] = {}
        self.carpeta.mkdir(parents=True, exist_ok=True)
        self.cargar()

    def cargar(self) -> None:
        if not self.archivo.exists():
            return
        try:
            contenido = json.loads(self.archivo.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(contenido, dict):
            self._camaras = {
                str(clave): valor
                for clave, valor in contenido.items()
                if isinstance(valor, dict)
            }

    def guardar(self) -> None:
        """Escritura atómica: si el proceso muere, no deja un JSON truncado."""
        temporal = self.archivo.with_suffix(".tmp")
        temporal.write_text(
            json.dumps(self._camaras, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        os.replace(temporal, self.archivo)

    def todos(self) -> list[dict[str, Any]]:
        return list(self._camaras.values())

    def obtener(self, camara_id: str) -> dict[str, Any]:
        return self._camaras.get(camara_id, {})

    def zona(self, camara_id: str) -> str:
        return str(self.obtener(camara_id).get("zona_horaria") or ZONA_POR_DEFECTO)

    def registrar(self, datos: dict[str, Any]) -> dict[str, Any]:
        camara_id = str(datos.get("camara_id", "")).strip()
        if not camara_id:
            raise ValueError("camara_id obligatorio")
        entrada = {
            "camara_id": camara_id,
            "nombre": datos.get("nombre", camara_id),
            "rtsp": datos.get("rtsp"),
            "zona_horaria": datos.get("zona_horaria") or ZONA_POR_DEFECTO,
        }
        self._camaras[camara_id] = entrada
        self.guardar()
        return entrada
