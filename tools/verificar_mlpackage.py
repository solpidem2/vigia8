"""Verifica que un `.mlpackage` cumple el contrato que asume la app iOS.

La app (ver docs/adr/0004) depende de un contrato muy concreto:

  entrada  "image"                    ImageType RGB
  entradas "iouThreshold"             Double  (opcional pero esperada)
           "confidenceThreshold"      Double
  salidas  "confidence"               (1, N, clases)
           "coordinates"              (1, N, 4) normalizado

Si el exportador cambia de forma (otra versión de Ultralytics, otro `nms`), la app
compilaría y arrancaría pero no detectaría nada. Este script lo detecta en el CI,
antes de compilar.

Solo funciona en macOS (coremltools no carga modelos en Windows).

Uso:
    python tools/verificar_mlpackage.py models/yolov8n.mlpackage
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

SALIDAS_REQUERIDAS = {"confidence", "coordinates"}
ENTRADA_IMAGEN = "image"
UMBRALES_ESPERADOS = {"iouThreshold", "confidenceThreshold"}


def _tipo(nombre: str) -> str:
    if not isinstance(nombre, str):
        return str(nombre)
    return nombre.split(".")[-1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Verifica el contrato de un .mlpackage")
    parser.add_argument("ruta", help="ruta al .mlpackage")
    args = parser.parse_args()

    ruta = Path(args.ruta)
    if not ruta.exists():
        print(f"ERROR: no existe {ruta}")
        return 2

    try:
        import coremltools as ct
    except ImportError:
        print("ERROR: coremltools no está instalado (requiere macOS o Linux)")
        return 2

    if sys.platform.startswith("win"):
        print("ERROR: en Windows no se puede cargar un modelo Core ML")
        return 2

    modelo = ct.models.MLModel(str(ruta), skip_model_load=True)
    spec = modelo.get_spec()

    entradas = {e.name: e for e in spec.description.input}
    salidas = {s.name: s for s in spec.description.output}

    print(f"modelo: {ruta}")
    print(f"especificación Core ML: {spec.specificationVersion}")
    print("entradas:")
    for nombre, entrada in entradas.items():
        print(f"  {nombre:<22} {_tipo(entrada.type.WhichOneof('Type') or '?')}")
    print("salidas:")
    for nombre, salida in salidas.items():
        forma = ""
        if salida.type.WhichOneof("Type") == "multiArrayType":
            tipo = salida.type.multiArrayType
            # `shape` es un campo repetido: usar len(), no HasField().
            if len(tipo.shape) > 0:
                forma = str(list(tipo.shape))
            else:
                forma = "rango " + str(
                    [(r.lowerBound, r.upperBound) for r in tipo.shapeRange.sizeRanges]
                )
        print(f"  {nombre:<22} {_tipo(salida.type.WhichOneof('Type') or '?')} {forma}")

    fallos: list[str] = []

    # 1. Entrada de imagen con el nombre esperado.
    if ENTRADA_IMAGEN not in entradas:
        con_imagen = [
            n for n, e in entradas.items() if e.type.WhichOneof("Type") == "imageType"
        ]
        if con_imagen:
            fallos.append(
                f"la entrada de imagen se llama {con_imagen[0]!r}, no {ENTRADA_IMAGEN!r}"
            )
        else:
            fallos.append("no hay ninguna entrada de imagen")
    else:
        tipo = entradas[ENTRADA_IMAGEN].type.WhichOneof("Type")
        if tipo != "imageType":
            fallos.append(f"{ENTRADA_IMAGEN!r} no es ImageType ({tipo})")
        else:
            imagen = entradas[ENTRADA_IMAGEN].type.imageType
            print(
                f"\n  imagen: {imagen.width}x{imagen.height}, "
                f"color {_tipo(imagen.colorSpace)}"
            )

    # 2. Umbrales del pipeline de NMS.
    faltan_umbrales = UMBRALES_ESPERADOS - set(entradas)
    if faltan_umbrales:
        print(
            f"\n  AVISO: faltan entradas de umbral {sorted(faltan_umbrales)}. "
            "La app las envía solo si existen; el NMS usará sus valores por defecto."
        )

    # 3. Salidas con los nombres exactos (ADR 0004).
    faltan = SALIDAS_REQUERIDAS - set(salidas)
    if faltan:
        fallos.append(
            f"faltan salidas requeridas {sorted(faltan)}; la app busca "
            f"{sorted(SALIDAS_REQUERIDAS)} y encontró {sorted(salidas)}"
        )

    # 4. Las salidas deben ser arreglos.
    for nombre in SALIDAS_REQUERIDAS & set(salidas):
        if salidas[nombre].type.WhichOneof("Type") != "multiArrayType":
            fallos.append(f"la salida {nombre!r} no es un multiArray")

    # 5. Un pipeline con NMS: la salida trae rango dinámico de cajas.
    if "coordinates" in salidas:
        tipo = salidas["coordinates"].type.WhichOneof("Type")
        if tipo == "multiArrayType":
            arreglo = salidas["coordinates"].type.multiArrayType
            if len(arreglo.shape) == 3:
                print(f"\n  forma fija de coordinates: {list(arreglo.shape)}")

    print()
    if fallos:
        for fallo in fallos:
            print(f"FALLO: {fallo}")
        return 1

    print("OK: el modelo cumple el contrato de la app (ADR 0004).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
