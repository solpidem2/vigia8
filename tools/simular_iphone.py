"""Simulador del iPhone para probar el sistema completo sin dispositivo.

Hace lo mismo que la app, salvo la inferencia: consume el stream MJPEG del
gateway, extrae los fotogramas JPEG igual que `FuenteMJPEG.swift` (marcadores
SOI/EOI) y envía eventos al supervisor con el mismo JSON que `DatosEvento`.

Uso:
    python tools/simular_iphone.py --stream http://127.0.0.1:1985/api/stream.mjpeg?src=test

Requiere el venv del supervisor (httpx y pillow).
"""

from __future__ import annotations

import argparse
import json
import time
from datetime import datetime, timezone

import httpx

SOI = b"\xff\xd8"
EOI = b"\xff\xd9"


def extraer_fotogramas(buffer: bytes) -> tuple[list[bytes], bytes]:
    """Devuelve los JPEG completos y el resto sin procesar."""
    fotogramas: list[bytes] = []
    while True:
        inicio = buffer.find(SOI)
        if inicio < 0:
            return fotogramas, b""
        fin = buffer.find(EOI, inicio)
        if fin < 0:
            return fotogramas, buffer[inicio:]
        fotogramas.append(buffer[inicio : fin + 2])
        buffer = buffer[fin + 2 :]


def meta(evento: int, camara: str) -> str:
    datos = {
        "evento_id": f"evt_sim_{evento:04d}",
        "camara_id": camara,
        "ts_dispositivo": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "clase": "person",
        "confianza": 0.83,
        "bbox_norm": [0.35, 0.25, 0.62, 0.78],
        "detecciones_en_frame": 1,
        "riesgo_preliminar": "medio",
        "fps_actual": 10.0,
    }
    return json.dumps(datos)


def main() -> int:
    parser = argparse.ArgumentParser(description="Simula el iPhone contra el supervisor")
    parser.add_argument("--stream", required=True, help="URL MJPEG del gateway")
    parser.add_argument("--supervisor", default="http://127.0.0.1:8080")
    parser.add_argument("--camara", default="cam01")
    parser.add_argument("--cada", type=int, default=15, help="un evento cada N frames")
    parser.add_argument("--duracion", type=float, default=10.0, help="segundos")
    parser.add_argument("--max-eventos", type=int, default=5)
    args = parser.parse_args()

    print(f"Stream: {args.stream}")
    print(f"Supervisor: {args.supervisor}")

    cliente = httpx.Client(timeout=20.0)
    try:
        salud = cliente.get(f"{args.supervisor}/api/v1/health")
        print(f"Salud del supervisor: {salud.status_code} {salud.json().get('estado')}")
    except httpx.HTTPError as exc:
        print(f"ERROR: el supervisor no responde ({exc})")
        return 1

    buffer = b""
    frames = 0
    eventos = 0
    inicio = time.monotonic()
    fuentes = 0

    try:
        with cliente.stream("GET", args.stream) as respuesta:
            respuesta.raise_for_status()
            for trozo in respuesta.iter_bytes(chunk_size=16384):
                buffer += trozo
                fotogramas, buffer = extraer_fotogramas(buffer)
                fuentes += len(fotogramas)

                for jpeg in fotogramas:
                    frames += 1
                    if frames % args.cada != 0:
                        continue
                    if eventos >= args.max_eventos:
                        continue
                    eventos += 1
                    respuesta_evento = cliente.post(
                        f"{args.supervisor}/api/v1/eventos",
                        data={"meta": meta(eventos, args.camara)},
                        files={"frame": ("frame.jpg", jpeg, "image/jpeg")},
                    )
                    if respuesta_evento.status_code != 200:
                        print(f"  evento {eventos}: HTTP {respuesta_evento.status_code}")
                        continue
                    datos = respuesta_evento.json()
                    print(
                        f"  evento {eventos}: riesgo={datos['riesgo']:<5} "
                        f"fuente={datos['fuente']:<6} "
                        f"latencia={datos['latencia_ms']} ms  "
                        f"«{datos['descripcion'][:48]}»"
                    )

                if time.monotonic() - inicio > args.duracion:
                    break
    except httpx.HTTPError as exc:
        print(f"ERROR de stream: {exc}")
        return 2

    print(
        f"\nResumen: {frames} frames leídos, {fuentes} JPEG completos, "
        f"{eventos} eventos enviados en {time.monotonic() - inicio:.1f} s"
    )
    return 0 if eventos else 3


if __name__ == "__main__":
    raise SystemExit(main())
