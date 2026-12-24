"""Verifica un .ipa sin necesidad de macOS.

Comprueba que el paquete es un zip con la estructura correcta, que el ejecutable
es ARM64, que el modelo Core ML está embebido y que el Info.plist tiene los
valores que espera el proyecto.

Uso:
    python tools/verificar_ipa.py dist/Vigia8.ipa
"""

from __future__ import annotations

import argparse
import plistlib
import struct
import sys
import zipfile
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Verifica un IPA de Vigía 8")
    parser.add_argument("ruta", nargs="?", default="dist/Vigia8.ipa")
    args = parser.parse_args()

    ruta = Path(args.ruta)
    if not ruta.exists():
        print(f"ERROR: no existe {ruta}")
        return 2

    with zipfile.ZipFile(ruta) as z:
        nombres = z.namelist()
        fallos: list[str] = []

        ejecutable = "Payload/Vigia8.app/Vigia8"
        info = "Payload/Vigia8.app/Info.plist"
        modelos = ["yolov8n", "yolov8s", "yolo26n"]

        if ejecutable not in nombres:
            fallos.append(f"falta el ejecutable {ejecutable}")
        if info not in nombres:
            fallos.append("falta Info.plist")
        else:
            pl = plistlib.loads(z.read(info))
            print("Info.plist:")
            for clave in (
                "CFBundleIdentifier",
                "MinimumOSVersion",
                "CFBundleShortVersionString",
                "UIRequiredDeviceCapabilities",
            ):
                print(f"  {clave}: {pl.get(clave)}")
            if pl.get("CFBundleIdentifier") != "com.claudio.vigia8":
                fallos.append("CFBundleIdentifier no es com.claudio.vigia8")
            if pl.get("MinimumOSVersion") != "16.0":
                fallos.append(f"MinimumOSVersion inesperado: {pl.get('MinimumOSVersion')}")
            if "arm64" not in (pl.get("UIRequiredDeviceCapabilities") or []):
                fallos.append("UIRequiredDeviceCapabilities no incluye arm64")
            if not pl.get("NSLocalNetworkUsageDescription"):
                fallos.append("falta NSLocalNetworkUsageDescription")

        if ejecutable in nombres:
            datos = z.read(ejecutable)
            if len(datos) < 12:
                fallos.append("ejecutable demasiado pequeño")
            else:
                magic, cputype = struct.unpack("<II", datos[:8])
                es_arm64 = magic == 0xFEEDFACF and (cputype & 0xFFFFFFFF) == 0x0100000C
                print(f"ejecutable: magic 0x{magic:08X}, arm64={es_arm64}, {len(datos)/1024:.0f} KB")
                if not es_arm64:
                    fallos.append("el ejecutable no es ARM64")

        for nombre_modelo in modelos:
            prefijo = f"Payload/Vigia8.app/{nombre_modelo}.mlmodelc/"
            entradas_modelo = [n for n in nombres if n.startswith(prefijo)]
            print(f"{nombre_modelo}.mlmodelc: {len(entradas_modelo)} entradas")
            if not entradas_modelo:
                fallos.append(f"falta {nombre_modelo}.mlmodelc en el bundle")
            elif not any(n.endswith("weight.bin") for n in entradas_modelo):
                fallos.append(f"{nombre_modelo}.mlmodelc sin weight.bin")

        firmado = any("_CodeSignature" in n for n in nombres)
        print(f"firmado: {firmado} (se espera False para el IPA sin firmar)")

    if fallos:
        print()
        for fallo in fallos:
            print(f"FALLO: {fallo}")
        return 1

    print("\nOK: el IPA es válido para firmar e instalar con Sideloadly.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
