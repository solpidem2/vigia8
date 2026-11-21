"""Modelos de datos del protocolo (docs/protocolo.md)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Riesgo = Literal["bajo", "medio", "alto"]


class MetaEvento(BaseModel):
    """Metadatos que manda el iPhone junto al frame."""

    model_config = ConfigDict(extra="ignore")

    evento_id: str = Field(min_length=3, max_length=120)
    camara_id: str = Field(min_length=1, max_length=64)
    ts_dispositivo: datetime | None = None
    clase: str = Field(default="desconocido", max_length=64)
    confianza: float = Field(default=0.0, ge=0.0, le=1.0)
    bbox: list[float] = Field(default_factory=list, max_length=4)
    bbox_norm: list[float] = Field(default_factory=list, max_length=4)
    detecciones_en_frame: int = 0
    riesgo_preliminar: Riesgo = "bajo"
    frames_analizados: int = 0
    fps_actual: float = 0.0


class Analisis(BaseModel):
    """Salida del supervisor, validada antes de devolverse.

    La gramática JSON de llama-server ya impide el JSON malformado, pero el modelo
    puede violar rangos; Pydantic es la última puerta.
    """

    model_config = ConfigDict(extra="ignore")

    descripcion: str = Field(min_length=5, max_length=300)
    riesgo: Riesgo
    motivo: str = Field(min_length=3, max_length=200)
    accion_sugerida: str = Field(default="Ninguna", max_length=160)
    confianza: float = Field(default=0.5, ge=0.0, le=1.0)


class RespuestaEvento(BaseModel):
    """Respuesta completa: análisis + trazabilidad."""

    evento_id: str
    descripcion: str
    riesgo: Riesgo
    motivo: str
    accion_sugerida: str
    confianza_modelo: float
    fuente: Literal["vlm", "reglas"]
    latencia_ms: int
    modelo: str
    idioma: str = "es"
    pendiente: bool = False
    # Avisos legibles para la app: "descripcion_pobre", "vlm_no_disponible", etc.
    avisos: list[str] = Field(default_factory=list)
