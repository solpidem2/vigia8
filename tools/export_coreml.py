"""Exporta YOLOv8 a Core ML.

Debe ejecutarse en macOS o Linux x86-64: coremltools no funciona en Windows.
En este proyecto corre dentro del job `coreml` de .github/workflows/ios.yml.

Uso:
    python tools/export_coreml.py --weights models/yolov8n.pt --imgsz 640 --half
"""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Exporta YOLOv8 a Core ML (.mlpackage)")
    parser.add_argument("--weights", default="models/yolov8n.pt", help="ruta al .pt")
    parser.add_argument("--imgsz", type=int, default=640, choices=[416, 512, 640])
    parser.add_argument(
        "--quantize",
        type=int,
        default=16,
        choices=[16, 8],
        help="16 = FP16 (más rápido en A11); 8 = INT8 solo por tamaño de descarga",
    )
    parser.add_argument(
        "--sin-nms",
        action="store_true",
        help="desactiva el NMS dentro del grafo (por defecto va incluido)",
    )
    parser.add_argument("--out", default="models", help="carpeta de salida")
    args = parser.parse_args()

    if sys.platform.startswith("win"):
        print(
            "ERROR: coremltools no soporta Windows. Usa macOS o WSL2/Ubuntu.",
            file=sys.stderr,
        )
        return 2

    from ultralytics import YOLO  # import tardío: solo existe en el runner

    weights = Path(args.weights)
    if weights.exists():
        model = YOLO(str(weights))
    else:
        # Los pesos no se versionan: Ultralytics los descarga por nombre.
        nombre = weights.name
        print(f"{weights} no existe; se descarga el modelo oficial {nombre}")
        model = YOLO(nombre)
    exported = None
    try:
        exported = model.export(
            format="coreml",
            imgsz=args.imgsz,
            nms=not args.sin_nms,   # NMS en el grafo: la app recibe cajas listas
            quantize=args.quantize,  # 16 = FP16 (A11 es FP16-nativo), 8 = INT8
            batch=1,
        )
    except TypeError:
        # Versiones de Ultralytics anteriores a `quantize`: half / int8.
        print("aviso: esta versión de Ultralytics no acepta quantize; uso half/int8")
        exported = model.export(
            format="coreml",
            imgsz=args.imgsz,
            nms=not args.sin_nms,
            half=args.quantize == 16,
            int8=args.quantize == 8,
            batch=1,
        )
    # Ultralytics escribe el .mlpackage junto a los pesos (aquí, en la raíz),
    # no en --out. Se mueve a la carpeta pedida para que el artefacto y el
    # verificador lo encuentren en models/.
    exportado = Path(exported)
    carpeta = Path(args.out)
    carpeta.mkdir(parents=True, exist_ok=True)
    destino = carpeta / exportado.name
    if exportado.resolve() != destino.resolve():
        if destino.exists():
            if destino.is_dir():
                shutil.rmtree(destino)
            else:
                destino.unlink()
        shutil.move(str(exportado), str(destino))
        exportado = destino
        print(f"Movido a: {exportado}")

    print(f"Modelo exportado en: {exportado}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
