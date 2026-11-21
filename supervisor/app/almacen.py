"""Almacenamiento de evidencia y caché de análisis.

Estructura en disco (docs/protocolo.md §4):

    evidence/<camara>/<YYYY-MM-DD>/<evento_id>/
        meta.json
        frame.jpg
        analisis.json
"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import time
from datetime import date, datetime, timedelta
from pathlib import Path

from PIL import Image

from .config import Config
from .esquema import Analisis, MetaEvento


def preparar_imagen(jpeg: bytes, lado_max: int) -> bytes:
    """Reescala si hace falta: el prefill de un VLM escala con los píxeles."""
    with Image.open(io.BytesIO(jpeg)) as imagen:
        imagen.load()
        if imagen.mode != "RGB":
            imagen = imagen.convert("RGB")
        ancho, alto = imagen.size
        mayor = max(ancho, alto)
        if mayor > lado_max:
            factor = lado_max / mayor
            imagen = imagen.resize(
                (max(1, int(ancho * factor)), max(1, int(alto * factor))),
                Image.LANCZOS,
            )
        salida = io.BytesIO()
        imagen.save(salida, format="JPEG", quality=80, optimize=True)
        return salida.getvalue()


def huella(datos: bytes) -> str:
    return hashlib.sha256(datos).hexdigest()


class Almacen:
    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg
        self.cfg.dir_evidencia.mkdir(parents=True, exist_ok=True)
        self.cfg.dir_cache.mkdir(parents=True, exist_ok=True)

    # --- retención ---------------------------------------------------------
    def purgar(self, dias: int | None = None) -> int:
        """Borra carpetas de fecha anteriores al límite. Devuelve cuántas quitó."""
        limite_dias = self.cfg.retencion_dias if dias is None else dias
        if limite_dias <= 0:
            return 0
        corte = date.today() - timedelta(days=limite_dias)
        borradas = 0
        for carpeta_camara in self.cfg.dir_evidencia.iterdir():
            if not carpeta_camara.is_dir():
                continue
            for carpeta_fecha in carpeta_camara.iterdir():
                if not carpeta_fecha.is_dir():
                    continue
                try:
                    fecha = datetime.strptime(carpeta_fecha.name, "%Y-%m-%d").date()
                except ValueError:
                    continue
                if fecha < corte:
                    shutil.rmtree(carpeta_fecha, ignore_errors=True)
                    borradas += 1
        return borradas

    # --- caché -------------------------------------------------------------
    def _ruta_cache(self, clave: str) -> Path:
        return self.cfg.dir_cache / f"{clave}.json"

    def cache_leer(self, clave: str) -> Analisis | None:
        ruta = self._ruta_cache(clave)
        if not ruta.exists():
            return None
        edad_h = (time.time() - ruta.stat().st_mtime) / 3600
        if edad_h > self.cfg.ttl_cache_h:
            ruta.unlink(missing_ok=True)
            return None
        try:
            return Analisis.model_validate_json(ruta.read_text(encoding="utf-8"))
        except ValueError:
            ruta.unlink(missing_ok=True)
            return None

    def cache_escribir(self, clave: str, analisis: Analisis) -> None:
        self._ruta_cache(clave).write_text(
            analisis.model_dump_json(), encoding="utf-8"
        )

    # --- evidencia ---------------------------------------------------------
    def carpeta_evento(self, camara_id: str, evento_id: str) -> Path:
        """Localiza (o crea) la carpeta del evento, sea cual sea su fecha."""
        for carpeta_fecha in sorted(
            (self.cfg.dir_evidencia / camara_id).glob("*"), reverse=True
        ):
            candidata = carpeta_fecha / evento_id
            if candidata.is_dir():
                return candidata
        carpeta = (
            self.cfg.dir_evidencia
            / camara_id
            / datetime.now().strftime("%Y-%m-%d")
            / evento_id
        )
        carpeta.mkdir(parents=True, exist_ok=True)
        return carpeta

    def guardar_clip(self, camara_id: str, evento_id: str, datos: bytes) -> Path:
        carpeta = self.carpeta_evento(camara_id, evento_id)
        destino = carpeta / "clip.mp4"
        destino.write_bytes(datos)
        return destino

    def guardar_frame_extra(
        self, camara_id: str, evento_id: str, indice: int, datos: bytes
    ) -> Path:
        carpeta = self.carpeta_evento(camara_id, evento_id)
        destino = carpeta / f"frame_{indice:03d}.jpg"
        destino.write_bytes(datos)
        return destino

    def guardar(
        self, meta: MetaEvento, jpeg: bytes, analisis: Analisis, fuente: str
    ) -> Path:
        fecha = (meta.ts_dispositivo or datetime.now()).strftime("%Y-%m-%d")
        carpeta = self.cfg.dir_evidencia / meta.camara_id / fecha / meta.evento_id
        carpeta.mkdir(parents=True, exist_ok=True)
        (carpeta / "frame.jpg").write_bytes(jpeg)
        (carpeta / "analisis.json").write_text(
            json.dumps(
                {**analisis.model_dump(), "fuente": fuente},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        (carpeta / "meta.json").write_text(
            meta.model_dump_json(indent=2), encoding="utf-8"
        )
        return carpeta

    def espacio_libre_gb(self) -> float:
        uso = shutil.disk_usage(self.cfg.dir_evidencia)
        return round(uso.free / (1024**3), 1)
