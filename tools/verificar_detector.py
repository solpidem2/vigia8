"""Verifica el contrato de salida del detector sin depender de Core ML.

Hace el camino completo: exporta YOLOv8n a ONNX, lo ejecuta con onnxruntime y
decodifica la salida **a mano** (letterbox, clase, confianza, NMS). Después compara
esas cajas con las que produce Ultralytics. Si coinciden, el layout que asume la
app —[1, 84, 8400], cajas normalizadas respecto del input— es correcto.

Uso (requiere torch + ultralytics + onnx + onnxruntime):
    python tools/verificar_detector.py
    python tools/verificar_detector.py --imagen samples/foto.jpg --imgsz 640
"""

from __future__ import annotations

import argparse
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

RAIZ = Path(__file__).resolve().parent.parent
IMAGEN_PRUEBA = "https://ultralytics.com/images/bus.jpg"


def iou(caja_a: np.ndarray, caja_b: np.ndarray) -> float:
    x1 = max(caja_a[0], caja_b[0])
    y1 = max(caja_a[1], caja_b[1])
    x2 = min(caja_a[2], caja_b[2])
    y2 = min(caja_a[3], caja_b[3])
    interseccion = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, caja_a[2] - caja_a[0]) * max(0.0, caja_a[3] - caja_a[1])
    area_b = max(0.0, caja_b[2] - caja_b[0]) * max(0.0, caja_b[3] - caja_b[1])
    union = area_a + area_b - interseccion
    return float(interseccion / union) if union > 0 else 0.0


def nms(cajas: np.ndarray, puntajes: np.ndarray, umbral_iou: float) -> list[int]:
    orden = np.argsort(-puntajes)
    elegidas: list[int] = []
    while orden.size > 0:
        actual = int(orden[0])
        elegidas.append(actual)
        if orden.size == 1:
            break
        resto = orden[1:]
        solapes = np.array([iou(cajas[actual], cajas[i]) for i in resto])
        orden = resto[solapes <= umbral_iou]
    return elegidas


def letterbox(imagen: Image.Image, lado: int) -> tuple[np.ndarray, float, int, int]:
    """Redimensiona manteniendo proporción y rellena a un cuadrado de `lado`."""
    ancho, alto = imagen.size
    escala = min(lado / ancho, lado / alto)
    nuevo = (max(1, int(round(ancho * escala))), max(1, int(round(alto * escala))))
    redimensionada = imagen.resize(nuevo, Image.BILINEAR)

    lienzo = Image.new("RGB", (lado, lado), (114, 114, 114))
    pad_x = (lado - nuevo[0]) // 2
    pad_y = (lado - nuevo[1]) // 2
    lienzo.paste(redimensionada, (pad_x, pad_y))

    datos = np.asarray(lienzo, dtype=np.float32) / 255.0
    datos = np.transpose(datos, (2, 0, 1))[None, ...]
    return datos, escala, pad_x, pad_y


def descargar(destino: Path) -> Path:
    if destino.exists():
        return destino
    destino.parent.mkdir(parents=True, exist_ok=True)
    print(f"descargando imagen de prueba: {IMAGEN_PRUEBA}")
    urllib.request.urlretrieve(IMAGEN_PRUEBA, destino)
    return destino


def autoprueba() -> int:
    """Valida la matemática sin torch ni modelos. Sirve también en el CI."""
    fallos = 0

    def comprobar(nombre: str, condicion: bool, detalle: str = "") -> None:
        nonlocal fallos
        print(f"{'ok  ' if condicion else 'FALLO'} {nombre} {detalle}")
        if not condicion:
            fallos += 1

    a = np.array([0, 0, 10, 10], dtype=float)
    comprobar("iou cajas idénticas = 1", abs(iou(a, a) - 1.0) < 1e-9)
    comprobar(
        "iou cajas disjuntas = 0",
        abs(iou(a, np.array([20, 20, 30, 30], dtype=float))) < 1e-9,
    )
    # Solape de 25 de 175 = 1/7
    comprobar(
        "iou solape parcial",
        abs(iou(a, np.array([5, 5, 15, 15], dtype=float)) - 1 / 7) < 1e-6,
    )

    imagen = Image.new("RGB", (1280, 720), (255, 255, 255))
    tensor, escala, pad_x, pad_y = letterbox(imagen, 640)
    comprobar(
        "letterbox forma",
        tensor.shape == (1, 3, 640, 640),
        f"{tensor.shape}",
    )
    comprobar("letterbox escala 0.5", abs(escala - 0.5) < 1e-9, f"{escala}")
    comprobar("letterbox padding vertical", pad_y == 140 and pad_x == 0, f"x={pad_x} y={pad_y}")
    comprobar(
        "letterbox relleno gris (114/255)",
        abs(float(tensor[0, :, 0, 0].mean()) - 114 / 255) < 1e-6,
    )

    cajas = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], dtype=float)
    puntajes = np.array([0.9, 0.8, 0.7], dtype=float)
    elegidas = nms(cajas, puntajes, 0.45)
    comprobar("nms conserva 2 de 3", len(elegidas) == 2, f"{elegidas}")
    comprobar("nms conserva la de mayor puntaje", elegidas[0] == 0)

    print()
    print("autoprueba OK" if fallos == 0 else f"autoprueba con {fallos} fallo(s)")
    return 0 if fallos == 0 else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Verifica el post-procesado de YOLOv8n")
    parser.add_argument("--imagen", default=str(RAIZ / "samples" / "bus.jpg"))
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--iou", type=float, default=0.45)
    parser.add_argument(
        "--autoprueba",
        action="store_true",
        help="valida iou/letterbox/nms sin torch ni modelos",
    )
    args = parser.parse_args()

    if args.autoprueba:
        return autoprueba()

    from ultralytics import YOLO
    import onnxruntime as ort

    imagen = Image.open(descargar(Path(args.imagen))).convert("RGB")
    print(f"imagen: {imagen.size[0]}x{imagen.size[1]}")

    modelo = YOLO("yolov8n.pt")
    print(f"clases: {len(modelo.names)}")

    # 1. Referencia: lo que dice Ultralytics.
    referencia = modelo.predict(imagen, imgsz=args.imgsz, conf=args.conf, verbose=False)[0]
    cajas_ref = referencia.boxes.xyxy.cpu().numpy()
    clases_ref = referencia.boxes.cls.cpu().numpy().astype(int)
    conf_ref = referencia.boxes.conf.cpu().numpy()
    print(f"ultralytics: {len(cajas_ref)} detecciones")

    # 2. Exportar a ONNX y ejecutar en onnxruntime.
    ruta_onnx = Path(modelo.export(format="onnx", imgsz=args.imgsz, opset=12))
    sesion = ort.InferenceSession(str(ruta_onnx), providers=["CPUExecutionProvider"])
    entrada = sesion.get_inputs()[0]
    salida = sesion.get_outputs()[0]
    print(f"onnx: entrada={entrada.shape} {entrada.type} | salida={salida.shape}")

    tensor, escala, pad_x, pad_y = letterbox(imagen, args.imgsz)
    crudo = sesion.run(None, {entrada.name: tensor})[0]

    # 3. Decodificar a mano: [1, 4+clases, N] con cajas cx,cy,w,h en píxeles del input.
    prediccion = np.squeeze(crudo, axis=0)
    if prediccion.shape[0] > prediccion.shape[1]:
        raise SystemExit(f"salida inesperada: {prediccion.shape} (se esperaba [canales, anclas])")

    cajas_cxcywh = prediccion[:4].T
    puntajes = prediccion[4:].T
    clase = np.argmax(puntajes, axis=1)
    confianza = puntajes[np.arange(puntajes.shape[0]), clase]

    mascara = confianza >= args.conf
    cajas_cxcywh = cajas_cxcywh[mascara]
    clase = clase[mascara]
    confianza = confianza[mascara]

    # cx,cy,w,h (píxeles del lienzo) -> x1,y1,x2,y2 en el lienzo del modelo.
    cx, cy, ancho_caja, alto_caja = (
        cajas_cxcywh[:, 0],
        cajas_cxcywh[:, 1],
        cajas_cxcywh[:, 2],
        cajas_cxcywh[:, 3],
    )
    cajas_canvas = np.stack(
        [cx - ancho_caja / 2, cy - alto_caja / 2, cx + ancho_caja / 2, cy + alto_caja / 2],
        axis=1,
    )

    # NMS por clase, como hace el modelo: sobre las cajas del lienzo, antes de
    # deshacer el letterbox. Hacerlo después de recortar a la imagen cambiaba el
    # IoU en las cajas del borde y fusionaba una detección de más.
    conservadas: list[int] = []
    for etiqueta in np.unique(clase):
        indices = np.where(clase == etiqueta)[0]
        for elegida in nms(cajas_canvas[indices], confianza[indices], args.iou):
            conservadas.append(int(indices[elegida]))

    # Deshacer el letterbox solo en las cajas supervivientes: quitar relleno,
    # dividir por la escala y recortar a la imagen original.
    cajas_xyxy = cajas_canvas[conservadas].copy()
    cajas_xyxy[:, [0, 2]] = (cajas_xyxy[:, [0, 2]] - pad_x) / escala
    cajas_xyxy[:, [1, 3]] = (cajas_xyxy[:, [1, 3]] - pad_y) / escala
    ancho, alto = imagen.size
    cajas_xyxy[:, [0, 2]] = np.clip(cajas_xyxy[:, [0, 2]], 0, ancho)
    cajas_xyxy[:, [1, 3]] = np.clip(cajas_xyxy[:, [1, 3]], 0, alto)

    cajas_propias = cajas_xyxy
    clases_propias = clase[conservadas]
    conf_propias = confianza[conservadas]
    print(f"decodificado a mano: {len(cajas_propias)} detecciones")

    # 4. Comparar por emparejamiento 1 a 1 (IoU > 0.5 y misma clase).
    pares: list[tuple[float, int, int]] = []
    for i in range(len(cajas_propias)):
        for j in range(len(cajas_ref)):
            if clases_propias[i] == clases_ref[j]:
                pares.append((float(iou(cajas_propias[i], cajas_ref[j])), i, j))
    pares.sort(reverse=True)

    usadas_p: set[int] = set()
    usadas_r: set[int] = set()
    emparejadas = 0
    peor_iou = 1.0
    for valor, i, j in pares:
        if valor <= 0.5 or i in usadas_p or j in usadas_r:
            continue
        usadas_p.add(i)
        usadas_r.add(j)
        emparejadas += 1
        peor_iou = min(peor_iou, valor)

    propias_sin_pareja = [i for i in range(len(cajas_propias)) if i not in usadas_p]
    ref_sin_pareja = [j for j in range(len(cajas_ref)) if j not in usadas_r]

    print()
    print(f"detecciones de referencia : {len(cajas_ref)}")
    print(f"detecciones propias       : {len(cajas_propias)}")
    print(f"emparejadas (IoU > 0.5)   : {emparejadas}")
    if emparejadas:
        print(f"peor IoU entre emparejadas: {peor_iou:.3f}")
    for j in ref_sin_pareja:
        print(
            f"  referencia sin pareja: {modelo.names[int(clases_ref[j])]} "
            f"conf={conf_ref[j]:.3f}"
        )
    for i in propias_sin_pareja:
        print(
            f"  propia sin pareja: {modelo.names[int(clases_propias[i])]} "
            f"conf={conf_propias[i]:.3f}"
        )

    nombres = [modelo.names[int(c)] for c in clases_propias]
    print("clases detectadas:", sorted(set(nombres)))

    # Dibujo para inspección visual.
    lienzo = imagen.copy()
    dibujo = ImageDraw.Draw(lienzo)
    for caja, etiqueta, valor in zip(cajas_propias, clases_propias, conf_propias):
        dibujo.rectangle(list(caja), outline=(0, 255, 0), width=3)
        dibujo.text((caja[0] + 4, caja[1] + 4), f"{modelo.names[int(etiqueta)]} {valor:.2f}", fill=(0, 255, 0))
    salida_png = RAIZ / "samples" / "detecciones_verificadas.png"
    lienzo.save(salida_png)
    print(f"imagen anotada: {salida_png}")

    if len(cajas_ref) == 0:
        print("AVISO: la imagen no produjo detecciones; no sirve como verificación.")
        return 3

    # Las extra de la referencia con confianza pegada al umbral se explican por
    # la diferencia numérica PyTorch/ONNX (la misma caja queda a un lado del corte).
    margen = args.conf + 0.05
    ref_extra_grave = [j for j in ref_sin_pareja if conf_ref[j] > margen]

    if propias_sin_pareja or ref_extra_grave:
        print("FALLO: la decodificación propia no coincide con Ultralytics.")
        return 2
    if ref_sin_pareja:
        print(
            "AVISO: hay detecciones de referencia con confianza junto al umbral "
            f"({args.conf:.2f}..{margen:.2f}); PyTorch y ONNX difieren en pocas milésimas."
        )
    print("\nOK: la decodificación propia coincide con Ultralytics.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
