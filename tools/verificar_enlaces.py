"""Comprueba que los enlaces internos de la documentación resuelven.

Con once documentos y varios ADRs, un enlace roto es fácil de dejar atrás al mover
archivos. Ignora enlaces externos (http/https) y anclas dentro del mismo fichero.

Uso:
    python tools/verificar_enlaces.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PATRON = re.compile(r"\[[^\]]*\]\(([^)]+)\)")

# Documentación de terceros descargada: no es nuestra y no hay que arreglarla.
EXCLUIDOS = (
    ".git",
    ".venv",
    "node_modules",
    "tools/actionlint",
    "tools/llama",
    "tools/ffmpeg",
    "tools/gh",
    "dist",
)


def _excluido(archivo: Path) -> bool:
    texto = archivo.relative_to(RAIZ).as_posix()
    return any(texto.startswith(prefijo) for prefijo in EXCLUIDOS)


def destinos(archivo: Path) -> list[tuple[int, str]]:
    encontrados: list[tuple[int, str]] = []
    for numero, linea in enumerate(archivo.read_text(encoding="utf-8").splitlines(), 1):
        for coincidencia in PATRON.finditer(linea):
            encontrados.append((numero, coincidencia.group(1).strip()))
    return encontrados


def resuelve(archivo: Path, destino: str) -> bool:
    if destino.startswith(("http://", "https://", "mailto:", "#")):
        return True
    objetivo = destino.split("#")[0].strip()
    if not objetivo:
        return True
    ruta = (archivo.parent / objetivo).resolve()
    return ruta.exists()


def main() -> int:
    if "--autoprueba" in sys.argv:
        temporal = RAIZ / "docs" / ".prueba-enlaces.md"
        temporal.write_text(
            "[bien](../README.md)\n[mal](no-existe.md)\n[web](https://ejemplo.com)\n",
            encoding="utf-8",
        )
        try:
            resultados = [(d, resuelve(temporal, d)) for _, d in destinos(temporal)]
        finally:
            temporal.unlink(missing_ok=True)
        estados = {d: ok for d, ok in resultados}
        if not estados.get("../README.md"):
            print("FALLO: no resuelve un enlace correcto")
            return 1
        if estados.get("no-existe.md"):
            print("FALLO: acepta un enlace roto")
            return 1
        print("verificador de enlaces validado.")
        return 0

    archivos = sorted(a for a in RAIZ.rglob("*.md") if not _excluido(a))
    roto: list[str] = []
    total = 0

    for archivo in archivos:
        for numero, destino in destinos(archivo):
            total += 1
            if not resuelve(archivo, destino):
                roto.append(
                    f"{archivo.relative_to(RAIZ)}:{numero}: {destino}"
                )

    print(f"{len(archivos)} documentos, {total} enlaces revisados")
    if roto:
        print()
        for problema in roto:
            print(f"FALLO: {problema}")
        return 1

    print("OK: todos los enlaces internos resuelven.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
