"""Prueba real del supervisor contra un llama-server de verdad.

A diferencia de las pruebas unitarias (que usan un servidor falso), este script
habla con un `llama-server` con un VLM cargado y comprueba el camino completo:
frame JPEG -> prompt con imagen -> JSON validado -> respuesta enriquecida.

Uso:
    # 1. levantar el VLM
    tools\\llama\\llama-server.exe -hf ggml-org/SmolVLM-256M-Instruct-GGUF:Q8_0 ^
        -t 4 -c 4096 --jinja --port 9931

    # 2. levantar el supervisor apuntando a él
    $env:VIGIA_VLM_URL="http://127.0.0.1:9931"
    uvicorn app.main:app --port 8080 --workers 1

    # 3. ejecutar
    python tools\\probar_vlm_real.py
"""

from __future__ import annotations

import argparse
import io
import json
import time
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parent.parent


def imagen_de_prueba(ancho: int = 640, alto: int = 360) -> bytes:
    """Escena sintética: una figura tipo persona y una caja, sobre fondo claro."""
    lienzo = Image.new("RGB", (ancho, alto), (210, 215, 225))
    dibujo = ImageDraw.Draw(lienzo)

    # "persona"
    cx = ancho // 2
    dibujo.ellipse([cx - 18, 60, cx + 18, 96], fill=(235, 190, 160))
    dibujo.rectangle([cx - 26, 96, cx + 26, 220], fill=(40, 70, 130))
    dibujo.rectangle([cx - 22, 220, cx - 4, 320], fill=(30, 30, 40))
    dibujo.rectangle([cx + 4, 220, cx + 22, 320], fill=(30, 30, 40))

    # "caja" a un lado
    dibujo.rectangle([60, 240, 150, 320], fill=(150, 110, 70))

    memoria = io.BytesIO()
    lienzo.save(memoria, format="JPEG", quality=85)
    return memoria.getvalue()


def main() -> int:
    parser = argparse.ArgumentParser(description="Prueba el VLM real a través del supervisor")
    parser.add_argument("--supervisor", default="http://127.0.0.1:8080")
    parser.add_argument("--vlm", default="http://127.0.0.1:9931")
    parser.add_argument("--repeticiones", type=int, default=3)
    args = parser.parse_args()

    cliente = httpx.Client(timeout=120.0)

    print(f"VLM: {args.vlm}")
    try:
        salud_vlm = cliente.get(f"{args.vlm}/health", timeout=10)
        print(f"  /health -> {salud_vlm.status_code} {salud_vlm.text[:80]}")
    except httpx.HTTPError as exc:
        print(f"  ERROR: el VLM no responde ({exc})")
        return 1

    try:
        props = cliente.get(f"{args.vlm}/props", timeout=10).json()
        modalidades = props.get("modalities", {})
        print(f"  modalidades: {modalidades}")
        if not modalidades.get("vision"):
            print("  AVISO: el servidor no reporta visión; ¿falta el mmproj?")
    except httpx.HTTPError as exc:
        print(f"  aviso: no se pudo leer /props ({exc})")

    print(f"\nSupervisor: {args.supervisor}")
    salud = cliente.get(f"{args.supervisor}/api/v1/health", timeout=10)
    print(f"  /health -> {salud.json()}")

    jpeg = imagen_de_prueba()
    destinos = RAIZ / "samples" / "vlm_escena.png"
    destinos.parent.mkdir(parents=True, exist_ok=True)
    Image.open(io.BytesIO(jpeg)).save(destinos)
    print(f"  escena sintética: {destinos}")

    latencias: list[int] = []
    fuentes: list[str] = []

    for intento in range(1, args.repeticiones + 1):
        meta = {
            "evento_id": f"evt_vlmreal_{intento:03d}",
            "camara_id": "cam01",
            "ts_dispositivo": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "clase": "person",
            "confianza": 0.81,
            "bbox_norm": [0.42, 0.18, 0.58, 0.9],
            "detecciones_en_frame": 1,
            "riesgo_preliminar": "bajo",
        }
        inicio = time.perf_counter()
        respuesta = cliente.post(
            f"{args.supervisor}/api/v1/eventos",
            data={"meta": json.dumps(meta)},
            files={"frame": ("frame.jpg", jpeg, "image/jpeg")},
        )
        transcurrido = int((time.perf_counter() - inicio) * 1000)

        if respuesta.status_code != 200:
            print(f"  intento {intento}: HTTP {respuesta.status_code} {respuesta.text[:200]}")
            continue

        datos = respuesta.json()
        latencias.append(transcurrido)
        fuentes.append(datos["fuente"])
        print(
            f"  intento {intento}: {transcurrido} ms · fuente={datos['fuente']} · "
            f"riesgo={datos['riesgo']} · conf={datos['confianza_modelo']}"
        )
        print(f"    «{datos['descripcion'][:110]}»")
        if datos["motivo"]:
            print(f"    motivo: {datos['motivo'][:100]}")

    if not latencias:
        print("\nFALLO: ningún evento obtuvo respuesta válida.")
        return 2

    del_modelo = [s for s in fuentes if s == "vlm"]
    print()
    print(f"respuestas del modelo: {len(del_modelo)}/{len(fuentes)}")
    print(f"latencia mín/med/máx: {min(latencias)} / {sum(latencias)//len(latencias)} / {max(latencias)} ms")
    if not del_modelo:
        print("FALLO: el supervisor nunca usó el VLM (revisar la URL y los logs).")
        return 3

    print("\nOK: el camino con VLM real funciona.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
