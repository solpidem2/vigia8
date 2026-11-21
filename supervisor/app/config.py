"""Configuración del supervisor, cargada de variables de entorno.

Todos los valores tienen un defecto razonable para una LAN doméstica; nada
sensible se escribe en el repositorio.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
RAIZ_REPO = RAIZ.parent


def _texto(nombre: str, defecto: str) -> str:
    return os.getenv(nombre, defecto).strip()


def _numero(nombre: str, defecto: float) -> float:
    crudo = os.getenv(nombre)
    if crudo is None or not crudo.strip():
        return defecto
    return float(crudo)


@dataclass(frozen=True)
class Config:
    host: str
    puerto: int
    vlm_url: str
    vlm_modelo: str
    espera_app_s: float
    espera_vlm_s: float
    cola_max: int
    dir_evidencia: Path
    dir_cache: Path
    ttl_cache_h: float
    imagen_max_lado: int
    # Registro de cámaras y datos operativos (sobrevive a reinicios).
    dir_datos: Path = RAIZ / "data"
    # Días que se conserva la evidencia antes de purgarla.
    retencion_dias: int = 30

    @classmethod
    def cargar(cls) -> "Config":
        return cls(
            host=_texto("VIGIA_HOST", "0.0.0.0"),
            puerto=int(_numero("VIGIA_PORT", 8080)),
            vlm_url=_texto("VIGIA_VLM_URL", "http://127.0.0.1:9931"),
            vlm_modelo=_texto("VIGIA_VLM_MODELO", "qwen2-vl-2b"),
            # La app espera como máximo 8 s (docs/protocolo.md §6).
            espera_app_s=_numero("VIGIA_ESPERA_APP_S", 8.0),
            # Margen para que llama-server termine aunque la app ya se rindió.
            espera_vlm_s=_numero("VIGIA_ESPERA_VLM_S", 25.0),
            cola_max=int(_numero("VIGIA_COLA_MAX", 8)),
            dir_evidencia=Path(_texto("VIGIA_DIR_EVIDENCIA", str(RAIZ_REPO / "evidence"))),
            dir_cache=Path(_texto("VIGIA_DIR_CACHE", str(RAIZ / ".cache"))),
            ttl_cache_h=_numero("VIGIA_TTL_CACHE_H", 24.0),
            imagen_max_lado=int(_numero("VIGIA_IMAGEN_MAX_LADO", 448)),
            dir_datos=Path(_texto("VIGIA_DIR_DATOS", str(RAIZ / "data"))),
            retencion_dias=int(_numero("VIGIA_RETENCION_DIAS", 30)),
        )
