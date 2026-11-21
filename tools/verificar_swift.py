"""Revisa la sintaxis de los archivos Swift sin necesidad de macOS.

No sustituye al compilador (no comprueba tipos ni APIs), pero detecta lo que un
editor a ciegas suele romper: llaves desbalanceadas, declaraciones truncadas,
comentarios que se comen código. Usa tree-sitter-swift.

Uso:
    python tools/verificar_swift.py            # revisa ios/Sources
    python tools/verificar_swift.py --autoprueba
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tree_sitter import Language, Parser
import tree_sitter_swift

RAIZ = Path(__file__).resolve().parent.parent


def crear_parser() -> Parser:
    lenguaje = Language(tree_sitter_swift.language())
    try:
        return Parser(lenguaje)
    except TypeError:  # API antigua de tree-sitter
        parser = Parser()
        parser.set_language(lenguaje)  # type: ignore[attr-defined]
        return parser


def problemas(parser: Parser, codigo: bytes) -> list[tuple[int, str, str]]:
    arbol = parser.parse(codigo)
    encontrados: list[tuple[int, str, str]] = []
    pila = [arbol.root_node]
    while pila:
        nodo = pila.pop()
        if nodo.type == "ERROR" or nodo.is_missing:
            linea = nodo.start_point[0] + 1
            fragmento = codigo[nodo.start_byte : nodo.end_byte][:80].decode(
                "utf-8", "replace"
            )
            clase = "FALTA" if nodo.is_missing else "ERROR"
            encontrados.append((linea, clase, fragmento.replace("\n", "\\n")))
        pila.extend(nodo.children)
    return encontrados


AUTOPRUEBA_MALA = b"""
struct Roto: View {
    var body: some View {
        VStack {
            Text("hola")
        // falta cerrar el VStack y el body
"""

AUTOPRUEBA_BUENA = b"""
import SwiftUI

struct Bien: View {
    var body: some View {
        VStack {
            Text("hola")
        }
    }
}
"""


def main() -> int:
    parser_args = argparse.ArgumentParser(description="Comprueba sintaxis Swift")
    parser_args.add_argument("--ruta", default=str(RAIZ / "ios" / "Sources"))
    parser_args.add_argument("--autoprueba", action="store_true")
    args = parser_args.parse_args()

    parser = crear_parser()

    if args.autoprueba:
        malos = problemas(parser, AUTOPRUEBA_MALA)
        buenos = problemas(parser, AUTOPRUEBA_BUENA)
        print(f"autoprueba: código roto -> {len(malos)} problema(s); código sano -> {len(buenos)}")
        if not malos or buenos:
            print("FALLO: el verificador no discrimina.")
            return 1
        print("verificador validado.")
        return 0

    archivos = sorted(Path(args.ruta).rglob("*.swift"))
    if not archivos:
        print(f"no hay archivos .swift en {args.ruta}")
        return 1

    total = 0
    for archivo in archivos:
        codigo = archivo.read_bytes()
        hallazgos = problemas(parser, codigo)
        total += len(hallazgos)
        estado = "ok" if not hallazgos else f"{len(hallazgos)} problema(s)"
        print(f"{archivo.name:<24} {estado}")
        for linea, clase, fragmento in hallazgos[:5]:
            print(f"    línea {linea}: {clase} → {fragmento}")

    print(f"\n{len(archivos)} archivos, {total} problema(s) de sintaxis")
    return 0 if total == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
