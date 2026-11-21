"""Comprueba que los miembros que usa la UI existen en su tipo.

El compilador de Swift lo detecta, pero aquí no hay compilador. Este script
aproxima esa comprobación: extrae las propiedades y métodos declarados en cada
tipo y verifica cada `instancia.miembro` que aparece en el código.

Cubre el error más fácil de introducir editando a ciegas: renombrar una propiedad
en el motor y olvidar la vista.

Uso:
    python tools/verificar_miembros.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
FUENTES = RAIZ / "ios" / "Sources"

# Instancias conocidas y el archivo donde se declara su tipo.
INSTANCIAS = {
    "motor": "App/MotorVigia.swift",
    "ajustes": "App/Ajustes.swift",
}

PATRON_MIEMBRO = re.compile(r"^\s*(?:@Published\s+)?(?:private(?:\(set\))?\s+)?(?:let|var)\s+([A-Za-z_]\w*)", re.M)
PATRON_FUNCION = re.compile(r"^\s*(?:@discardableResult\s+)?(?:private\s+)?(?:static\s+)?func\s+([A-Za-z_]\w*)", re.M)
PATRON_USO = re.compile(r"\b(motor|ajustes)\.([A-Za-z_]\w*)")


def miembros(archivo: Path) -> set[str]:
    texto = archivo.read_text(encoding="utf-8")
    nombres = set(PATRON_MIEMBRO.findall(texto))
    nombres |= set(PATRON_FUNCION.findall(texto))
    return nombres


def usos_invalidos(texto: str, declarados: dict[str, set[str]]) -> list[tuple[str, str]]:
    """Devuelve (instancia, miembro) usados que no existen en el tipo."""
    malos: list[tuple[str, str]] = []
    for coincidencia in PATRON_USO.finditer(texto):
        instancia, miembro = coincidencia.group(1), coincidencia.group(2)
        if miembro not in declarados[instancia]:
            malos.append((instancia, miembro))
    return malos


def autoprueba() -> int:
    declarados = {"motor": {"riesgo", "iniciar"}, "ajustes": {"umbral"}}
    sano = "motor.riesgo = motor.iniciar(); ajustes.umbral = 1"
    roto = "motor.renombrado = 1; ajustes.inexistente = 2"

    if usos_invalidos(sano, declarados):
        print("FALLO: marca como inválido un uso correcto")
        return 1
    malos = usos_invalidos(roto, declarados)
    if len(malos) != 2:
        print(f"FALLO: esperaba 2 usos inválidos, encontré {len(malos)}")
        return 1
    print("verificador validado: detecta miembros inexistentes y acepta los válidos.")
    return 0


def main() -> int:
    if "--autoprueba" in sys.argv:
        return autoprueba()

    declarados = {
        instancia: miembros(FUENTES / ruta)
        for instancia, ruta in INSTANCIAS.items()
    }
    for instancia, nombres in declarados.items():
        print(f"{instancia}: {len(nombres)} miembros declarados")

    problemas: list[str] = []
    usos = 0

    for archivo in sorted(FUENTES.rglob("*.swift")):
        texto = archivo.read_text(encoding="utf-8")
        if archivo.name in {Path(r).name for r in INSTANCIAS.values()}:
            continue  # dentro de la propia definición
        for instancia, miembro in usos_invalidos(texto, declarados):
            usos += 1
            problemas.append(
                f"{archivo.relative_to(RAIZ)}: {instancia}.{miembro} no existe"
            )

    total_usos = sum(
        len(PATRON_USO.findall(archivo.read_text(encoding="utf-8")))
        for archivo in FUENTES.rglob("*.swift")
        if archivo.name not in {Path(r).name for r in INSTANCIAS.values()}
    )
    print(f"usos revisados: {total_usos}")
    if problemas:
        print()
        for problema in problemas:
            print(f"FALLO: {problema}")
        return 1

    print("OK: todos los miembros usados están declarados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
