"""Servidor MJPEG de prueba.

Genera un stream `multipart/x-mixed-replace` con un rectángulo en movimiento.
Sirve para verificar el gateway go2rtc y, en el futuro, el parser del iPhone,
sin necesidad de una cámara real ni de ffmpeg.

Uso:
    python tools/mock_mjpeg.py --puerto 8099
"""

from __future__ import annotations

import argparse
import io
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from PIL import Image, ImageDraw

ANCHO, ALTO = 640, 360


def fotograma(numero: int, contador: int) -> bytes:
    imagen = Image.new("RGB", (ANCHO, ALTO), (18, 20, 28))
    dibujo = ImageDraw.Draw(imagen)

    # Un "objeto" que se desplaza: sirve para ver que el video corre.
    x = (numero * 7) % (ANCHO - 90)
    dibujo.rectangle([x, 110, x + 80, 300], fill=(200, 70, 60))
    dibujo.rectangle([0, 330, ANCHO, ALTO], fill=(40, 44, 52))
    dibujo.text((12, 10), f"mock mjpeg  frame={numero}  eventos={contador}", fill=(230, 230, 230))

    memoria = io.BytesIO()
    imagen.save(memoria, format="JPEG", quality=70)
    return memoria.getvalue()


class Manejador(BaseHTTPRequestHandler):
    def log_message(self, formato: str, *args) -> None:
        pass

    def do_GET(self) -> None:  # noqa: N802
        if not self.path.startswith("/stream.mjpeg"):
            self.send_response(404)
            self.end_headers()
            return

        self.send_response(200)
        self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()

        numero = 0
        try:
            while True:
                numero += 1
                jpeg = fotograma(numero, 0)
                cabecera = (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Content-Length: " + str(len(jpeg)).encode() + b"\r\n\r\n"
                )
                self.wfile.write(cabecera + jpeg + b"\r\n")
                self.wfile.flush()
                time.sleep(0.1)  # ~10 fps
        except (BrokenPipeError, ConnectionResetError):
            return


def main() -> int:
    parser = argparse.ArgumentParser(description="Servidor MJPEG de prueba")
    parser.add_argument("--puerto", type=int, default=8099)
    args = parser.parse_args()

    servidor = ThreadingHTTPServer(("127.0.0.1", args.puerto), Manejador)
    print(f"MJPEG de prueba en http://127.0.0.1:{args.puerto}/stream.mjpeg")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        servidor.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
