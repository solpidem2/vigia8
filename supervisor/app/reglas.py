"""Reglas deterministas: riesgo inmediato sin VLM (<1 ms).

Es la capa que siempre responde. El VLM solo enriquece la descripción después.
"""

from __future__ import annotations

from datetime import datetime

from .esquema import Analisis, MetaEvento, Riesgo

# Clases COCO que por sí mismas justifican revisión humana.
CLASES_ALTO = {"knife", "baseball bat"}

# Franja nocturna (hora local de la cámara).
HORA_INICIO_NOCTURNO = 22
HORA_FIN_NOCTURNO = 7

# Umbrales ajustables.
AREA_CERCANA = 0.30      # bbox normalizada que ocupa el 30 % del frame
AREA_PRESENCIA = 0.04    # presencia clara
CONFIANZA_MINIMA = 0.40
CONFIANZA_ALTA = 0.75


def es_nocturno(momento: datetime | None) -> bool:
    if momento is None:
        return False
    hora = momento.hour
    return hora >= HORA_INICIO_NOCTURNO or hora < HORA_FIN_NOCTURNO


def area_normalizada(meta: MetaEvento) -> float:
    """Área del bbox relativa al frame (0..1). 0 si no hay datos válidos."""
    caja = meta.bbox_norm
    if len(caja) != 4:
        return 0.0
    ancho = max(0.0, caja[2] - caja[0])
    alto = max(0.0, caja[3] - caja[1])
    return min(1.0, ancho * alto)


def evaluar(meta: MetaEvento) -> Analisis:
    """Clasifica el evento solo con metadatos del detector."""
    clase = (meta.clase or "desconocido").lower()
    confianza = meta.confianza
    area = area_normalizada(meta)
    nocturno = es_nocturno(meta.ts_dispositivo)

    motivos: list[str] = []
    riesgo: Riesgo = "bajo"
    accion = "Ninguna"

    if clase in CLASES_ALTO:
        riesgo = "alto"
        motivos.append(f"objeto sensible detectado ({clase})")
        accion = "Revisar la grabación y avisar al responsable"

    elif clase == "person":
        if confianza < CONFIANZA_MINIMA:
            riesgo = "medio"
            motivos.append("detección de persona con confianza baja")
        elif area >= AREA_CERCANA and confianza >= CONFIANZA_ALTA:
            riesgo = "alto"
            motivos.append("persona muy cerca de la cámara")
            accion = "Comprobar la zona y avisar"
        elif meta.detecciones_en_frame >= 3:
            riesgo = "medio"
            motivos.append(f"{meta.detecciones_en_frame} personas en el encuadre")
        elif nocturno:
            riesgo = "medio"
            motivos.append("persona en horario nocturno")
            accion = "Revisar la grabación"
        elif area >= AREA_PRESENCIA:
            riesgo = "bajo"
            motivos.append("persona en zona observada")
        else:
            riesgo = "bajo"
            motivos.append("persona lejana en el encuadre")

    elif clase in {"car", "truck", "motorcycle", "bus"}:
        if nocturno:
            riesgo = "medio"
            motivos.append("vehículo en horario nocturno")
        else:
            motivos.append("vehículo detectado")

    elif clase == "desconocido" or confianza < CONFIANZA_MINIMA:
        riesgo = "medio"
        motivos.append("detección poco fiable o clase desconocida")

    if not motivos:
        motivos.append(f"actividad normal ({clase})")

    if meta.riesgo_preliminar == "alto" and riesgo == "bajo":
        # El detector local ya marcó gravedad: no la rebajamos nunca.
        riesgo = "alto"
        motivos.append("el detector local marcó riesgo alto")

    descripcion = (
        f"Se detectó {clase} con confianza {confianza:.2f}"
        + (f" y {meta.detecciones_en_frame} objetos en el encuadre" if meta.detecciones_en_frame > 1 else "")
        + "."
    )

    return Analisis(
        descripcion=descripcion,
        riesgo=riesgo,
        motivo="; ".join(motivos)[:200],
        accion_sugerida=accion,
        confianza=round(min(0.95, max(0.1, confianza)), 2),
    )
